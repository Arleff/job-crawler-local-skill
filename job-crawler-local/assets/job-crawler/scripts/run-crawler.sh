#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${JOB_CRAWLER_PROJECT_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

cd "$PROJECT_DIR"

if [ -f ".env" ]; then
  set -a
  . ./.env
  set +a
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${JOB_CRAWLER_VENV_DIR:-$PROJECT_DIR/.venv}"
PLATFORM="${JOB_CRAWLER_PLATFORM:-tianchang}"
AI_CLEAN="${JOB_CRAWLER_AI_CLEAN:-false}"
OUTPUT_FORMAT="${JOB_CRAWLER_OUTPUT_FORMAT:-both}"

if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

. "$VENV_DIR/bin/activate"

if [ ! -f "$VENV_DIR/.deps-ok" ] || [ requirements.txt -nt "$VENV_DIR/.deps-ok" ]; then
  echo "Installing or refreshing Python dependencies..."
  python -m pip install -q --upgrade pip
  python -m pip install -q -r requirements.txt
  touch "$VENV_DIR/.deps-ok"
fi

if [ "$#" -gt 0 ]; then
  python -m src.main "$@"
else
  args=(crawl --platform "$PLATFORM" --output-format "$OUTPUT_FORMAT")
  if [ "$AI_CLEAN" = "true" ]; then
    args+=(--ai-clean)
  else
    args+=(--no-ai-clean)
  fi
  python -m src.main "${args[@]}"
fi

latest_summary="$(find data/processed -maxdepth 1 -type f \
  -name '*_summary.json' -printf '%T@ %p\n' 2>/dev/null |
  sort -nr | sed -n '1{s/^[^ ]* //;p;}' || true)"
if [ -n "$latest_summary" ]; then
  python scripts/print-summary.py "$latest_summary"
fi
