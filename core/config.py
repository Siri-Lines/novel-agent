"""配置加载：.env（密钥） + config.yaml（全局参数）。"""
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


@lru_cache
def get_config() -> dict:
    with open(PROJECT_ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_path(path_str: str) -> Path:
    """config 中的相对路径一律基于项目根目录解析。"""
    p = Path(path_str)
    return p if p.is_absolute() else PROJECT_ROOT / p
