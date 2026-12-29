import io
from typing import Annotated

import trafilatura
from cachetools.func import ttl_cache
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from selectolax.lexbor import LexborHTMLParser

from tools import _web
from tools.base import WEB, tool

HTML_TYPES = {"text/html", "application/xhtml+xml"}
TEXT_TYPES = {"application/json", "application/xml", "application/rss+xml", "application/atom+xml"}
RENDER_TIMEOUT_MS = 30_000
# Pages with analytics or ads never go network-idle, so idle is awaited only briefly after load.
SETTLE_TIMEOUT_MS = 3_000
# Below this much extracted text an HTML page is probably rendered client-side.
MIN_TEXT_CHARS = 200


def _html_to_markdown(html: str | bytes, url: str) -> str:
    text = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_links=True,
        include_tables=True,
        favor_recall=True,
    )
    if text:
        meta = trafilatura.extract_metadata(html, default_url=url)
        fields = (("Title", meta.title), ("Author", meta.author), ("Date", meta.date)) if meta else ()
        header = [f"{label}: {value}" for label, value in fields if value]
        return "\n".join(header + ["", text]) if header else text
    tree = LexborHTMLParser(html)
    for node in tree.css("script, style, noscript, svg, nav, footer, header"):
        node.decompose()
    root = tree.body or tree.root
    raw = root.text() if root else ""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def _pdf_to_text(body: bytes, url: str) -> str:
    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted:
            raise ToolError(f"PDF at {url} is encrypted")
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as e:
        raise ToolError(f"Cannot read PDF at {url}: {e}") from e
    return "\n\n".join(f"<!-- page {i} -->\n{text.strip()}" for i, text in enumerate(pages, 1))


def _render(url: str) -> tuple[str, str]:
    """Load `url` in headless Chromium and return the final URL and rendered HTML."""
    _web.check_url(url)
    # Playwright is optional (heavy on some platforms), so it is imported only when needed.
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise ToolError("render_js is unavailable: the playwright package is not installed") from e

    def guard(route):
        request_url = route.request.url
        if request_url.startswith(("data:", "blob:")):
            route.continue_()
            return
        try:
            _web.check_url(request_url)
        except ToolError:
            route.abort("blockedbyclient")
            return
        route.continue_()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                # Bot protection challenges the default "HeadlessChrome" User-Agent.
                probe = browser.new_page()
                user_agent = probe.evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
                probe.close()

                page = browser.new_page(user_agent=user_agent)
                page.route("**/*", guard)
                response = page.goto(url, wait_until="load", timeout=RENDER_TIMEOUT_MS)
                if response and response.status >= 400:
                    raise ToolError(f"HTTP {response.status} rendering {url}")
                try:
                    page.wait_for_load_state("networkidle", timeout=SETTLE_TIMEOUT_MS)
                except PlaywrightTimeout:
                    pass
                return page.url, page.content()
            finally:
                browser.close()
    except PlaywrightError as e:
        raise ToolError(f"Browser rendering of {url} failed: {e.message}") from e


@ttl_cache(maxsize=64, ttl=600)
def _load(url: str, render_js: bool) -> tuple[str, str]:
    """Return (final URL, readable text) for `url`; cached so paging does not refetch."""
    if render_js:
        final_url, html = _render(url)
        return final_url, _html_to_markdown(html, final_url)

    response = _web.fetch(url)
    if response.content_type == "application/pdf" or response.body.startswith(b"%PDF-"):
        return response.url, _pdf_to_text(response.body, response.url)
    if response.content_type in HTML_TYPES or not response.content_type:
        text = _html_to_markdown(response.body, response.url)
        if len(text) < MIN_TEXT_CHARS:
            text += "\n\n[Little text found; the page may need JavaScript. Retry with render_js=true.]"
        return response.url, text
    if response.content_type.startswith("text/") or response.content_type in TEXT_TYPES:
        return response.url, response.text()
    raise ToolError(f"Unsupported content type '{response.content_type}' at {response.url}")


@tool(
    name="fetch_url",
    description=(
        "Read a web page or PDF and return its main content as markdown. Long documents are "
        "returned in chunks: call again with the suggested start_index to continue."
    ),
    annotations=WEB,
)
def fetch_url(
    url: Annotated[str, Field(description="http(s) URL to read")],
    max_length: Annotated[int, Field(description="Maximum characters to return", ge=1, le=100_000)] = 20_000,
    start_index: Annotated[int, Field(description="Character offset to start from, for paging", ge=0)] = 0,
    render_js: Annotated[
        bool, Field(description="Render the page in a headless browser first (slower; for JavaScript-heavy sites)")
    ] = False,
) -> str:
    final_url, text = _load(url, render_js)
    total = len(text)
    if start_index >= total and total:
        raise ToolError(f"start_index {start_index} is past the end of the content ({total} chars)")

    chunk = text[start_index : start_index + max_length]
    header = f"URL: {final_url}\n\n"
    end = start_index + len(chunk)
    if end < total:
        chunk += f"\n\n[Showing characters {start_index}-{end} of {total}. Call again with start_index={end} to continue.]"
    return header + chunk
