# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- `curl_cffi` is a direct dependency (it was already installed through yfinance); the Brave API
  client identifies itself as `diaMCP/2.0` instead of a browser
- Playwright is imported only when `fetch_url(render_js=true)` is used, so it is an optional
  dependency (the FreeBSD port makes it the `RENDERJS` option)
- Dependency floors lowered to versions available in FreeBSD ports (mcp 2.3.0, pypdf 6.21.4,
  selectolax 0.4.8, playwright 1.58.0); the test suite passes on them with Python 3.15

### Fixed
- `.env.example` set an empty `DDGS_PROXY`, which made every DuckDuckGo search fail
- `fetch_url` was blocked by Cloudflare bot challenges (HTTP 403, e.g. Phoronix): pages are now
  fetched with `curl_cffi` impersonating Chrome, keeping IP pinning, redirect checks and size limits
- `fetch_url(render_js=true)` timed out on pages that never go network-idle and announced itself
  as `HeadlessChrome`; it now waits for `load` plus at most 3 s of idle, uses Chromium's own
  User-Agent without "Headless", and reports HTTP error statuses instead of returning challenge pages

## [2.0.0] - 2026-12-28

Focused on local web search and reading. Local file, shell, git and tool-creation tools were removed
earlier (commit c2f2ba9), along with Docker packaging.

### Added
- `fetch_url`: main-content extraction to markdown (trafilatura), PDF text (pypdf), text/JSON/XML,
  `start_index` paging with a 20 000-character default, and opt-in `render_js` via headless Chromium
- `stock_quote`: Yahoo Finance quote and price history (yfinance)
- Structured results (`SearchResults`, `ImageResults`, `VideoResults`) for all search tools
- `search_text` retries DDGS once and falls back to Brave when `BRAVE_API_KEY` is set
- Brave rate limiting (HTTP 429) is retried using `Retry-After` / `X-RateLimit-Reset`
- 10-minute in-memory cache for searches and fetched pages
- Optional bearer token (`MCP_AUTH_TOKEN`), `GET /health`, per-call logging of tool outcome and duration
- `readOnlyHint` / `openWorldHint` tool annotations
- Offline test suite (pytest + respx) and GitHub Actions workflow

### Changed
- MCP Python SDK v2; dependencies managed with `pyproject.toml` + `uv.lock` (replaces `requirements.txt`)
- Binds to `127.0.0.1` by default (SDK DNS-rebinding protection); other addresses require `MCP_AUTH_TOKEN`
- Tool modules load as the `tools.<name>` package, so they cannot shadow third-party packages
- `@tool` takes `name`, `description` and `annotations`; schemas come from `Annotated` signatures
- Expected failures raise `ToolError`, returning readable `isError` results
- Brave search uses the shared httpx client (drops `requests`), returns web results by default,
  unescapes HTML entities and honours `count` across categories
- DDGS module renamed from `dux.py` to `duckduckgo.py`

### Removed
- `simple_search` (duplicate of `search_text`), `simple_fetch` and `extract_content` (replaced by `fetch_url`)
- `search_books` (its only DDGS backend, Anna's Archive, is unreachable)

### Fixed
- Outbound fetches could reach loopback, LAN and cloud-metadata addresses (SSRF), including via
  redirects and DNS rebinding; responses were read without a size limit
- `calculate` used `eval` and could escape its sandbox; it now evaluates a whitelisted AST
- `simple_fetch` failed on every request because HTTP/2 support was not installed
- Parameter schemas were ignored by SDK v2, so clients saw no descriptions, enums or bounds
- `get_time` returned a naive UTC timestamp
- Built-in tools were registered twice; prompts referenced non-existent tools

## [1.0.0] - 2024-03-19

### Added
- Initial release
- 14 built-in tools:
  - File operations: `read_file`, `write_file`, `list_directory`, `search_files`, `grep`
  - Web tools: `web_search`, `web_fetch`
  - Git tools: `git_clone`, `git_pull`
  - System tools: `run_command`, `python_eval`, `get_system_info`, `get_time`, `calculate`
- Dynamic tool discovery from `./workspace/tools/`
- HTTP transport with streamable-http
- JSON response mode for broad compatibility
- Persistent workspace volume
- Docker and Docker Compose setup

### Custom Tools Included
- `greeting` - Generate personalized greetings (formal, casual, funny)
- `add_numbers` - Add two numbers
- `word_reverser` - Reverse words in a sentence
