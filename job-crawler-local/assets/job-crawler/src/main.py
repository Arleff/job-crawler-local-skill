"""主入口 — CLI 命令"""

import asyncio
import json
from pathlib import Path
import click
import yaml
from loguru import logger

from src.utils.config import load_config
from src.utils.log import setup_logging
from src.crawlers.example import ExampleCrawler
from src.crawlers.generic import GenericCrawler, write_runtime_config_sample
from src.crawlers.tianchang import TianchangCrawler
from src.processors.cleaner import JobCleaner
from src.processors.dedup import Deduplicator
from src.processors.rule_cleaner import RuleCleaner
from src.output.writer import OutputWriter
from src.sites.service import SiteRunResult, SiteService


@click.group()
@click.option("--config", "-c", default=None, help="配置文件路径")
@click.pass_context
def cli(ctx, config):
    """job-crawler: 招聘岗位自动抓取系统"""
    ctx.ensure_object(dict)
    cfg = load_config(config)
    setup_logging(cfg)
    ctx.obj["config"] = cfg


@cli.command()
@click.option("--platform", "-p", default="all", help="指定抓取平台")
@click.option("--output-format", type=click.Choice(["json", "csv", "both"]), default=None, help="临时覆盖输出格式")
@click.option("--ai-clean/--no-ai-clean", default=False, show_default=True, help="是否执行 AI 清洗")
@click.pass_context
def crawl(ctx, platform, output_format, ai_clean):
    """执行抓取"""
    config = ctx.obj["config"]
    if output_format:
        config.setdefault("output", {})["format"] = output_format
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(_run_crawl(config, platform, ai_clean=ai_clean))


async def _run_crawl(config: dict, platform: str, *, ai_clean: bool = False):
    """异步执行抓取流程"""
    logger.info("=" * 40)
    logger.info("job-crawler 抓取任务开始")
    logger.info("=" * 40)

    # 1. 执行抓取
    crawler_map = {
        "tianchang": TianchangCrawler,
        "example_platform": ExampleCrawler,
    }
    if platform == "all":
        crawlers = list(crawler_map.values())
    elif platform in crawler_map:
        crawlers = [crawler_map[platform]]
    else:
        logger.error(f"未知平台: {platform}")
        return

    for CrawlerCls in crawlers:
        crawler = CrawlerCls(config)
        result = await crawler.run()

        if not result.jobs:
            logger.warning("未抓取到新岗位")
            continue

        # 2. 确定性规则清洗；AI 仅在显式开启时运行。
        logger.info("开始规则清洗...")
        result.jobs = RuleCleaner().clean_batch(result.jobs)
        for job in result.jobs:
            Deduplicator.refresh_hash(job)

        if ai_clean:
            logger.info("开始 AI 清洗...")
            cleaner = JobCleaner(config)
            result.jobs = await cleaner.clean_batch(result.jobs)

        # 3. 去重
        logger.info("执行去重...")
        dedup = Deduplicator()
        result.jobs = dedup.deduplicate(result.jobs)
        result.total_new = len(result.jobs)
        logger.info(f"去重后新增: {result.total_new} 条")

        # 4. 导出
        logger.info("导出数据...")
        writer = OutputWriter(config)
        writer.write(result)

    logger.info("=" * 40)
    logger.info("抓取任务完成")
    logger.info("=" * 40)


@cli.command("crawl-url")
@click.option("--url", required=True, help="起始 URL")
@click.option("--fields", "fields_source", default="", help="字段配置 JSON/YAML 字符串，或 @path 文件")
@click.option("--list-selector", default="", help="列表项 CSS selector")
@click.option("--next-selector", default="", help="下一页链接 CSS selector")
@click.option("--page-url-template", default="", help="分页 URL 模板，例如 https://x/jobs?page={page}")
@click.option("--max-pages", default=1, show_default=True, type=int, help="最多抓取页数")
@click.option("--platform", default="generic_url", show_default=True, help="输出平台名称")
@click.option("--output-format", type=click.Choice(["json", "csv", "both"]), default=None, help="临时覆盖输出格式")
@click.option("--ai-clean/--no-ai-clean", default=False, show_default=True, help="是否执行 AI 清洗")
@click.option("--skip-history-dedup", is_flag=True, help="跳过历史 hash 去重，适合调试新 URL/字段配置")
@click.option("--tianchang-defaults", is_flag=True, help="使用天长招聘默认 selector，并允许局部覆盖")
@click.option("--write-sample", default="", help="写出字段配置样例到指定路径后退出")
@click.pass_context
def crawl_url(
    ctx,
    url,
    fields_source,
    list_selector,
    next_selector,
    page_url_template,
    max_pages,
    platform,
    output_format,
    ai_clean,
    skip_history_dedup,
    tianchang_defaults,
    write_sample,
):
    """按 URL + selector 字段配置执行一次通用抓取。"""
    if write_sample:
        write_runtime_config_sample(write_sample)
        click.echo(f"已写出样例: {write_sample}")
        return

    config = ctx.obj["config"]
    if output_format:
        config.setdefault("output", {})["format"] = output_format

    runtime = _build_generic_runtime(
        url=url,
        fields_source=fields_source,
        list_selector=list_selector,
        next_selector=next_selector,
        page_url_template=page_url_template,
        max_pages=max_pages,
        platform=platform,
        tianchang_defaults=tianchang_defaults,
    )
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(_run_generic_crawl(config, runtime, ai_clean=ai_clean, skip_history_dedup=skip_history_dedup))


def _build_generic_runtime(
    *,
    url: str,
    fields_source: str,
    list_selector: str,
    next_selector: str,
    page_url_template: str,
    max_pages: int,
    platform: str,
    tianchang_defaults: bool,
) -> dict:
    if tianchang_defaults:
        runtime = GenericCrawler.default_tianchang_runtime(url, max_pages=max_pages)
    else:
        runtime = {"url": url, "platform": platform, "max_pages": max_pages}

    if fields_source:
        runtime.update(_load_fields_source(fields_source))
    if list_selector:
        runtime["list_selector"] = list_selector
    if next_selector:
        runtime["next_selector"] = next_selector
    if page_url_template:
        runtime["page_url_template"] = page_url_template
    if platform:
        runtime["platform"] = platform

    if not runtime.get("list_selector"):
        raise click.ClickException("需要提供 --list-selector，或使用 --tianchang-defaults")
    if not runtime.get("fields"):
        raise click.ClickException("需要提供 --fields 字段配置，或使用 --tianchang-defaults")
    return runtime


def _load_fields_source(source: str) -> dict:
    if source.startswith("@"):
        text = Path(source[1:]).read_text(encoding="utf-8")
    else:
        text = source
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise click.ClickException("--fields 必须是 JSON/YAML 对象")
    return data


def _site_result_payload(result: SiteRunResult) -> dict:
    paths = {}
    for name in ("json", "csv", "summary"):
        path = getattr(result, name + "_path")
        if path is not None:
            paths[name] = str(path)
    return {
        "site_id": result.site_id,
        "status": result.status,
        "failure_reason": result.failure_reason,
        "count": result.count,
        "paths": paths,
    }


@cli.command("site-register")
@click.option("--url", required=True, help="站点招聘列表 URL")
@click.option("--name", default="", help="站点显示名称")
@click.pass_context
def site_register(ctx, url, name):
    """注册一个独立站点。"""
    try:
        record = SiteService(Path.cwd(), ctx.obj["config"]).register(url, name)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(
        json.dumps(
            {
                "site_id": record.site_id,
                "status": "registered",
                "failure_reason": "",
                "count": 0,
                "paths": {
                    "config": str(record.paths.config_path),
                    "state": str(record.paths.state_path),
                    "processed": str(record.paths.processed_dir),
                },
            },
            ensure_ascii=False,
        )
    )


@cli.command("site-configure")
@click.option("--site", "site_id", required=True, help="站点 ID")
@click.option("--fields", "fields_source", required=True, help="字段 mapping，支持 @path")
@click.option("--list-selector", required=True, help="列表项 CSS selector")
@click.pass_context
def site_configure(ctx, site_id, fields_source, list_selector):
    """保存站点的确定性 selector 配置。"""
    data = _load_fields_source(fields_source)
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else data
    try:
        record = SiteService(Path.cwd(), ctx.obj["config"]).configure(
            site_id, fields=fields, list_selector=list_selector
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise click.ClickException(str(exc))
    click.echo(
        json.dumps(
            {
                "site_id": record.site_id,
                "status": "configured",
                "failure_reason": "",
                "count": 0,
                "paths": {"config": str(record.paths.config_path)},
            },
            ensure_ascii=False,
        )
    )


@cli.command("site-run")
@click.option("--site", "site_id", required=True, help="站点 ID")
@click.pass_context
def site_run(ctx, site_id):
    """探测并运行一个已配置站点。"""
    try:
        result = asyncio.run(
            SiteService(Path.cwd(), ctx.obj["config"]).run(site_id)
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise click.ClickException(str(exc))
    click.echo(json.dumps(_site_result_payload(result), ensure_ascii=False))
    if result.status != "exported":
        ctx.exit(1)


async def _run_generic_crawl(config: dict, runtime: dict, *, ai_clean: bool, skip_history_dedup: bool = False):
    logger.info("=" * 40)
    logger.info("job-crawler 通用 URL 抓取开始")
    logger.info("=" * 40)

    result = await GenericCrawler(config, runtime).run()
    if not result.jobs:
        logger.warning("未抓取到岗位")
        return

    logger.info("开始规则清洗...")
    result.jobs = RuleCleaner().clean_batch(result.jobs)
    for job in result.jobs:
        Deduplicator.refresh_hash(job)

    if ai_clean:
        logger.info("开始 AI 清洗...")
        cleaner = JobCleaner(config)
        result.jobs = await cleaner.clean_batch(result.jobs)

    if skip_history_dedup:
        logger.info("跳过历史 hash 去重")
        result.total_new = len(result.jobs)
    else:
        logger.info("执行去重...")
        dedup = Deduplicator()
        result.jobs = dedup.deduplicate(result.jobs)
        result.total_new = len(result.jobs)

    logger.info("导出数据...")
    writer = OutputWriter(config)
    writer.write(result)

    print(
        json.dumps(
            {
                "platform": result.platform,
                "total_found": result.total_found,
                "total_new": result.total_new,
                "errors": result.errors,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    logger.info("=" * 40)
    logger.info("job-crawler 通用 URL 抓取完成")
    logger.info("=" * 40)


@cli.command()
def list_platforms():
    """列出可用的平台"""
    click.echo("可用平台:")
    click.echo("  tianchang         - 天长网招聘 (job.mytianchang.com)")
    click.echo("  example_platform  - 示例平台 (需配置 URL)")
    click.echo("  generic_url       - 通用 URL + CSS selector 抓取")


@cli.command()
@click.pass_context
def clean(ctx):
    """仅执行清洗（对已有数据）"""
    config = ctx.obj["config"]
    clean_data_dir = Path("data/raw")
    if not clean_data_dir.exists():
        click.echo("没有找到原始数据")
        return
    click.echo(f"待清洗数据目录: {clean_data_dir}")


if __name__ == "__main__":
    cli()
