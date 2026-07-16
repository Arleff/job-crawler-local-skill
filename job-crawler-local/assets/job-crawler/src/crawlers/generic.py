"""Generic URL crawler driven by CSS selector field mappings."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from loguru import logger

from src.crawlers.base import BaseCrawler
from src.models import CrawlResult, JobPost


KNOWN_JOB_FIELDS = {
    "source_url",
    "source_id",
    "title",
    "company",
    "salary",
    "city",
    "district",
    "experience",
    "education",
    "job_type",
    "headcount",
    "description",
    "requirements",
    "benefits",
    "publish_time",
    "category",
    "quality_status",
    "failure_reason",
}


class GenericCrawler(BaseCrawler):
    """Extract job posts from arbitrary list pages using CSS selectors."""

    def __init__(self, config: dict, runtime: dict):
        super().__init__(config)
        self.runtime = runtime
        self.platform_name = runtime.get("platform") or runtime.get("platform_name") or "generic_url"
        self.start_url = runtime["url"]
        self.base_url = runtime.get("base_url") or self.start_url
        self.list_selector = runtime.get("list_selector", "")
        self.next_selector = runtime.get("next_selector", "")
        self.page_url_template = runtime.get("page_url_template", "")
        self.max_pages = max(1, int(runtime.get("max_pages") or 1))
        self.fields = runtime.get("fields") or {}

    @classmethod
    def default_tianchang_runtime(cls, url: str, max_pages: int = 3) -> dict:
        """Return a ready-to-use selector mapping for job.mytianchang.com."""
        return {
            "url": url,
            "platform": "tianchang_custom",
            "base_url": "https://job.mytianchang.com",
            "list_selector": "table.searchmore tbody > tr",
            "page_url_template": "https://job.mytianchang.com/search/{page}",
            "max_pages": max_pages,
            "fields": {
                "title": {"selector": "td.job a.zwq-indexcenter", "attr": "title"},
                "source_url": {"selector": "td.job a.zwq-indexcenter", "attr": "href"},
                "source_id": {
                    "selector": "td.job a.zwq-indexcenter",
                    "attr": "href",
                    "regex": r"/job/(\d+)",
                },
                "category": "td.job span",
                "company": {"selector": "td.company a", "attr": "title"},
                "district": "td.region",
                "salary": "td.wages",
                "updated_at": "td.updated_at",
                "auth": "td.auth",
                "city": {"default": "天长市"},
            },
        }

    async def crawl(self) -> CrawlResult:
        result = CrawlResult(platform=self.platform_name, jobs=[])
        all_jobs: List[JobPost] = []

        async with httpx.AsyncClient(follow_redirects=True) as client:
            page = 1
            url = self.start_url
            while url and page <= self.max_pages:
                try:
                    html = await self._fetch(url, client)
                    soup = BeautifulSoup(html, "lxml")
                    rows = soup.select(self.list_selector) if self.list_selector else [soup]
                    logger.info(f"[{self.platform_name}] page {page}: {len(rows)} candidates")

                    for row in rows:
                        data = self.extract_row(row, page_url=url)
                        job = self.to_job_post(data, fallback_url=url)
                        if job:
                            all_jobs.append(job)

                    next_url = self._next_url(soup, current_url=url, next_page=page + 1)
                    if not next_url:
                        break
                    url = next_url
                    page += 1
                except Exception as exc:
                    logger.warning(f"[{self.platform_name}] page {page} failed: {exc}")
                    result.errors.append(f"page {page}: {exc}")
                    break

        seen = set()
        for job in all_jobs:
            job_hash = self._compute_hash(job)
            if job_hash in seen:
                continue
            seen.add(job_hash)
            job.hash = job_hash
            result.jobs.append(job)

        result.total_found = len(all_jobs)
        result.total_new = len(result.jobs)
        logger.info(f"[{self.platform_name}] extracted {result.total_new} unique jobs")
        return result

    def extract_row(self, row: Any, *, page_url: str) -> Dict[str, Any]:
        """Extract configured fields from a BeautifulSoup row node."""
        extracted: Dict[str, Any] = {}
        for name, spec in self.fields.items():
            extracted[name] = self._extract_field(row, spec, page_url=page_url)
        return extracted

    def to_job_post(self, data: Dict[str, Any], *, fallback_url: str) -> Optional[JobPost]:
        """Convert extracted key/value data into the project JobPost schema."""
        title = str(data.get("title") or "").strip()
        if not title:
            return None

        source_url = str(data.get("source_url") or data.get("url") or fallback_url).strip()
        source_id = str(data.get("source_id") or source_url or title).strip()

        known = {key: data.get(key) for key in KNOWN_JOB_FIELDS if key in data}
        extras = {key: value for key, value in data.items() if key not in KNOWN_JOB_FIELDS and value not in ("", None, [])}
        description = str(known.get("description") or "").strip()
        if extras:
            extra_text = json.dumps({"extra_fields": extras}, ensure_ascii=False)
            description = f"{description}\n{extra_text}".strip()

        return JobPost(
            source_platform=self.platform_name,
            source_url=source_url,
            source_id=source_id,
            title=title,
            company=str(known.get("company") or "").strip(),
            salary=str(known.get("salary") or "").strip(),
            city=str(known.get("city") or "").strip(),
            district=str(known.get("district") or "").strip(),
            experience=str(known.get("experience") or "").strip(),
            education=str(known.get("education") or "").strip(),
            job_type=str(known.get("job_type") or "").strip(),
            headcount=str(known.get("headcount") or "").strip(),
            description=description,
            requirements=str(known.get("requirements") or "").strip(),
            benefits=str(known.get("benefits") or "").strip(),
            publish_time=str(known.get("publish_time") or "").strip(),
            category=str(known.get("category") or "").strip(),
            quality_status=str(known.get("quality_status") or "").strip(),
            failure_reason=str(known.get("failure_reason") or "").strip(),
        )

    def _extract_field(self, row: Any, spec: Any, *, page_url: str) -> Any:
        if isinstance(spec, str):
            spec = {"selector": spec}
        if not isinstance(spec, dict):
            return ""

        default = spec.get("default", "")
        selector = spec.get("selector", "")
        if not selector:
            return default

        nodes = row.select(selector)
        if not nodes:
            return default

        multiple = bool(spec.get("multiple"))
        values = [self._node_value(node, spec, page_url=page_url) for node in nodes]
        values = [value for value in values if value not in ("", None)]
        if not values:
            return default

        if multiple:
            return values
        return values[0]

    def _node_value(self, node: Any, spec: Dict[str, Any], *, page_url: str) -> str:
        attr = spec.get("attr", "text")
        if attr in ("", "text"):
            value = node.get_text(" ", strip=True)
        elif attr == "html":
            value = str(node)
        else:
            value = node.get(attr, "")

        value = str(value or "").strip()
        if attr in {"href", "src"} or spec.get("url"):
            value = urljoin(page_url, value)

        pattern = spec.get("regex")
        if pattern:
            match = re.search(pattern, value)
            if match:
                value = match.group(1) if match.groups() else match.group(0)
            else:
                value = ""

        if "replace" in spec and isinstance(spec["replace"], list):
            for item in spec["replace"]:
                if isinstance(item, list) and len(item) == 2:
                    value = value.replace(str(item[0]), str(item[1]))

        return value.strip()

    def _next_url(self, soup: BeautifulSoup, *, current_url: str, next_page: int) -> str:
        if self.page_url_template:
            return self.page_url_template.format(page=next_page)

        if not self.next_selector:
            return ""

        node = soup.select_one(self.next_selector)
        if not node:
            return ""
        href = node.get("href", "")
        return urljoin(current_url, href) if href else ""


def write_runtime_config_sample(path: str) -> None:
    """Write a minimal field mapping sample for operators."""
    sample = {
        "list_selector": ".job-item",
        "max_pages": 1,
        "fields": {
            "title": ".job-title",
            "company": ".company",
            "source_url": {"selector": "a", "attr": "href"},
            "salary": ".salary",
            "city": ".city",
            "description": ".summary",
        },
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sample, f, ensure_ascii=False, indent=2)
