"""配置加载。

配置文件默认位置（用户级目录，跨平台）：
    Windows: C:\\Users\\<用户>\\.gpt_image_mcp\\config.json
    Linux / macOS: ~/.gpt_image_mcp/config.json

可用环境变量 GPT_IMAGE_MCP_CONFIG 指定其他路径。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_DIR = Path.home() / ".gpt_image_mcp"
DEFAULT_CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULT_FAST_MODEL = "gpt-image-2.6-flare"
DEFAULT_QUALITY_MODEL = "gpt-image-2.6-sunburst"


class ConfigError(RuntimeError):
    """配置缺失或无效时抛出的异常。"""


@dataclass
class Config:
    url: str
    key: str
    models: dict[str, str] = field(default_factory=dict)
    default_tier: str = "fast"
    output_dir: Path = field(default_factory=lambda: Path.home() / "gpt_image_output")
    timeout_seconds: float = 300.0

    def model_for(self, tier: str | None = None, model: str | None = None) -> str:
        """解析最终使用的模型：显式 model > 档位 tier > 默认档位。"""
        if model:
            return model
        name = tier or self.default_tier
        if name not in self.models:
            raise ConfigError(f"未知档位 {name!r}，可选：{', '.join(self.models)}")
        return self.models[name]


def config_path() -> Path:
    """返回当前生效的配置文件路径。"""
    env = os.environ.get("GPT_IMAGE_MCP_CONFIG")
    return Path(env).expanduser() if env else DEFAULT_CONFIG_PATH


def load_config(path: Path | None = None) -> Config:
    """从 JSON 文件加载并校验配置。"""
    path = path or config_path()
    if not path.is_file():
        raise ConfigError(
            f"未找到配置文件：{path}\n"
            "请复制项目内 config.example.json 到该路径并填写 url 与 key。"
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件 JSON 格式错误：{path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"配置文件顶层必须为 JSON 对象：{path}")

    url = str(raw.get("url", "")).strip().rstrip("/")
    key = str(raw.get("key", "")).strip()
    if not url or not key:
        raise ConfigError("配置缺少 url 或 key")

    raw_models = raw.get("models")
    if raw_models is None:
        models = {
            "fast": DEFAULT_FAST_MODEL,
            "quality": DEFAULT_QUALITY_MODEL,
        }
    elif isinstance(raw_models, dict) and raw_models:
        models = {str(k): str(v) for k, v in raw_models.items()}
    else:
        raise ConfigError("配置中的 models 必须为非空对象")

    default_tier = str(raw.get("default_tier", "fast"))
    if default_tier not in models:
        raise ConfigError(f"default_tier={default_tier!r} 不在 models 中")

    output_dir = Path(raw.get("output_dir") or (Path.home() / "gpt_image_output")).expanduser()

    try:
        timeout = float(raw.get("timeout_seconds", 300))
    except (TypeError, ValueError) as exc:
        raise ConfigError("timeout_seconds 必须为正数") from exc
    if timeout <= 0:
        raise ConfigError("timeout_seconds 必须大于 0")

    return Config(
        url=url,
        key=key,
        models=models,
        default_tier=default_tier,
        output_dir=output_dir,
        timeout_seconds=timeout,
    )
