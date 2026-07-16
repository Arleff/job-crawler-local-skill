#!/usr/bin/env python3
"""Sync one exported job JSON file to a persistent DingTalk document."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from src.integrations.dingtalk_docs import DingTalkAPIError, DingTalkDocsClient


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="同步招聘 JSON 到钉钉文档")
    parser.add_argument("--site", required=True, help="站点 ID")
    parser.add_argument("--input", required=True, help="岗位 JSON 文件")
    parser.add_argument(
        "--state",
        default=None,
        help="钉钉文档状态文件",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="首次创建时使用的文档标题",
    )
    args = parser.parse_args(argv)
    if args.state is None:
        args.state = "data/sites/{}/dingtalk-doc.json".format(args.site)
    if args.title is None:
        args.title = os.environ.get(
            "DINGTALK_DOC_TITLE", "招聘数据 - {}".format(args.site)
        )
    return args


def load_jobs(path: Path) -> list:
    if not path.is_file():
        raise ValueError(f"文件不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取岗位 JSON: {exc}") from None
    if not isinstance(data, list):
        raise ValueError("岗位 JSON 顶层必须是数组")
    if any(not isinstance(job, dict) for job in data):
        raise ValueError("每条岗位必须是对象")
    return data


def main() -> int:
    args = parse_args()
    try:
        jobs = load_jobs(Path(args.input))
        if not jobs:
            raise ValueError(
                "Exported job JSON is empty; skipping DingTalk document sync"
            )
        required = {
            "DINGTALK_CLIENT_ID": os.environ.get("DINGTALK_CLIENT_ID", ""),
            "DINGTALK_CLIENT_SECRET": os.environ.get("DINGTALK_CLIENT_SECRET", ""),
            "DINGTALK_OPERATOR_ID": os.environ.get("DINGTALK_OPERATOR_ID", ""),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError("缺少钉钉配置: " + ", ".join(missing))

        state_path = Path(args.state)
        with DingTalkDocsClient(
            client_id=required["DINGTALK_CLIENT_ID"],
            client_secret=required["DINGTALK_CLIENT_SECRET"],
            operator_id=required["DINGTALK_OPERATOR_ID"],
        ) as client:
            result = client.sync_jobs(
                jobs,
                state_path=state_path,
                title=args.title,
                site_id=args.site,
            )
        print(
            json.dumps(
                {
                    "created": result["created"],
                    "count": len(jobs),
                    "url": result.get("url", ""),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except (ValueError, DingTalkAPIError) as exc:
        print(f"钉钉文档同步失败: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
