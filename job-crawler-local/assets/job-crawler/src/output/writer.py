"""数据导出模块"""

import json
import csv
import os
from datetime import datetime
from pathlib import Path
from typing import Optional
from loguru import logger

from src.models import JOB_REQUIRED_EXPORT_FIELDS, CrawlResult, serialize_job_for_export


class OutputWriter:
    """数据导出器，支持 JSON / CSV"""

    def __init__(self, config: dict, output_dir: Optional[Path] = None):
        output_cfg = config.get("output", {})
        self.format = output_cfg.get("format", "json")
        self.output_dir = output_dir or Path(output_cfg.get("output_dir", "data/processed"))
        self.compress = output_cfg.get("compress", False)
        self.max_history = output_cfg.get("max_history_days", 30)

    def _timestamp(self) -> str:
        return datetime.now().strftime("%Y%m%d_%H%M%S")

    def write(self, result: CrawlResult):
        """写入数据文件"""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        ts = self._timestamp()
        platform = result.platform
        paths = {}

        if self.format in ("json", "both"):
            path = self.output_dir / f"{platform}_{ts}.json"
            data = [serialize_job_for_export(job) for job in result.jobs]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info(f"导出 JSON: {path} ({len(data)} 条)")
            paths["json"] = path

        if self.format in ("csv", "both"):
            path = self.output_dir / f"{platform}_{ts}.csv"
            rows = [serialize_job_for_export(job) for job in result.jobs]
            extra_fields = [field for field in rows[0] if field not in JOB_REQUIRED_EXPORT_FIELDS] if rows else []
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=JOB_REQUIRED_EXPORT_FIELDS + extra_fields)
                writer.writeheader()
                writer.writerows(rows)
            paths["csv"] = path
            logger.info(f"导出 CSV: {path} ({len(result.jobs)} 条)")

        # 写入概况
        summary_path = self.output_dir / f"{platform}_{ts}_summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump({
                "platform": result.platform,
                "total_found": result.total_found,
                "total_new": result.total_new,
                "errors": result.errors,
                "exported_at": ts,
            }, f, ensure_ascii=False, indent=2)
        paths["summary"] = summary_path

        # 清理过期数据
        self._clean_old()
        return paths

    def _clean_old(self):
        """清理超出保存期限的历史文件"""
        # 简单的实现：不做清理，留待手动管理
        pass
