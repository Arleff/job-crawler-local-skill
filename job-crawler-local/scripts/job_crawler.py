#!/usr/bin/env python3
"""Portable command wrapper for an installed local job-crawler."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def target_python(target: Path) -> Path:
    python = target.expanduser().resolve() / ".venv" / "bin" / "python"
    if not python.is_file():
        raise ValueError("target virtual environment is missing: {}".format(python))
    return python


def forward(target: Path, args: list) -> int:
    python = target_python(target)
    return subprocess.run([str(python), "-m", "src.main"] + args, cwd=str(target.expanduser().resolve())).returncode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run local job-crawler")
    sub = parser.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install")
    install.add_argument("--target", default="~/job-crawler")
    install.add_argument("--force", action="store_true")
    register = sub.add_parser("register-url")
    register.add_argument("--target", default="~/job-crawler")
    register.add_argument("--url", required=True)
    configure = sub.add_parser("configure-site")
    configure.add_argument("--target", default="~/job-crawler")
    configure.add_argument("--site", required=True)
    configure.add_argument("--fields", required=True)
    configure.add_argument("--list-selector", required=True)
    run = sub.add_parser("run-site")
    run.add_argument("--target", default="~/job-crawler")
    run.add_argument("--site", required=True)
    args = parser.parse_args(argv)
    if args.command == "install":
        from install import main as install_main
        return install_main(["--target", args.target] + (["--force"] if args.force else []))
    try:
        if args.command == "register-url":
            return forward(Path(args.target), ["site-register", "--url", args.url])
        if args.command == "configure-site":
            return forward(Path(args.target), ["site-configure", "--site", args.site, "--fields", args.fields, "--list-selector", args.list_selector])
        return forward(Path(args.target), ["site-run", "--site", args.site])
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
