"""Deterministic rule-based job cleaning."""

from __future__ import annotations

import re
from typing import List, Tuple

from src.models import JobPost


class RuleCleaner:
    """Normalize and enrich job posts without external services."""

    _TEXT_FIELDS = (
        "title",
        "company",
        "city",
        "district",
        "experience",
        "education",
        "category",
    )
    _CATEGORY_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("技工", ("数控", "焊工", "电工", "机修", "操作工")),
        ("普工", ("普工", "包装", "装配")),
        ("销售", ("销售",)),
        ("客服", ("客服",)),
        ("物流", ("物流",)),
        ("餐饮", ("餐饮",)),
    )
    _BENEFIT_TAGS = ("五险一金", "五险", "包吃", "包住", "双休", "年终奖")
    _NEGATED_BENEFIT_PHRASES = (
        "无五险一金",
        "不交五险一金",
        "无五险",
        "不交五险",
        "非双休",
        "不双休",
        "不包吃",
        "不包住",
        "无年终奖",
    )
    _QUALITY_FIELDS = ("title", "company", "source_url", "city", "description")

    @staticmethod
    def _normalize_whitespace(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    def clean_job(self, job: JobPost) -> JobPost:
        """Clean one job post in place and return it."""
        for field in self._TEXT_FIELDS:
            setattr(job, field, self._normalize_whitespace(getattr(job, field)))

        if not job.category.strip():
            for category, keywords in self._CATEGORY_RULES:
                if any(keyword in job.title for keyword in keywords):
                    job.category = category
                    break

        source_text = " ".join((job.title, job.description, job.benefits))
        for phrase in self._NEGATED_BENEFIT_PHRASES:
            source_text = source_text.replace(phrase, "")
        extracted_tags = [
            tag
            for tag in self._BENEFIT_TAGS
            if tag in source_text and not (tag == "五险" and "五险一金" in source_text)
        ]
        normalized_tags: List[str] = []
        for tag in list(job.normalized_tags) + list(job.tags) + extracted_tags:
            normalized_tag = self._normalize_whitespace(tag)
            if normalized_tag and normalized_tag not in normalized_tags:
                normalized_tags.append(normalized_tag)
        if "五险一金" in normalized_tags and "五险" in normalized_tags:
            normalized_tags.remove("五险")
        job.normalized_tags = normalized_tags

        complete_fields = sum(
            bool(getattr(job, field).strip()) for field in self._QUALITY_FIELDS
        )
        job.quality_score = complete_fields / len(self._QUALITY_FIELDS)
        return job

    def clean_batch(self, jobs: List[JobPost]) -> List[JobPost]:
        """Clean a batch of job posts."""
        return [self.clean_job(job) for job in jobs]
