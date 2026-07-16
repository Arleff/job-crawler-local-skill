"""Per-site orchestration without AI or shared output state."""

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Union

from src.crawlers.generic import GenericCrawler
from src.output.writer import OutputWriter
from src.processors.dedup import Deduplicator
from src.processors.rule_cleaner import RuleCleaner
from src.sites.probe import ProbeResult, SiteProbe
from src.sites.registry import SiteRecord, SiteRegistry


@dataclass(frozen=True)
class SiteRunResult:
    site_id: str
    status: str
    failure_reason: str = ""
    count: int = 0
    json_path: Optional[Path] = None
    csv_path: Optional[Path] = None
    summary_path: Optional[Path] = None


class SiteService:
    """Register, configure, and run one isolated recruitment site."""

    def __init__(
        self,
        root: Union[Path, str],
        config: Dict[str, Any],
        probe: Optional[SiteProbe] = None,
    ) -> None:
        self.root = Path(root)
        self.config = config
        self.registry = SiteRegistry(self.root)
        self.probe = probe or SiteProbe()

    def register(self, url: str, display_name: str = "") -> SiteRecord:
        return self.registry.register(url, display_name=display_name)

    def configure(
        self, site_id: str, fields: Dict[str, Any], list_selector: str
    ) -> SiteRecord:
        if not list_selector.strip():
            raise ValueError("list_selector is required")
        if not isinstance(fields, dict) or not fields:
            raise ValueError("fields must be a non-empty mapping")
        record = self.registry.load(site_id)
        configured = record.with_runtime(
            {"list_selector": list_selector.strip(), "fields": fields}
        )
        self.registry.save(configured)
        return configured

    async def run(self, site_id: str) -> SiteRunResult:
        record = self.registry.load(site_id)
        runtime = dict(record.runtime)
        list_selector = str(runtime.get("list_selector") or "")
        probe_result = await self.probe.probe(record.url, list_selector=list_selector)
        self._record_probe(record, probe_result)

        if probe_result.status != "ready":
            return SiteRunResult(
                site_id=site_id,
                status=probe_result.status,
                failure_reason=probe_result.reason,
            )

        runtime["url"] = record.url
        runtime["platform"] = record.site_id
        crawl_result = await GenericCrawler(self.config, runtime).run()
        if not crawl_result.jobs:
            return self._stop(record, "page_structure_changed")

        crawl_result.jobs = RuleCleaner().clean_batch(crawl_result.jobs)
        for job in crawl_result.jobs:
            Deduplicator.refresh_hash(job)
        if not crawl_result.jobs:
            return self._stop(record, "page_structure_changed")

        crawl_result.total_new = len(crawl_result.jobs)
        paths = OutputWriter(
            self.config, output_dir=record.paths.processed_dir
        ).write(crawl_result)
        result = SiteRunResult(
            site_id=site_id,
            status="exported",
            count=len(crawl_result.jobs),
            json_path=paths.get("json"),
            csv_path=paths.get("csv"),
            summary_path=paths.get("summary"),
        )
        self._write_state(
            record,
            {
                "status": "success",
                "failure_reason": "",
                "count": result.count,
                "probe": self._probe_data(probe_result),
                "paths": {key: str(value) for key, value in paths.items()},
            },
        )
        return result

    def _record_probe(self, record: SiteRecord, probe: ProbeResult) -> None:
        self._write_state(
            record,
            {
                "status": probe.status,
                "failure_reason": probe.reason,
                "count": 0,
                "probe": self._probe_data(probe),
            },
            remove_keys=("paths",),
        )

    def _stop(self, record: SiteRecord, reason: str) -> SiteRunResult:
        self._write_state(
            record,
            {"status": "blocked", "failure_reason": reason, "count": 0},
        )
        return SiteRunResult(
            site_id=record.site_id,
            status="blocked",
            failure_reason=reason,
        )

    @staticmethod
    def _probe_data(probe: ProbeResult) -> Dict[str, Any]:
        return {
            "status": probe.status,
            "reason": probe.reason,
            "http_status": probe.http_status,
            "candidates": probe.candidates,
            "diagnostics": probe.diagnostics,
        }

    @staticmethod
    def _write_state(
        record: SiteRecord,
        values: Dict[str, Any],
        remove_keys: tuple = (),
    ) -> None:
        state_path = record.paths.state_path
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            state = {}
        for key in remove_keys:
            state.pop(key, None)
        state.update(values)
        state["site_id"] = record.site_id
        state["url"] = record.url
        state.setdefault("created_at", _timestamp())
        state["updated_at"] = _timestamp()
        _atomic_write_json(state_path, state)


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".%s." % path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
