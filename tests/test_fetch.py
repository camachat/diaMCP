import sys

import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from tests.conftest import PUBLIC_IP
from tools.fetch import fetch_url

ARTICLE = """<html><head><title>Test Article</title></head><body>
<nav>Home | About | Login</nav>
<article><h1>Test Article</h1>
<p>{para}</p><p>{para}</p><p>{para}</p>
</article>
<footer>Copyright footer text</footer>
</body></html>""".format(para="The quick brown fox jumps over the lazy dog near the riverbank every morning. " * 5)


def make_pdf(text: str) -> bytes:
    """Build a minimal one-page PDF containing `text`."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


@respx.mock
def test_html_extracts_main_content(dns):
    respx.get(f"https://{PUBLIC_IP}/article").respond(200, html=ARTICLE)
    out = fetch_url("https://example.com/article")
    assert "Title: Test Article" in out
    assert "quick brown fox" in out
    assert "Login" not in out
    assert "Copyright footer" not in out


@respx.mock
def test_paging_with_start_index(dns):
    respx.get(f"https://{PUBLIC_IP}/article").respond(200, html=ARTICLE)
    first = fetch_url("https://example.com/article", max_length=100)
    assert "Call again with start_index=100" in first
    second = fetch_url("https://example.com/article", max_length=100, start_index=100)
    assert "[Showing characters 100-200" in second
    assert respx.calls.call_count == 1  # second page served from cache

    with pytest.raises(ToolError, match="past the end"):
        fetch_url("https://example.com/article", start_index=10**6)


@respx.mock
def test_pdf_text_is_extracted(dns):
    respx.get(f"https://{PUBLIC_IP}/doc.pdf").respond(
        200, content=make_pdf("Hello PDF world"), headers={"content-type": "application/pdf"}
    )
    out = fetch_url("https://example.com/doc.pdf")
    assert "<!-- page 1 -->" in out
    assert "Hello PDF world" in out


@respx.mock
def test_json_is_returned_as_text(dns):
    respx.get(f"https://{PUBLIC_IP}/data").respond(200, json={"answer": 42})
    assert '"answer"' in fetch_url("https://example.com/data")


@respx.mock
def test_unsupported_content_type(dns):
    respx.get(f"https://{PUBLIC_IP}/bin").respond(
        200, content=b"\x00\x01", headers={"content-type": "application/octet-stream"}
    )
    with pytest.raises(ToolError, match="Unsupported content type"):
        fetch_url("https://example.com/bin")


@respx.mock
def test_script_only_page_suggests_render_js(dns):
    respx.get(f"https://{PUBLIC_IP}/spa").respond(200, html="<html><body><div id=root></div><script>x()</script></body></html>")
    assert "render_js=true" in fetch_url("https://example.com/spa")


def test_render_js_refuses_private_target(dns):
    dns["intranet.example"] = "10.1.2.3"
    with pytest.raises(ToolError, match="non-public"):
        fetch_url("http://intranet.example/", render_js=True)


def test_render_js_without_playwright(dns, monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(ToolError, match="playwright package is not installed"):
        fetch_url("https://example.com/", render_js=True)
