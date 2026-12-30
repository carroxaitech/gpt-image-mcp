import json
from pathlib import Path

import pytest

from gpt_image_mcp import server
from gpt_image_mcp.client import ImageResult
from gpt_image_mcp.config import Config


def make_cfg(tmp_path: Path) -> Config:
    return Config(
        url="https://example.test/v1",
        key="super-secret-key",
        models={"fast": "gpt-image-2.6-flare", "quality": "gpt-image-2.6-sunburst"},
        output_dir=tmp_path / "out",
    )


def test_output_path_required():
    for bad in ("", "   "):
        with pytest.raises(ValueError, match="output_path"):
            server._require_output(bad)
    assert server._require_output(" /tmp/x.png ") == "/tmp/x.png"


def test_resolve_output_file_and_relative(tmp_path):
    cfg = make_cfg(tmp_path)
    p = server._resolve_output("sub/cat", cfg, "png", 0, 1)
    assert p == cfg.output_dir / "sub" / "cat.png"
    assert p.parent.is_dir()


def test_save_batch_directory_uses_consistent_stamp_and_partials(tmp_path):
    cfg = make_cfg(tmp_path)
    target_dir = tmp_path / "batch"
    target_dir.mkdir()
    res = ImageResult(
        images=[b"img1", b"img2"],
        partials=[b"part1"],
        raw_meta={"output_format": "jpeg"},
    )
    saved = server._save(res, cfg, str(target_dir), "jpeg")
    assert saved["count"] == 2
    f1, f2 = Path(saved["files"][0]), Path(saved["files"][1])
    assert f1.suffix == ".jpg" and f2.suffix == ".jpg"
    assert f1.stem.endswith("_1") and f2.stem.endswith("_2")
    assert f1.stem[:-2] == f2.stem[:-2]
    assert f1.read_bytes() == b"img1"
    assert f2.read_bytes() == b"img2"
    partial = Path(saved["partial_files"][0])
    assert partial.read_bytes() == b"part1"


def test_list_models_hides_api_key(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps({"url": "https://example.test/v1", "key": "super-secret-key"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("GPT_IMAGE_MCP_CONFIG", str(cfg_file))
    payload = json.loads(server.list_models())
    assert payload["ok"] is True
    assert payload["default_tier"] == "fast"
    assert "super-secret-key" not in json.dumps(payload)


def test_run_wraps_errors():
    payload = json.loads(server._run(lambda: (_ for _ in ()).throw(ValueError("bad input"))))
    assert payload == {"ok": False, "error": "bad input"}
