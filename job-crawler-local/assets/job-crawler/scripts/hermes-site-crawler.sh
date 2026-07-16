#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${JOB_CRAWLER_PROJECT_DIR:-/root/jf_crawler}"
PROJECT_PYTHON="$PROJECT_DIR/.venv/bin/python"

if [ "$#" -ne 2 ] || [ "$1" != "--site" ]; then
  echo "Usage: $0 --site SITE_ID" >&2
  exit 2
fi
SITE_ID="$2"
if [[ ! "$SITE_ID" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
  echo "Invalid site ID: $SITE_ID" >&2
  exit 2
fi
if [ ! -x "$PROJECT_PYTHON" ]; then
  echo "Project virtual environment is missing: $PROJECT_PYTHON" >&2
  exit 1
fi

cd "$PROJECT_DIR"
run_started_at="$(date +%s)"
set +e
output="$("$PROJECT_PYTHON" -m src.main site-run --site "$SITE_ID")"
run_status=$?
set -e
printf '%s\n' "$output"
if [ "$run_status" -ne 0 ]; then
  exit "$run_status"
fi

processed_dir="$PROJECT_DIR/data/sites/$SITE_ID/processed"
if [ ! -d "$processed_dir" ]; then
  echo "No new exported job JSON was produced by this run" >&2
  exit 1
fi
latest_json="$(find "$processed_dir" -maxdepth 1 -type f \
  -name '*.json' ! -name '*_summary.json' -newermt "@$run_started_at" \
  -printf '%T@ %p\n' 2>/dev/null |
  sort -nr | sed -n '1{s/^[^ ]* //;p;}')"
if [ -z "$latest_json" ]; then
  echo "No new exported job JSON was produced by this run" >&2
  exit 1
fi

job_count="$("$PROJECT_PYTHON" - "$latest_json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    jobs = json.load(handle)
if not isinstance(jobs, list):
    raise SystemExit("exported job JSON must be an array")
print(len(jobs))
PY
)"
if [ "$job_count" -eq 0 ]; then
  echo "Exported job JSON is empty; skipping DingTalk document sync" >&2
  exit 1
fi

# Hermes owns DingTalk credentials; crawler settings remain in project config.
unset DINGTALK_CLIENT_ID DINGTALK_CLIENT_SECRET DINGTALK_OPERATOR_ID
if [ -f "$PROJECT_DIR/.hermes/.env" ]; then
  set -a
  . "$PROJECT_DIR/.hermes/.env"
  set +a
fi

"$PROJECT_PYTHON" "$PROJECT_DIR/scripts/sync-dingtalk-doc.py" \
  --site "$SITE_ID" \
  --input "$latest_json"
