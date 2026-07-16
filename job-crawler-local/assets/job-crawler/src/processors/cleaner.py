"""AI 清洗模块 — 使用大模型对岗位信息标准化、归类、去重"""

from __future__ import annotations

import json
from typing import Optional
from loguru import logger
from openai import OpenAI

from src.models import JobPost


class JobCleaner:
    """AI 驱动的岗位清洗器"""

    SYSTEM_PROMPT = """你是一个招聘数据清洗助手。你的任务是对抓取的岗位信息进行处理：

1. **标准化**：统一字段格式（薪资转成数字范围、城市名标准化等）
2. **归类**：判断岗位属于哪个工种类别（如：普工、技工、销售、客服、物流、餐饮、家政等）
3. **质量评分**：0~1 分，评估信息的完整度和可信度
4. **标签提取**：提取关键技能标签
5. **去重判断**：比较两条岗位是否重复

请以 JSON 格式回复。"""

    CLEAN_PROMPT_TEMPLATE = """请清洗以下岗位信息，返回 JSON：

```json
{{
  "title_normalized": "标准化后的岗位名称",
  "salary_min": 5000,
  "salary_max": 8000,
  "city_normalized": "标准化城市名",
  "district_normalized": "标准化区/镇名",
  "category": "工种类别",
  "experience_normalized": "经验要求",
  "education_normalized": "学历要求",
  "tags": ["标签1", "标签2"],
  "quality_score": 0.85,
  "is_active": true,
  "description_summary": "简要描述"
}}
```

原始数据：
- 标题：{title}
- 公司：{company}
- 薪资：{salary_raw}
- 城市：{city}
- 描述：{description_preview}
"""

    def __init__(self, config: dict):
        ai_cfg = config.get("ai", {})
        api_key = ai_cfg.get("api_key", "")
        provider = ai_cfg.get("provider", "deepseek").lower()
        default_base_urls = {
            "deepseek": "https://api.deepseek.com/v1",
            "alibaba": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "bailian": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "glm": "https://open.bigmodel.cn/api/paas/v4/",
            "zhipu": "https://open.bigmodel.cn/api/paas/v4/",
            "zai": "https://open.bigmodel.cn/api/paas/v4/",
            "openai": None,
        }
        default_models = {
            "deepseek": "deepseek-chat",
            "alibaba": "qwen-plus",
            "dashscope": "qwen-plus",
            "bailian": "qwen-plus",
            "qwen": "qwen-plus",
            "glm": "glm-5.2",
            "zhipu": "glm-5.2",
            "zai": "glm-5.2",
            "openai": "gpt-4o-mini",
        }
        if not api_key:
            logger.warning("AI API Key 未配置，清洗功能不可用")
        base_url = ai_cfg.get("base_url") or default_base_urls.get(provider)
        client_kwargs = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self.client = OpenAI(
            **client_kwargs
        ) if api_key else None
        self.model = ai_cfg.get("model") or default_models.get(provider, "glm-5.2")
        self.max_tokens = ai_cfg.get("max_tokens", 2000)
        self.temperature = ai_cfg.get("temperature", 0.1)
        if self.client:
            logger.info(f"AI 清洗 provider={provider}, model={self.model}")

    async def clean_job(self, job: JobPost) -> JobPost:
        """清洗单个岗位"""
        if not self.client:
            return job

        try:
            prompt = self.CLEAN_PROMPT_TEMPLATE.format(
                title=job.title,
                company=job.company,
                salary_raw=f"{job.salary_min or ''}-{job.salary_max or ''}",
                city=job.city,
                description_preview=(job.description or "")[:200],
            )

            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )

            content = resp.choices[0].message.content
            # 解析 JSON
            cleaned = json.loads(content.replace("```json", "").replace("```", "").strip())

            job.category = cleaned.get("category", "")
            job.normalized_tags = cleaned.get("tags", [])
            job.quality_score = cleaned.get("quality_score", 0.0)
            job.is_active = cleaned.get("is_active", True)

        except Exception as e:
            logger.warning(f"AI 清洗失败 ({job.title}): {e}")

        return job

    async def clean_batch(self, jobs: list[JobPost]) -> list[JobPost]:
        """批量清洗"""
        cleaned = []
        for job in jobs:
            cleaned_job = await self.clean_job(job)
            cleaned.append(cleaned_job)
        logger.info(f"AI 清洗完成: {len(cleaned)} 条")
        return cleaned
