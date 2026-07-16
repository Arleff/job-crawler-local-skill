"""岗位数据模型"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


JOB_REQUIRED_EXPORT_FIELDS = [
    "title",
    "company",
    "city",
    "district",
    "salary",
    "experience",
    "education",
    "job_type",
    "headcount",
    "benefits",
    "description",
    "publish_time",
    "source_site",
    "source_url",
    "crawl_time",
    "quality_status",
    "failure_reason",
]


class JobPost(BaseModel):
    """单个岗位的数据模型"""
    # 来源信息
    source_platform: str = Field(..., description="来源平台名称")
    source_url: str = Field("", description="岗位原始 URL")
    source_id: str = Field("", description="平台侧的岗位 ID")

    # 核心字段
    title: str = Field(..., description="岗位名称")
    company: str = Field("", description="公司名称")
    salary: str = Field("", description="薪资原始展示值")
    salary_min: Optional[int] = Field(None, description="最低薪资（元/月）")
    salary_max: Optional[int] = Field(None, description="最高薪资（元/月）")
    city: str = Field("", description="城市")
    district: str = Field("", description="区/镇")
    experience: str = Field("", description="经验要求")
    education: str = Field("", description="学历要求")
    job_type: str = Field("", description="职位类型")
    headcount: str = Field("", description="招聘人数")
    tags: List[str] = Field(default_factory=list, description="岗位标签")

    # 描述类
    description: str = Field("", description="岗位描述/详情")
    requirements: str = Field("", description="任职要求")
    benefits: str = Field("", description="福利待遇")
    publish_time: str = Field("", description="发布时间")

    # AI 处理后字段
    category: str = Field("", description="AI 归类后的工种类别")
    normalized_tags: List[str] = Field(default_factory=list, description="标准化标签")
    quality_score: float = Field(0.0, description="AI 质量评分 0~1")
    quality_status: str = Field("", description="数据质量状态")
    failure_reason: str = Field("", description="失败原因")
    is_active: bool = Field(True, description="是否有效")
    is_duplicate: bool = Field(False, description="是否与已有数据重复")

    # 元信息
    crawled_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    hash: str = Field("", description="内容 hash，用于去重")


def serialize_job_for_export(job: JobPost) -> Dict[str, Any]:
    """Return a stable fixed-field export row while retaining legacy fields."""
    if job.salary:
        salary = job.salary
    else:
        salary_min = "" if job.salary_min is None else str(job.salary_min)
        salary_max = "" if job.salary_max is None else str(job.salary_max)
        salary = "-".join(value for value in (salary_min, salary_max) if value)
    row = {
        "title": job.title,
        "company": job.company,
        "city": job.city,
        "district": job.district,
        "salary": salary,
        "experience": job.experience,
        "education": job.education,
        "job_type": job.job_type,
        "headcount": job.headcount,
        "benefits": job.benefits,
        "description": job.description,
        "publish_time": job.publish_time,
        "source_site": job.source_platform,
        "source_url": job.source_url,
        "crawl_time": job.crawled_at,
        "quality_status": job.quality_status,
        "failure_reason": job.failure_reason,
    }
    row.update(job.model_dump())
    row["salary"] = salary
    return row


class CrawlResult(BaseModel):
    """一次抓取的结果"""
    platform: str
    jobs: List[JobPost]
    total_found: int = 0
    total_new: int = 0
    errors: List[str] = Field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
