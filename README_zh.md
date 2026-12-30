# gpt-image-mcp

[English](./README.md) | 简体中文

轻量级本地 **stdio** [MCP (Model Context Protocol)](https://modelcontextprotocol.io/) 图像服务，封装 OpenAI 兼容的 **GPT Image** 生图、编辑与变体能力，供 Claude Code、Codex、Cursor、Antigravity CLI、Grok CLI 等各类 Agent 客户端直接调用。

## 核心特性

- **4 个精简 MCP 工具**：`list_models`、`generate_image`、`edit_image`、`create_variation`
- **模型档位管理**：通过 `config.json` 配置 `fast`（速度档）与 `quality`（质量档），也支持单次调用通过 `model` 参数覆盖
- **完整支持 GPT Image 参数**：
  - 自定义尺寸（`WxH`，边长 16 的倍数、最大 3840、宽高比 1:3–3:1）、`quality`（`auto/low/medium/high/xhigh/max`）、`background`（`auto/transparent/opaque`）、`moderation`、`complexity`
  - 多格式输出：`png`、`webp`、`jpeg`、`gif`（`frame_count`、`frame_duration_ms`）、`svg`（`svg_model`、`svg_reasoning_effort`）
  - 图像编辑支持 1–16 张本地参考图，以及可选 `mask` / `markup` 与 `input_fidelity`
  - SSE 流式生成，支持将 `partial_images` 中间图保存为 `*.partialN.<ext>`
- **显式输出路径**：`output_path` 强制必填，避免图片静默堆积在默认目录
- **兼容官方与中转网关**：同时兼容 `b64_json` 与 `url` 两种响应格式（下载临时 URL 时自动剥离 API `Authorization` 请求头）

## 环境要求

- Python `>= 3.10`

## 安装

克隆仓库并在独立虚拟环境中安装：

```bash
git clone https://github.com/carroxaitech/gpt-image-mcp.git
cd gpt-image-mcp
python -m venv .venv
```

**Windows (PowerShell)：**

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

**Linux / macOS：**

```bash
.venv/bin/python -m pip install -e .
```

## 配置

服务统一从用户级 `config.json` 读取配置：

- **Windows**：`C:\Users\<用户>\.gpt_image_mcp\config.json`
- **Linux / macOS**：`~/.gpt_image_mcp/config.json`
- **自定义路径**：通过环境变量 `GPT_IMAGE_MCP_CONFIG` 指定其他 JSON 文件路径

将仓库根目录的 [`config.example.json`](./config.example.json) 复制到上述位置并填入 `url` 与 `key`：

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

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `url` | 是 | OpenAI 兼容图像接口 Base URL（如 `https://api.openai.com/v1`） |
| `key` | 是 | Bearer API 密钥 |
| `models` | 否 | 档位与模型名映射（默认包含 `fast`、`quality`） |
| `default_tier` | 否 | 未显式传 `tier`/`model` 时的默认档位（默认 `fast`） |
| `output_dir` | 否 | `output_path` 为相对路径时的基准目录（默认 `~/gpt_image_output`） |
| `timeout_seconds` | 否 | HTTP 请求超时秒数（默认 `300`） |

> 请勿将含真实密钥的 `config.json` 提交到代码仓库。

## MCP 客户端接入

所有客户端均通过 **stdio** 启动，无需监听端口。

### JSON 配置格式（Claude Code / Cursor / Antigravity CLI 等）

```json
{
  "mcpServers": {
    "gpt-image": {
      "command": "D:/Apps/gpt-image-mcp/.venv/Scripts/python.exe",
      "args": ["-m", "gpt_image_mcp"]
    }
  }
}
```

Linux / macOS 请将 `command` 替换为 `/path/to/gpt-image-mcp/.venv/bin/python`。

### TOML 配置格式（Codex / Grok CLI）

```toml
[mcp_servers.gpt-image]
command = "D:/Apps/gpt-image-mcp/.venv/Scripts/python.exe"
args = ["-m", "gpt_image_mcp"]
```

配置完成后可在会话中调用 `list_models` 验证（仅读取本地配置，不请求上游 API）。

## 工具一览

| 工具 | 对应接口 | 说明 |
| --- | --- | --- |
| `list_models` | — | 查看已配置档位、默认值、配置文件路径与输出目录 |
| `generate_image` | `POST /images/generations` | 文生图，支持多格式、自定义尺寸与 SSE 流式中间图 |
| `edit_image` | `POST /images/edits` | 基于 1–16 张本地参考图编辑/合成，支持 `mask` / `markup` |
| `create_variation` | `POST /images/edits` | 图片变体（官方 `/images/variations` 已退役，内部以 `edits + prompt` 实现） |

### 输出路径规则

- `generate_image`、`edit_image`、`create_variation` 均要求必填 `output_path`。
- 支持传入**绝对文件路径**、**相对 `output_dir` 的路径**或**目录路径**（目录会自动命名为 `gpt_image_YYYYMMDD_HHMMSS.<ext>`）。
- 当 `n > 1` 时，自动在文件名后追加 `_1`、`_2` 等序号。

## 开发与测试

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check .
```

所有单元测试基于 `httpx.MockTransport` 运行，不访问真实上游 API。

## 开源协议

[MIT](./LICENSE) © 2026 Carrox (`carroxaitech`)
