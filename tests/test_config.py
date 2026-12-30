import json

import pytest

from gpt_image_mcp.config import ConfigError, config_path, load_config


def test_default_tier_is_fast(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"url": "https://x/v1/", "key": "k"}), encoding="utf-8")
    cfg = load_config(p)
    assert cfg.url == "https://x/v1"
    assert cfg.default_tier == "fast"
    assert cfg.model_for() == "gpt-image-2.6-flare"
    assert cfg.model_for("quality") == "gpt-image-2.6-sunburst"
    assert cfg.model_for(model="custom-model") == "custom-model"


def test_config_path_honors_env_override(monkeypatch, tmp_path):
    custom = tmp_path / "custom.json"
    monkeypatch.setenv("GPT_IMAGE_MCP_CONFIG", str(custom))
    assert config_path() == custom


def test_missing_config_raises(tmp_path):
    with pytest.raises(ConfigError, match="未找到配置文件"):
        load_config(tmp_path / "nonexistent.json")


def test_invalid_json_raises(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ConfigError, match="JSON"):
        load_config(p)


@pytest.mark.parametrize(
    "payload",
    [
        {"url": "", "key": "k"},
        {"url": "https://x/v1", "key": ""},
        {"url": "https://x/v1", "key": "k", "models": {}},
        {"url": "https://x/v1", "key": "k", "default_tier": "missing"},
        {"url": "https://x/v1", "key": "k", "timeout_seconds": 0},
    ],
)
def test_invalid_config_values_raise(tmp_path, payload):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_unknown_tier_raises(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"url": "https://x/v1", "key": "k"}), encoding="utf-8")
    cfg = load_config(p)
    with pytest.raises(ConfigError, match="未知档位"):
        cfg.model_for("ultra")
