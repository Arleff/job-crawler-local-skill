"""天长招聘爬虫 — 从列表页抓取全部字段"""

from __future__ import annotations

import re
import json
import time
from datetime import datetime
from loguru import logger
import httpx
from bs4 import BeautifulSoup

from src.crawlers.base import BaseCrawler
from src.models import JobPost, CrawlResult


class TianchangCrawler(BaseCrawler):
    """天长招聘爬虫：遍历列表页分页，提取全部可见字段"""

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "tianchang"
        self.base_url = "https://job.mytianchang.com"

    def _extract_id_from_href(self, href: str) -> str:
        """从 /job/12345 中提取 ID"""
        m = re.search(r"/job/(\d+)", href)
        return m.group(1) if m else ""

    def _parse_row(self, row) -> dict | None:
        """解析 table.searchmore > tbody > tr 的一行数据"""
        try:
            # title + url
            link_tag = row.select_one("td.job a.zwq-indexcenter")
            if not link_tag:
                return None

            title = link_tag.get("title", "").strip()
            href = link_tag.get("href", "").strip()
            if not title or not href:
                return None

            job_id = self._extract_id_from_href(href)
            url = f"{self.base_url}{href}"

            # category
            span = row.select_one("td.job span")
            category = span.get_text(strip=True) if span else ""

            # company
            company_tag = row.select_one("td.company a")
            company = company_tag.get("title", "").strip() if company_tag else ""

            # auth
            auth_td = row.select_one("td.auth")
            auth = auth_td.get_text(strip=True) if auth_td else ""

            # region
            region_td = row.select_one("td.region")
            region = region_td.get_text(strip=True) if region_td else ""

            # salary
            wages_td = row.select_one("td.wages")
            salary = wages_td.get_text(strip=True) if wages_td else ""

            # updated_at
            updated_td = row.select_one("td.updated_at")
            updated_at = updated_td.get_text(strip=True) if updated_td else ""

            return {
                "title": title,
                "url": url,
                "job_id": job_id,
                "category": category,
                "company": company,
                "auth": auth,
                "region": region,
                "salary": salary,
                "updated_at": updated_at,
            }
        except Exception as e:
            logger.warning(f"解析行失败: {e}")
            return None

    def _has_next_page(self, soup: BeautifulSoup) -> bool:
        """检查页面是否有"下一页"链接"""
        for a in soup.select("a[href]"):
            if a.get_text(strip=True) == "下一页" and a.get("href"):
                return True
        return False

    async def crawl(self) -> CrawlResult:
        result = CrawlResult(platform=self.platform_name, jobs=[])
        all_jobs = []

        # 固定 UA 即可，无需随机
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }

        async with httpx.AsyncClient() as client:
            page = 1
            while True:
                if page == 1:
                    url = f"{self.base_url}/search"
                else:
                    url = f"{self.base_url}/search/{page}"

                try:
                    logger.debug(f"Fetching: {url}")
                    resp = await client.get(url, headers=headers, timeout=30, follow_redirects=True)
                    resp.raise_for_status()
                    html = resp.text

                    soup = BeautifulSoup(html, "lxml")

                    # 检查是否被人机验证拦截
                    title_tag = soup.title
                    if title_tag and "人机验证" in title_tag.string:
                        logger.warning(f"第 {page} 页触发人机验证，停止抓取")
                        result.errors.append(f"第{page}页触发人机验证")
                        break

                    table = soup.select_one("table.searchmore")
                    if not table:
                        logger.info(f"第 {page} 页无数据表格，停止")
                        break

                    rows = table.select("tbody > tr")
                    if not rows:
                        logger.info(f"第 {page} 页无数据行，停止")
                        break

                    page_jobs = 0
                    for row in rows:
                        parsed = self._parse_row(row)
                        if parsed is None:
                            continue

                        job = JobPost(
                            source_platform=self.platform_name,
                            source_url=parsed["url"],
                            source_id=parsed["job_id"],
                            title=parsed["title"],
                            company=parsed["company"],
                            city="天长市",
                            district=parsed["region"],
                        )
                        # 存入额外字段到 description（临时方案）
                        job.description = json.dumps(
                            {
                                "category": parsed["category"],
                                "auth": parsed["auth"],
                                "salary": parsed["salary"],
                                "updated_at": parsed["updated_at"],
                            },
                            ensure_ascii=False,
                        )
                        # 也存入 category 字段
                        job.category = parsed["category"]

                        all_jobs.append(job)
                        page_jobs += 1

                    print(f"page {page}: {page_jobs} jobs")
                    logger.info(f"第 {page} 页完成，{page_jobs} 条")

                    # 检查是否有下一页
                    if not self._has_next_page(soup):
                        logger.info(f"第 {page} 页无下一页，抓取结束")
                        break

                    page += 1
                    # 请求间延迟
                    time.sleep(self.delay)

                except Exception as e:
                    logger.error(f"第 {page} 页抓取失败: {e}")
                    result.errors.append(f"第{page}页: {e}")
                    break

        pages = page
        total = len(all_jobs)
        print(f"total: {total} jobs from {pages} pages")
        logger.info(f"共 {pages} 页，{total} 条")

        # 去重
        seen = set()
        for job in all_jobs:
            job_hash = self._compute_hash(job)
            if job_hash not in seen:
                seen.add(job_hash)
                job.hash = job_hash
                result.jobs.append(job)

        result.total_found = len(all_jobs)
        result.total_new = len(result.jobs)

        # 导出到 data/processed/tianchang_{timestamp}.json
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"data/processed/tianchang_{timestamp}.json"
        import os
        os.makedirs("data/processed", exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            data = [job.model_dump() for job in result.jobs]
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"导出 JSON: {output_path} ({len(data)} 条)")

        return result


async def main():
    """测试入口 — 直接运行本文件测试"""
    from src.utils.config import load_config
    config = load_config()
    crawler = TianchangCrawler(config)
    result = await crawler.run()
    print(f"\n结果: 共 {result.total_found} 条, 新增 {result.total_new} 条")
    if result.errors:
        print(f"错误: {result.errors}")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
