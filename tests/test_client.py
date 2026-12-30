import base64
import json

import httpx
import pytest

from gpt_image_mcp.client import GenerateOptions, ImageAPIError, ImageClient
from gpt_image_mcp.config import Config

PNG = base64.b64encode(b"\x89PNG-fake").decode()


def make_cfg() -> Config:
    return Config(
        url="https://example.test/v1",
        key="secret-test-key",
        models={"fast": "gpt-image-2.6-flare", "quality": "gpt-image-2.6-sunburst"},
    )


def test_generate_sends_model_and_options():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"] = req.url.path
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"created": 1, "data": [{"b64_json": PNG}], "output_format": "png"})

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        res = client.generate(
            prompt="a cat",
            model="gpt-image-2.6-flare",
            opts=GenerateOptions(size="1536x864", quality="xhigh", output_format="png"),
        )
    assert seen["path"] == "/v1/images/generations"
    assert seen["auth"] == "Bearer secret-test-key"
    assert seen["body"]["model"] == "gpt-image-2.6-flare"
    assert seen["body"]["size"] == "1536x864"
    assert seen["body"]["quality"] == "xhigh"
    assert res.images == [b"\x89PNG-fake"]


def test_generate_downloads_url_without_leaking_auth():
    seen_headers = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "example.test":
            return httpx.Response(200, json={"created": 1, "data": [{"url": "https://cdn.example/img.png"}]})
        seen_headers["cdn_auth"] = req.headers.get("authorization")
        return httpx.Response(200, content=b"\x89PNG-from-url")

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        res = client.generate(prompt="a dog", model="gpt-image-2.6-flare", opts=GenerateOptions())
    assert res.images == [b"\x89PNG-from-url"]
    assert seen_headers["cdn_auth"] is None


def test_edit_uses_multipart_with_mask(tmp_path):
    img = tmp_path / "a.png"
    img.write_bytes(b"img")
    mask = tmp_path / "m.png"
    mask.write_bytes(b"mask")
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["ctype"] = req.headers["content-type"]
        seen["body"] = req.content
        return httpx.Response(200, json={"created": 1, "data": [{"b64_json": PNG}]})

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        client.edit(prompt="change sky", model="gpt-image-2.6-sunburst", images=[img], mask=mask, opts=GenerateOptions())
    assert seen["ctype"].startswith("multipart/form-data")
    assert b'name="image[]"' in seen["body"]
    assert b'name="mask"' in seen["body"]


def test_variation_delegates_to_edit(tmp_path):
    img = tmp_path / "src.png"
    img.write_bytes(b"img")
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"] = req.url.path
        return httpx.Response(200, json={"created": 1, "data": [{"b64_json": PNG}]})

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        res = client.variation(image=img, model="gpt-image-2.6-flare", opts=GenerateOptions())
    assert seen["path"] == "/v1/images/edits"
    assert res.images == [b"\x89PNG-fake"]


def test_mask_and_markup_are_exclusive(tmp_path):
    img = tmp_path / "a.png"
    img.write_bytes(b"x")
    with ImageClient(make_cfg(), transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))) as client:
        with pytest.raises(ValueError):
            client.edit(prompt="p", model="m", images=[img], mask=img, markup=img, opts=GenerateOptions())


def test_http_error_raises_image_api_error():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ImageAPIError, match="HTTP 401"):
            client.generate(prompt="p", model="m", opts=GenerateOptions())


@pytest.mark.parametrize(
    "opts",
    [
        GenerateOptions(background="transparent", output_format="jpeg"),
        GenerateOptions(output_compression=50, output_format="png"),
        GenerateOptions(frame_count=4),
        GenerateOptions(size="1000x1000"),
        GenerateOptions(size="0x1024"),
        GenerateOptions(size="4096x1024"),
        GenerateOptions(size="256x1024"),
        GenerateOptions(n=3, output_format="svg"),
        GenerateOptions(quality="ultra"),
        GenerateOptions(safety_identifier="x" * 129),
    ],
)
def test_validation_rejects_invalid(opts):
    with pytest.raises(ValueError):
        opts.validate()


def test_stream_parses_partial_and_completed():
    sse = (
        "event: image_generation.partial_image\n"
        f'data: {{"type":"image_generation.partial_image","b64_json":"{PNG}","partial_image_index":0}}\n\n'
        "event: image_generation.completed\n"
        f'data: {{"type":"image_generation.completed","b64_json":"{PNG}"}}\n\n'
    )

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})

    with ImageClient(make_cfg(), transport=httpx.MockTransport(handler)) as client:
        res = client.generate(prompt="p", model="m", opts=GenerateOptions(stream=True, partial_images=1))
    assert len(res.partials) == 1
    assert len(res.images) == 1
