#!/usr/bin/env python3
"""Install the bundled job-crawler into a target-local virtual environment."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = SKILL_DIR / "assets" / "job-crawler"


def install(target: Path, source: Path = DEFAULT_SOURCE, force: bool = False) -> dict:
    target = target.expanduser().resolve()
    source = source.resolve()
    if not source.is_dir():
        raise ValueError("skill asset directory is missing: {}".format(source))
    if target.exists() and any(target.iterdir()) and not force:
        raise ValueError("target is not empty; use --force to replace it")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, dirs_exist_ok=True)
    (target / "data").mkdir(exist_ok=True)
    python = target / ".venv" / "bin" / "python"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(target / ".venv")], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-q", "-r", "requirements.txt"], cwd=str(target), check=True)
    return {"target": str(target), "python": str(python), "installed": True}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Install local job-crawler")
    parser.add_argument("--target", default="~/job-crawler")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(install(Path(args.target), Path(args.source), args.force), ensure_ascii=False))
        return 0
    except (ValueError, subprocess.CalledProcessError) as exc:
        print("install failed: {}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
