#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${JOB_CRAWLER_PROJECT_DIR:-/root/jf_crawler}"
BAILIAN_BASE_URL="${BAILIAN_BASE_URL:-https://llm-n1mri68rn5yvfcj9.cn-beijing.maas.aliyuncs.com/compatible-mode/v1}"
BAILIAN_MODEL="${BAILIAN_MODEL:-qwen-plus}"

if [ ! -d "$PROJECT_DIR" ]; then
  echo "Project directory not found: $PROJECT_DIR" >&2
  exit 1
fi

if [ -z "${DASHSCOPE_API_KEY:-}" ]; then
  printf "请输入阿里百炼 DASHSCOPE_API_KEY（输入不会显示）: " >&2
  stty -echo 2>/dev/null || true
  IFS= read -r DASHSCOPE_API_KEY
  stty echo 2>/dev/null || true
  printf "\n" >&2
fi

if [ -z "${DASHSCOPE_API_KEY:-}" ]; then
  echo "DASHSCOPE_API_KEY 不能为空" >&2
  exit 1
fi

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="python3"
fi

export PROJECT_DIR BAILIAN_BASE_URL BAILIAN_MODEL DASHSCOPE_API_KEY

"$PYTHON_BIN" - <<'PY'
from pathlib import Path
import os
import yaml

project = Path(os.environ["PROJECT_DIR"])
base_url = os.environ["BAILIAN_BASE_URL"].rstrip("/")
model = os.environ["BAILIAN_MODEL"]
api_key = os.environ["DASHSCOPE_API_KEY"]


def update_env(path: Path, updates: dict, clear_keys: set) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen = set()
    out = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            out.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in updates:
            out.append(f"{key}={updates[key]}")
            seen.add(key)
        elif key in clear_keys:
            out.append(f"{key}=")
            seen.add(key)
        else:
            out.append(line)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}={value}")
    for key in sorted(clear_keys):
        if key not in seen:
            out.append(f"{key}=")
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    path.chmod(0o600)


old_ai_keys = {
    "ZAI_API_KEY",
    "GLM_API_KEY",
    "ZHIPUAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GLM_BASE_URL",
    "OPENAI_BASE_URL",
}

update_env(
    project / ".env",
    {
        "AI_PROVIDER": "alibaba",
        "AI_MODEL": model,
        "AI_BASE_URL": base_url,
        "DASHSCOPE_API_KEY": api_key,
        "JOB_CRAWLER_PROJECT_DIR": str(project),
    },
    old_ai_keys,
)

hermes_env = project / ".hermes" / ".env"
update_env(
    hermes_env,
    {
        "DASHSCOPE_API_KEY": api_key,
        "DASHSCOPE_BASE_URL": base_url,
    },
    old_ai_keys,
)

local_cfg = project / "config" / "config.local.yaml"
cfg = yaml.safe_load(local_cfg.read_text(encoding="utf-8")) if local_cfg.exists() and local_cfg.read_text(encoding="utf-8").strip() else {}
if not isinstance(cfg, dict):
    cfg = {}
ai = cfg.get("ai")
if not isinstance(ai, dict):
    ai = {}
ai.update({
    "provider": "alibaba",
    "model": model,
    "base_url": base_url,
    "api_key": "",
})
cfg["ai"] = ai
local_cfg.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
local_cfg.chmod(0o600)

hermes_cfg_path = project / ".hermes" / "config.yaml"
hermes_cfg = yaml.safe_load(hermes_cfg_path.read_text(encoding="utf-8")) if hermes_cfg_path.exists() and hermes_cfg_path.read_text(encoding="utf-8").strip() else {}
if not isinstance(hermes_cfg, dict):
    hermes_cfg = {}
hermes_model = hermes_cfg.get("model")
if not isinstance(hermes_model, dict):
    hermes_model = {}
hermes_model.update({
    "provider": "alibaba",
    "default": model,
    "base_url": base_url,
    "api_mode": "chat_completions",
})
hermes_cfg["model"] = hermes_model
hermes_cfg_path.write_text(yaml.safe_dump(hermes_cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")

print("已写入阿里百炼配置：")
print(f"  project={project}")
print("  provider=alibaba")
print(f"  model={model}")
print(f"  base_url={base_url}")
print("  DASHSCOPE_API_KEY=SET")
PY

if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files hermes-gateway.service >/dev/null 2>&1; then
  systemctl daemon-reload || true
  systemctl restart hermes-gateway
  sleep 3
  systemctl show hermes-gateway -p ActiveState -p SubState -p MainPID -p ExecMainStatus
fi

echo "切换完成。可运行以下命令测试："
echo "cd $PROJECT_DIR && .hermes/bin/hermes -z '只回复 OK' --provider alibaba -m '$BAILIAN_MODEL' --safe-mode"
