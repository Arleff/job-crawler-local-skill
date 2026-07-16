"""数据去重模块"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from loguru import logger

from src.models import JobPost


class Deduplicator:
    """基于 hash 和历史数据的去重"""

    def __init__(self, data_dir: str = "data/raw"):
        self.history_file = Path(data_dir) / "_history_hashes.json"
        self._history: set[str] = set()
        self._load_history()

    def _load_history(self):
        """加载历史 hash"""
        if self.history_file.exists():
            with open(self.history_file) as f:
                hashes = json.load(f)
                self._history = set(hashes)
            logger.info(f"加载历史 hash: {len(self._history)} 条")

    def _save_history(self):
        """保存历史 hash"""
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.history_file, "w") as f:
            json.dump(list(self._history), f)

    def is_duplicate(self, job: JobPost) -> bool:
        """判断是否重复"""
        return job.hash in self._history

    @staticmethod
    def refresh_hash(job: JobPost) -> str:
        """按岗位当前的标准化字段刷新去重 hash。"""
        raw = f"{job.title}|{job.company}|{job.city}|{job.source_id}"
        job.hash = hashlib.md5(raw.encode()).hexdigest()
        return job.hash

    def deduplicate(self, jobs: list[JobPost]) -> list[JobPost]:
        """去重并更新历史"""
        new_jobs = []
        for job in jobs:
            if not self.is_duplicate(job):
                self._history.add(job.hash)
                new_jobs.append(job)

        self._save_history()
        return new_jobs
