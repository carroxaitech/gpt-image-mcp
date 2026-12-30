# gpt-image-mcp

English | [简体中文](./README_zh.md)

A lightweight local **stdio** [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for **GPT Image** generation, editing, and variations, built for Agent CLIs and MCP-compatible clients (Claude Code, Codex, Cursor, Antigravity CLI, Grok CLI, etc.).

## Features

- **4 focused MCP tools**: `list_models`, `generate_image`, `edit_image`, `create_variation`
- **Model tiers**: Configure `fast` (speed) and `quality` (high-detail) tiers in `config.json`, or override per call via `model`
- **Full GPT Image parameter support**:
  - Custom sizes (`WxH`, multiples of 16 up to `3840`, aspect ratio `1:3`–`3:1`), `quality` (`auto/low/medium/high/xhigh/max`), `background` (`auto/transparent/opaque`), `moderation`, `complexity`
  - Multiple output formats: `png`, `webp`, `jpeg`, `gif` (`frame_count`, `frame_duration_ms`), and `svg` (`svg_model`, `svg_reasoning_effort`)
  - Multi-image editing (1–16 reference images) with optional `mask` or `markup` and `input_fidelity`
  - SSE streaming with `partial_images` saved alongside final outputs (`*.partialN.<ext>`)
- **Explicit output paths**: `output_path` is required on every generation/edit/variation call so files never pile up silently in a default folder
- **OpenAI-compatible gateways**: Works with official OpenAI endpoints as well as compatible relays/gateways (supports both `b64_json` and `url` responses)

## Requirements

- Python `>= 3.10`

## Installation

Clone the repository and install into a dedicated virtual environment:

```bash
git clone https://github.com/carroxaitech/gpt-image-mcp.git
cd gpt-image-mcp
python -m venv .venv
```

**Linux / macOS:**

```bash
.venv/bin/python -m pip install -e .
```

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

## Configuration

`gpt-image-mcp` reads its configuration from a user-level `config.json` file:

- **Linux / macOS**: `~/.gpt_image_mcp/config.json`
- **Windows**: `C:\Users\<User>\.gpt_image_mcp\config.json`
- **Custom path**: set `GPT_IMAGE_MCP_CONFIG=/path/to/config.json`

Copy [`config.example.json`](./config.example.json) to the path above and fill in your API base URL and key:

```json
{
  "url": "https://api.openai.com/v1",
  "key": "sk-your-key-here",
  "models": {
    "fast": "gpt-image-2.6-flare",
    "quality": "gpt-image-2.6-sunburst"
  },
  "default_tier": "fast",
  "output_dir": "~/gpt_image_output",
  "timeout_seconds": 300
}
```

| Field | Required | Description |
| --- | --- | --- |
| `url` | Yes | Base URL of the OpenAI-compatible Images API (e.g. `https://api.openai.com/v1`) |
| `key` | Yes | Bearer API key |
| `models` | No | Named model tiers (`fast` and `quality` by default) |
| `default_tier` | No | Default tier when neither `tier` nor `model` is passed (default: `fast`) |
| `output_dir` | No | Base directory used when `output_path` is a relative path (default: `~/gpt_image_output`) |
| `timeout_seconds` | No | HTTP request timeout in seconds (default: `300`) |

> Keep `config.json` outside your git repository and never commit real API keys.

## MCP Client Setup

All MCP clients launch the server over **stdio** via the virtual environment Python executable (no port needed).

### JSON-based clients (Claude Code, Cursor, Antigravity CLI, etc.)

```json
{
  "mcpServers": {
    "gpt-image": {
      "command": "/path/to/gpt-image-mcp/.venv/bin/python",
      "args": ["-m", "gpt_image_mcp"]
    }
  }
}
```

On Windows, replace `command` with `"C:/path/to/gpt-image-mcp/.venv/Scripts/python.exe"` (or escaped backslashes).

### TOML-based clients (Codex, Grok CLI)

```toml
[mcp_servers.gpt-image]
command = "/path/to/gpt-image-mcp/.venv/bin/python"
args = ["-m", "gpt_image_mcp"]
```

You can verify registration in any client by calling `list_models` (local check, does not contact the upstream API).

## MCP Tools

| Tool | Upstream Endpoint | Description |
| --- | --- | --- |
| `list_models` | — | Return configured model tiers, default tier, config path, and `output_dir` |
| `generate_image` | `POST /images/generations` | Text-to-image generation supporting PNG/WebP/JPEG/GIF/SVG, custom sizes, streaming partials |
| `edit_image` | `POST /images/edits` | Edit/compose with 1–16 local reference images plus optional `mask` or `markup` |
| `create_variation` | `POST /images/edits` | Create image variations via `edits` + prompt (since `/images/variations` is retired) |

### Output Path Rules

- `output_path` is **required** for `generate_image`, `edit_image`, and `create_variation`.
- Pass an **absolute file path** (e.g. `/tmp/cat.png`), a **path relative to `output_dir`** (e.g. `posters/hero.png`), or a **directory path** (automatically generates `gpt_image_YYYYMMDD_HHMMSS.<ext>`).
- When `n > 1`, files are automatically suffixed with `_1`, `_2`, etc.
- Tool responses return JSON:

```json
{
  "ok": true,
  "model": "gpt-image-2.6-flare",
  "files": ["/path/to/cat.png"],
  "count": 1,
  "meta": {
    "created": 1730000000,
    "output_format": "png"
  }
}
```

## Development

Install development dependencies and run tests & linter:

```bash
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/ruff check .
```

All unit tests use `httpx.MockTransport` and do not make live network requests.

## License

[MIT](./LICENSE) © 2026 Carrox (`carroxaitech`)
