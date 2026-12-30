"""GPT Image MCP 服务（stdio）。供各类 Agent CLI 与 MCP 客户端调用。

工具：
- list_models        查看可用档位与默认值
- generate_image     文生图（文本 prompt → 图片文件）
- edit_image         图像编辑（1–16 张参考图 + 可选 mask / markup，支持 GIF、SVG 输出）
- create_variation   图片变体（官方接口已退役，内部用 edits 实现）
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from .client import GenerateOptions, ImageClient, ImageResult
from .config import Config, ConfigError, config_path, load_config

mcp = FastMCP("gpt-image")

Tier = Literal["fast", "quality"]


def _cfg() -> Config:
    return load_config()


def _require_output(output_path: str) -> str:
    """输出路径必填：防止图片静默写入默认目录并堆积大量文件。"""
    if not output_path or not output_path.strip():
        raise ValueError(
            "output_path 为必填项：请传入明确的输出位置（绝对路径、相对 output_dir 的路径，或目录）。"
        )
    return output_path.strip()


def _resolve_output(
    output_path: str | None,
    cfg: Config,
    ext: str,
    index: int | None,
    total: int,
    *,
    stamp: str | None = None,
) -> Path:
    """决定输出文件路径。

    - 指定文件路径：原样使用（相对路径基于 output_dir）
    - 指定目录或为空：自动生成文件名 gpt_image_时间戳.<ext>
    - n>1 时自动追加 _1、_2 …
    """
    base = Path(output_path).expanduser() if output_path else None
    if base is None or (base.exists() and base.is_dir()) or (output_path and output_path.endswith(("/", "\\"))):
        folder = base if base is not None else cfg.output_dir
        if not folder.is_absolute():
            folder = cfg.output_dir / folder
        ts = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
        path = folder / f"gpt_image_{ts}.{ext}"
    else:
        path = base if base.is_absolute() else cfg.output_dir / base
        if not path.suffix:
            path = path.with_suffix(f".{ext}")
    if total > 1:
        path = path.with_name(f"{path.stem}_{(index or 0) + 1}{path.suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _save(result: ImageResult, cfg: Config, output_path: str | None, ext_hint: str | None) -> dict:
    fmt = ext_hint or (result.raw_meta.get("output_format") or "png")
    if fmt == "jpeg":
        fmt = "jpg"
    saved: list[str] = []
    total = len(result.images)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for i, raw in enumerate(result.images):
        path = _resolve_output(output_path, cfg, fmt, i, total, stamp=stamp)
        path.write_bytes(raw)
        saved.append(str(path))
    partial_saved: list[str] = []
    for i, raw in enumerate(result.partials):
        first = Path(saved[0])
        p = first.with_name(f"{first.stem}.partial{i + 1}{first.suffix}")
        p.write_bytes(raw)
        partial_saved.append(str(p))
    out = {"files": saved, "count": len(saved), "meta": result.raw_meta}
    if partial_saved:
        out["partial_files"] = partial_saved
    return out


def _run(fn):
    try:
        return json.dumps({"ok": True, **fn()}, ensure_ascii=False, indent=2)
    except (ConfigError, ValueError, FileNotFoundError) as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - 把 API 错误原样返回给 Agent
        return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)


def _ext_for(opts: GenerateOptions) -> str:
    return opts.output_format or "png"


@mcp.tool()
def list_models() -> str:
    """列出已配置的模型档位。fast=速度档（默认），quality=质量档。"""
    def go():
        cfg = _cfg()
        return {
            "config_file": str(config_path()),
            "tiers": cfg.models,
            "default_tier": cfg.default_tier,
            "output_dir": str(cfg.output_dir),
        }
    return _run(go)


@mcp.tool()
def generate_image(
    prompt: str,
    output_path: str,
    tier: Tier | None = None,
    model: str = "",
    size: str = "auto",
    quality: str = "auto",
    background: str = "auto",
    output_format: str = "png",
    output_compression: int | None = None,
    n: int = 1,
    moderation: str = "auto",
    complexity: str = "",
    stream: bool = False,
    partial_images: int = 0,
    frame_count: int | None = None,
    frame_duration_ms: int | None = None,
    svg_model: str = "",
    svg_reasoning_effort: str = "",
    safety_identifier: str = "",
) -> str:
    """文生图。Agent 自行编写 prompt。

    Args:
        prompt: 图片描述（最多 32000 字符）。
        output_path: 【必填】输出位置，必须每次明确指定，不可留空。可为绝对路径（如 /path/to/cat.png）、相对 output_dir 的路径，或目录（自动命名）。未指定会被拒绝，以免图片堆积在默认目录。
        tier: 档位 fast（速度，默认）或 quality（质量）。
        model: 直接指定模型名，优先级高于 tier。
        size: auto、1024x1024、1536x1024、1024x1536，或自定义 WIDTHxHEIGHT（宽高须为 16 倍数，最大 3840）。
        quality: auto、low、medium、high、xhigh、max（xhigh/max 仅 sunburst/flare 系列）。
        background: auto、transparent、opaque。transparent 需 png 或 webp。
        output_format: png、webp、jpeg、gif（动图）、svg（矢量，需账户开通）。
        output_compression: 0–100，仅 webp/jpeg。
        n: 1–10 张。
        moderation: auto 或 low（较宽松）。
        complexity: low、medium、high，规划计算量（与 quality 独立）。
        stream: 是否流式；partial_images 0–3 时会把中间图保存为 *.partialN.ext。
        frame_count / frame_duration_ms: 仅 GIF，frame_count 2–16，frame_duration_ms ≥20。
        svg_model / svg_reasoning_effort: 仅 SVG 输出时使用。
        safety_identifier: 终端用户稳定 ID（≤128 字符），建议传哈希值。
    """
    def go():
        cfg = _cfg()
        _require_output(output_path)
        opts = GenerateOptions(
            n=n,
            size=size or None,
            quality=quality or None,
            background=background or None,
            output_format=output_format or None,
            output_compression=output_compression,
            moderation=moderation or None,
            complexity=complexity or None,
            stream=stream,
            partial_images=partial_images or None,
            frame_count=frame_count,
            frame_duration_ms=frame_duration_ms,
            svg_model=svg_model or None,
            svg_reasoning_effort=svg_reasoning_effort or None,
            safety_identifier=safety_identifier or None,
        )
        resolved = cfg.model_for(tier, model or None)
        with ImageClient(cfg) as client:
            result = client.generate(prompt=prompt, model=resolved, opts=opts)
        saved = _save(result, cfg, output_path, _ext_for(opts))
        return {"model": resolved, **saved}
    return _run(go)


@mcp.tool()
def edit_image(
    prompt: str,
    images: list[str],
    output_path: str,
    mask: str = "",
    markup: str = "",
    tier: Tier | None = None,
    model: str = "",
    size: str = "auto",
    quality: str = "auto",
    background: str = "auto",
    output_format: str = "png",
    output_compression: int | None = None,
    n: int = 1,
    input_fidelity: str = "",
    moderation: str = "auto",
    complexity: str = "",
    stream: bool = False,
    partial_images: int = 0,
    frame_count: int | None = None,
    frame_duration_ms: int | None = None,
    svg_model: str = "",
    svg_reasoning_effort: str = "",
    safety_identifier: str = "",
) -> str:
    """图像编辑 / 合成 / 风格迁移。

    Args:
        prompt: 编辑指令，描述要改什么、保留什么。
        images: 1–16 张参考图的本地路径（png/webp/jpg，单张 <50MB）。第一张为主图。
        output_path: 【必填】输出位置，必须每次明确指定，不可留空。可为绝对路径、相对 output_dir 的路径，或目录（自动命名）。
        mask: 可选 PNG 遮罩（需与主图同尺寸，带透明通道，透明处为可编辑区域）。仅对第一张图生效。
        markup: 可选透明 PNG 标注层（与主图同尺寸，仅 GPT Image 2.5 系列）。与 mask 不可同时使用。
        tier / model / size / quality / background / output_format / output_compression / n /
        moderation / complexity / stream / partial_images / frame_count / frame_duration_ms /
        svg_model / svg_reasoning_effort / safety_identifier: 同 generate_image。
        input_fidelity: high 或 low，保留输入图细节；gpt-image-2 系列必须留空。
    """
    def go():
        cfg = _cfg()
        _require_output(output_path)
        paths = [Path(p).expanduser() for p in images]
        opts = GenerateOptions(
            n=n,
            size=size or None,
            quality=quality or None,
            background=background or None,
            output_format=output_format or None,
            output_compression=output_compression,
            moderation=moderation or None,
            complexity=complexity or None,
            stream=stream,
            partial_images=partial_images or None,
            frame_count=frame_count,
            frame_duration_ms=frame_duration_ms,
            svg_model=svg_model or None,
            svg_reasoning_effort=svg_reasoning_effort or None,
            input_fidelity=input_fidelity or None,
            safety_identifier=safety_identifier or None,
        )
        resolved = cfg.model_for(tier, model or None)
        with ImageClient(cfg) as client:
            result = client.edit(
                prompt=prompt,
                model=resolved,
                images=paths,
                opts=opts,
                mask=Path(mask).expanduser() if mask else None,
                markup=Path(markup).expanduser() if markup else None,
            )
        saved = _save(result, cfg, output_path, _ext_for(opts))
        return {"model": resolved, **saved}
    return _run(go)


@mcp.tool()
def create_variation(
    image: str,
    output_path: str,
    prompt: str = "",
    tier: Tier | None = None,
    model: str = "",
    quality: str = "auto",
    size: str = "auto",
    n: int = 1,
) -> str:
    """生成图片变体。官方 /images/variations 已退役，这里改用 edits + prompt 实现。

    Args:
        image: 原图本地路径。
        output_path: 【必填】输出位置，必须每次明确指定，不可留空。可为绝对路径、相对 output_dir 的路径，或目录（自动命名）。
        prompt: 变体方向说明，留空则保持主体与构图做一个变体。
    """
    def go():
        cfg = _cfg()
        _require_output(output_path)
        opts = GenerateOptions(n=n, size=size or None, quality=quality or None)
        resolved = cfg.model_for(tier, model or None)
        with ImageClient(cfg) as client:
            kwargs = {"image": Path(image).expanduser(), "model": resolved, "opts": opts}
            if prompt:
                kwargs["prompt"] = prompt
            result = client.variation(**kwargs)
        saved = _save(result, cfg, output_path, "png")
        return {"model": resolved, **saved}
    return _run(go)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
