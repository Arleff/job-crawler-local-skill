"""爬虫基类 — 所有平台爬虫继承此类"""

import abc
import time
import hashlib
from typing import Optional
from loguru import logger

import httpx
from fake_useragent import UserAgent
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models import JobPost, CrawlResult


class BaseCrawler(abc.ABC):
    """爬虫基类，提供通用能力"""

    def __init__(self, config: dict):
        self.config = config
        self.platform_name = ""
        self.base_url = ""
        self.delay = config.get("crawler", {}).get("request_delay_seconds", 3)
        self.use_ua_rotation = config.get("crawler", {}).get("user_agent_rotation", True)
        self.ua = UserAgent() if self.use_ua_rotation else None

    def _get_headers(self) -> dict:
        """生成请求头"""
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        if self.ua:
            headers["User-Agent"] = self.ua.random
        return headers

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def _fetch(self, url: str, client: httpx.AsyncClient) -> str:
        """带重试的 HTTP 请求"""
        logger.debug(f"Fetching: {url}")
        resp = await client.get(url, headers=self._get_headers(), timeout=30)
        resp.raise_for_status()
        time.sleep(self.delay)  # 防反爬
        return resp.text

    def _compute_hash(self, job: JobPost) -> str:
        """计算岗位 hash 用于去重"""
        raw = f"{job.title}|{job.company}|{job.city}|{job.source_id}"
        return hashlib.md5(raw.encode()).hexdigest()

    @abc.abstractmethod
    async def crawl(self) -> CrawlResult:
        """各平台爬虫实现此方法"""
        ...

    async def run(self) -> CrawlResult:
        """执行抓取"""
        logger.info(f"[{self.platform_name}] 开始抓取...")
        result = await self.crawl()
        logger.info(
            f"[{self.platform_name}] 完成: 共 {result.total_found} 条, "
            f"新增 {result.total_new} 条, 错误 {len(result.errors)}"
        )
        return result
