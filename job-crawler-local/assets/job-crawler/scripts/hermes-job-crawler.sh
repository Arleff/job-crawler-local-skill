#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${JOB_CRAWLER_PROJECT_DIR:-/root/jf_crawler}"
cd "$PROJECT_DIR"

if [ -f ".env" ]; then
  set -a
  . ./.env
  set +a
fi

run_started_at="$(date +%s)"
output="$("$PROJECT_DIR/scripts/run-crawler.sh")"
printf '%s\n' "$output"

latest_json="$(find "$PROJECT_DIR/data/processed" -maxdepth 1 -type f \
  -name '*.json' ! -name '*_summary.json' -newermt "@$run_started_at" \
  -printf '%T@ %p\n' 2>/dev/null |
  sort -nr | sed -n '1{s/^[^ ]* //;p;}')"
if [ -z "$latest_json" ]; then
  echo "No new exported job JSON was produced by this run" >&2
  exit 1
fi

job_count="$("$PROJECT_DIR/.venv/bin/python" - "$latest_json" <<'PY'
import json
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    data = json.load(f)
if not isinstance(data, list):
    raise SystemExit("exported job JSON must be an array")
print(len(data))
PY
)"
if [ "$job_count" -eq 0 ]; then
  echo "Exported job JSON is empty; skipping DingTalk document sync" >&2
  exit 1
fi

# Hermes owns DingTalk app credentials; project .env owns crawler settings.
if [ -f "$PROJECT_DIR/.hermes/.env" ]; then
  set -a
  . "$PROJECT_DIR/.hermes/.env"
  set +a
fi

"$PROJECT_DIR/.venv/bin/python" \
  "$PROJECT_DIR/scripts/sync-dingtalk-doc.py" \
  --input "$latest_json"
