"""GPT Image HTTP 客户端，封装 /images/generations 与 /images/edits。

官方参考：
- https://developers.openai.com/api/reference/resources/images/methods/generate
- https://developers.openai.com/api/reference/resources/images/methods/edit/
- 变体接口 /images/variations 已退役，官方建议改用 edits + prompt（见 variation()）。
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .config import Config

# 官方文档中列出的取值（用于前置校验，给 Agent 清晰报错）
VALID_QUALITY = {"auto", "low", "medium", "high", "xhigh", "max"}
VALID_BACKGROUND = {"auto", "transparent", "opaque"}
VALID_FORMAT = {"png", "webp", "jpeg", "gif", "svg"}
VALID_MODERATION = {"auto", "low"}
VALID_COMPLEXITY = {"low", "medium", "high"}
VALID_FIDELITY = {"low", "high"}
VALID_REASONING = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}
STD_SIZES = {"auto", "1024x1024", "1536x1024", "1024x1536"}


class ImageAPIError(RuntimeError):
    """上游图像 API 返回错误或响应异常。"""


@dataclass
class GenerateOptions:
    """生成/编辑共用的可选参数，None 表示不发送，使用服务端默认值。"""

    n: int | None = None
    size: str | None = None
    quality: str | None = None
    background: str | None = None
    output_format: str | None = None
    output_compression: int | None = None
    moderation: str | None = None
    complexity: str | None = None
    # 流式
    stream: bool = False
    partial_images: int | None = None
    # 动图 GIF
    frame_count: int | None = None
    frame_duration_ms: int | None = None
    # SVG（需要账户开通 SVG 模型选择）
    svg_model: str | None = None
    svg_reasoning_effort: str | None = None
    # 编辑专用
    input_fidelity: str | None = None  # 仅 gpt-image-1.5 等模型支持；gpt-image-2 必须省略
    safety_identifier: str | None = None

    def validate(self) -> None:
        if self.n is not None and not 1 <= self.n <= 10:
            raise ValueError("n 必须在 1–10 之间")
        if self.quality is not None and self.quality not in VALID_QUALITY:
            raise ValueError(f"quality 取值无效：{self.quality}，可选 {sorted(VALID_QUALITY)}")
        if self.background is not None and self.background not in VALID_BACKGROUND:
            raise ValueError(f"background 取值无效：{self.background}")
        if self.output_format is not None and self.output_format not in VALID_FORMAT:
            raise ValueError(f"output_format 取值无效：{self.output_format}")
        if self.background == "transparent" and self.output_format not in (None, "png", "webp"):
            raise ValueError("background=transparent 时 output_format 必须为 png 或 webp")
        if self.output_compression is not None:
            if not 0 <= self.output_compression <= 100:
                raise ValueError("output_compression 必须在 0–100 之间")
            if self.output_format not in (None, "webp", "jpeg"):
                raise ValueError("output_compression 仅对 webp / jpeg 生效")
        if self.moderation is not None and self.moderation not in VALID_MODERATION:
            raise ValueError(f"moderation 取值无效：{self.moderation}")
        if self.complexity is not None and self.complexity not in VALID_COMPLEXITY:
            raise ValueError(f"complexity 取值无效：{self.complexity}")
        if self.partial_images is not None and not 0 <= self.partial_images <= 3:
            raise ValueError("partial_images 必须在 0–3 之间")
        if self.frame_count is not None:
            if self.output_format != "gif":
                raise ValueError("frame_count 仅在 output_format=gif 时使用")
            if not 2 <= self.frame_count <= 16:
                raise ValueError("frame_count 必须在 2–16 之间")
        if self.frame_duration_ms is not None:
            if self.output_format != "gif":
                raise ValueError("frame_duration_ms 仅在 output_format=gif 时使用")
            if self.frame_duration_ms < 20:
                raise ValueError("frame_duration_ms 最小为 20")
        if self.svg_reasoning_effort is not None and self.svg_reasoning_effort not in VALID_REASONING:
            raise ValueError(f"svg_reasoning_effort 取值无效：{self.svg_reasoning_effort}")
        if self.svg_model or self.svg_reasoning_effort:
            if self.output_format != "svg":
                raise ValueError("svg_model / svg_reasoning_effort 仅在 output_format=svg 时使用")
        if self.output_format == "svg":
            if self.n not in (None, 1):
                raise ValueError("SVG 输出时 n 必须为 1")
            if self.stream or self.partial_images:
                raise ValueError("SVG 输出不支持流式与 partial_images")
        if self.output_format == "gif" and (self.stream or self.partial_images):
            raise ValueError("GIF 输出不支持流式与 partial_images")
        if self.input_fidelity is not None and self.input_fidelity not in VALID_FIDELITY:
            raise ValueError(f"input_fidelity 取值无效：{self.input_fidelity}")
        if self.safety_identifier is not None and len(self.safety_identifier) > 128:
            raise ValueError("safety_identifier 长度不能超过 128 字符")
        if self.size is not None and self.size not in STD_SIZES:
            _check_custom_size(self.size)

    def to_fields(self) -> dict[str, str]:
        """转为 multipart 表单字段（仅 edits 使用；字符串形式）。"""
        return {key: _to_form(value) for key, value in self._pairs().items()}

    def to_json(self) -> dict[str, Any]:
        return dict(self._pairs())

    def _pairs(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "n": self.n,
            "size": self.size,
            "quality": self.quality,
            "background": self.background,
            "output_format": self.output_format,
            "output_compression": self.output_compression,
            "moderation": self.moderation,
            "complexity": self.complexity,
            "frame_count": self.frame_count,
            "frame_duration_ms": self.frame_duration_ms,
            "input_fidelity": self.input_fidelity,
            "safety_identifier": self.safety_identifier,
        }
        if self.stream:
            d["stream"] = True
            if self.partial_images is not None:
                d["partial_images"] = self.partial_images
        if self.svg_model or self.svg_reasoning_effort:
            svg: dict[str, Any] = {}
            if self.svg_model:
                svg["model"] = self.svg_model
            if self.svg_reasoning_effort:
                svg["reasoning"] = {"effort": self.svg_reasoning_effort}
            d["svg"] = svg
        return {k: v for k, v in d.items() if v is not None}


def _check_custom_size(size: str) -> None:
    try:
        w_s, h_s = size.lower().split("x")
        w, h = int(w_s), int(h_s)
    except ValueError as exc:
        raise ValueError(f"size 格式无效：{size}，应为 auto 或 WIDTHxHEIGHT") from exc
    if w <= 0 or h <= 0:
        raise ValueError("自定义尺寸的宽和高必须大于 0")
    if w % 16 or h % 16:
        raise ValueError("自定义尺寸的宽和高都必须是 16 的倍数")
    if max(w, h) > 3840:
        raise ValueError("最大边长为 3840")
    if max(w, h) / min(w, h) > 3:
        raise ValueError("宽高比必须在 1:3 到 3:1 之间")


def _to_form(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


@dataclass
class ImageResult:
    images: list[bytes] = field(default_factory=list)
    partials: list[bytes] = field(default_factory=list)
    raw_meta: dict[str, Any] = field(default_factory=dict)


MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class ImageClient:
    def __init__(self, config: Config, transport: httpx.BaseTransport | None = None):
        self._config = config
        self._transport = transport
        self._client = httpx.Client(
            base_url=config.url,
            headers={"Authorization": f"Bearer {config.key}"},
            timeout=config.timeout_seconds,
            transport=transport,
        )

    def __enter__(self) -> ImageClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------ generate
    def generate(self, *, prompt: str, model: str, opts: GenerateOptions) -> ImageResult:
        opts.validate()
        _check_prompt(prompt)
        body: dict[str, Any] = {"model": model, "prompt": prompt, **opts.to_json()}
        if opts.stream:
            return self._stream("/images/generations", json_body=body)
        data = self._post_json("/images/generations", body)
        return self._parse_response(data)

    # ---------------------------------------------------------------------- edit
    def edit(
        self,
        *,
        prompt: str,
        model: str,
        images: Iterable[Path],
        opts: GenerateOptions,
        mask: Path | None = None,
        markup: Path | None = None,
    ) -> ImageResult:
        opts.validate()
        _check_prompt(prompt)
        image_paths = list(images)
        if not 1 <= len(image_paths) <= 16:
            raise ValueError("edit 需要 1–16 张参考图")
        if mask and markup:
            raise ValueError("mask 与 markup 不能同时使用")

        files: list[tuple[str, tuple[str, bytes, str]]] = []
        for p in image_paths:
            files.append(("image[]", _file_tuple(p)))
        if mask:
            files.append(("mask", _file_tuple(mask)))
        if markup:
            files.append(("markup", _file_tuple(markup)))

        fields = {"model": model, "prompt": prompt, **opts.to_fields()}
        if opts.stream:
            return self._stream("/images/edits", data=fields, files=files)
        data = self._post_multipart("/images/edits", fields, files)
        return self._parse_response(data)

    # ------------------------------------------------------------------ variation
    def variation(
        self,
        *,
        image: Path,
        model: str,
        opts: GenerateOptions,
        prompt: str = "Create a variation of this image, keeping its subject, style and composition.",
    ) -> ImageResult:
        """官方 /images/variations 已退役，按官方建议用 edits + prompt 实现。"""
        return self.edit(prompt=prompt, model=model, images=[image], opts=opts)

    # ------------------------------------------------------------------ internals
    def _post_json(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(path, json=body)
        return _checked(resp)

    def _post_multipart(
        self,
        path: str,
        fields: dict[str, str],
        files: list[tuple[str, tuple[str, bytes, str]]],
    ) -> dict[str, Any]:
        resp = self._client.post(path, data=fields, files=files)
        return _checked(resp)

    def _download_url(self, url: str) -> bytes:
        """下载中转站返回的临时图片 URL，不附带 API Authorization 头。"""
        with httpx.Client(
            timeout=self._config.timeout_seconds,
            transport=self._transport,
            follow_redirects=True,
        ) as dl:
            resp = dl.get(url)
            resp.raise_for_status()
            return resp.content

    def _parse_response(self, data: dict[str, Any]) -> ImageResult:
        items = data.get("data") or []
        images: list[bytes] = []
        for item in items:
            if item.get("b64_json"):
                images.append(base64.b64decode(item["b64_json"]))
            elif item.get("url"):
                images.append(self._download_url(item["url"]))
        if not images:
            raise ImageAPIError(f"响应中没有图片数据：{str(data)[:300]}")
        meta = {k: v for k, v in data.items() if k != "data"}
        return ImageResult(images=images, raw_meta=meta)

    def _stream(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
    ) -> ImageResult:
        """解析 SSE：image_*.partial_image 与 image_*.completed 事件。"""
        result = ImageResult()
        if json_body is not None:
            ctx = self._client.stream("POST", path, json=json_body)
        else:
            ctx = self._client.stream("POST", path, data=data, files=files)
        with ctx as resp:
            if resp.status_code >= 400:
                resp.read()
                _checked(resp)
            event_type = ""
            for line in resp.iter_lines():
                if line.startswith("event:"):
                    event_type = line[6:].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                evt = json.loads(payload)
                etype = evt.get("type") or event_type
                b64 = evt.get("b64_json")
                if not b64:
                    continue
                raw = base64.b64decode(b64)
                if etype.endswith("partial_image"):
                    result.partials.append(raw)
                elif etype.endswith("completed"):
                    result.images.append(raw)
                    result.raw_meta = {k: v for k, v in evt.items() if k != "b64_json"}
        if not result.images:
            raise ImageAPIError("流式响应中未收到 completed 图片")
        return result


def _check_prompt(prompt: str) -> None:
    if not prompt or not prompt.strip():
        raise ValueError("prompt 不能为空")
    if len(prompt) > 32000:
        raise ValueError("prompt 超过 32000 字符上限")


def _file_tuple(path: Path) -> tuple[str, bytes, str]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在：{path}")
    mime = MIME_BY_EXT.get(path.suffix.lower(), "application/octet-stream")
    return (path.name, path.read_bytes(), mime)


def _checked(resp: httpx.Response) -> dict[str, Any]:
    if resp.status_code >= 400:
        try:
            err = resp.json().get("error", resp.text)
        except Exception:
            err = resp.text
        raise ImageAPIError(f"HTTP {resp.status_code}: {err}")
    return resp.json()
