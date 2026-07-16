"""配置加载工具"""

import os
from pathlib import Path
from typing import Optional
import yaml
from loguru import logger


def load_config(config_path: Optional[str] = None) -> dict:
    """加载配置，支持本地覆盖 config.local.yaml"""
    if not config_path:
        config_path = str(Path(__file__).parent.parent.parent / "config" / "config.yaml")

    with open(config_path) as f:
        config = yaml.safe_load(f)

    # 尝试加载本地覆盖配置
    local_path = config_path.replace(".yaml", ".local.yaml")
    if os.path.exists(local_path):
        with open(local_path) as f:
            local_config = yaml.safe_load(f)
            # 深度合并
            _deep_merge(config, local_config)
        logger.info("已加载本地覆盖配置")

    ai_cfg = config.setdefault("ai", {})

    # 从环境变量覆盖 AI 配置，便于服务器只改 .env 不改 YAML。
    env_overrides = {
        "AI_PROVIDER": "provider",
        "AI_BASE_URL": "base_url",
        "AI_MODEL": "model",
    }
    for env_name, cfg_key in env_overrides.items():
        env_value = os.environ.get(env_name, "")
        if env_value:
            ai_cfg[cfg_key] = env_value
            logger.info(f"从环境变量 {env_name} 读取 AI {cfg_key}")

    if not ai_cfg.get("api_key"):
        for env_name in (
            "AI_API_KEY",
            "DASHSCOPE_API_KEY",
            "BAILIAN_API_KEY",
            "ALIBABA_API_KEY",
            "QWEN_API_KEY",
            "ZAI_API_KEY",
            "GLM_API_KEY",
            "ZHIPUAI_API_KEY",
            "DEEPSEEK_API_KEY",
            "OPENAI_API_KEY",
        ):
            api_key = os.environ.get(env_name, "")
            if api_key:
                ai_cfg["api_key"] = api_key
                logger.info(f"从环境变量 {env_name} 读取 API Key")
                break

    return config


def _deep_merge(base: dict, override: dict):
    """递归合并字典"""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
