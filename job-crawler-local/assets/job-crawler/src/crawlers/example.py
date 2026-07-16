"""示例爬虫 — 展示如何实现一个平台爬虫"""

from loguru import logger
import httpx

from src.crawlers.base import BaseCrawler
from src.models import JobPost, CrawlResult


class ExampleCrawler(BaseCrawler):
    """示例：从某个招聘平台抓取"""

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "example_platform"
        platform_cfg = config.get("platforms", {}).get(self.platform_name, {})
        self.base_url = platform_cfg.get("base_url", "https://example.com/jobs")
        self.pages = platform_cfg.get("pages", 5)

    async def crawl(self) -> CrawlResult:
        """实现抓取逻辑"""
        result = CrawlResult(platform=self.platform_name)
        all_jobs = []

        async with httpx.AsyncClient() as client:
            for page in range(1, self.pages + 1):
                try:
                    url = f"{self.base_url}?page={page}"
                    html = await self._fetch(url, client)
                    # TODO: 解析 HTML，提取岗位列表
                    # soup = BeautifulSoup(html, 'lxml')
                    # for item in soup.select('.job-item'):
                    #     job = JobPost(...)
                    #     all_jobs.append(job)

                    logger.info(f"  第 {page} 页抓取完成")
                except Exception as e:
                    result.errors.append(f"第{page}页: {e}")
                    logger.warning(f"  第 {page} 页失败: {e}")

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
        return result
