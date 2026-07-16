"""Print a compact crawler summary for schedulers and chat delivery."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: print-summary.py <summary-json>", file=sys.stderr)
        return 2

    summary_path = Path(sys.argv[1])
    with summary_path.open(encoding="utf-8") as f:
        summary = json.load(f)

    print("job-crawler finished")
    print(f"- platform: {summary.get('platform', '')}")
    print(f"- total_found: {summary.get('total_found', 0)}")
    print(f"- total_new: {summary.get('total_new', 0)}")
    print(f"- exported_at: {summary.get('exported_at', '')}")
    print(f"- summary_file: {summary_path}")

    errors = summary.get("errors") or []
    if errors:
        print("- errors:")
        for item in errors[:5]:
            print(f"  - {item}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
