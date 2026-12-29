import httpx
import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from tests.conftest import PUBLIC_IP
from tools import _web


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
     "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "224.0.0.1"],
)
def test_blocks_non_public_addresses(dns, ip):
    dns["internal.example"] = ip
    with pytest.raises(ToolError, match="non-public"):
        _web.fetch("http://internal.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/", "gopher://example.com/"])
def test_blocks_non_http_schemes(url):
    with pytest.raises(ToolError, match="Only http"):
        _web.fetch(url)


@respx.mock
def test_request_is_pinned_to_checked_ip(dns):
    route = respx.get(f"https://{PUBLIC_IP}/page").respond(200, text="hi", headers={"content-type": "text/plain"})
    response = _web.fetch("https://example.com/page")
    sent = route.calls.last.request
    assert sent.headers["host"] == "example.com"
    assert sent.extensions["sni_hostname"] == "example.com"
    assert response.url == "https://example.com/page"
    assert response.text() == "hi"


@respx.mock
def test_redirect_to_private_address_is_blocked(dns):
    dns["evil.example"] = PUBLIC_IP
    dns["router.local"] = "192.168.0.1"
    respx.get(f"http://{PUBLIC_IP}/").respond(302, headers={"location": "http://router.local/admin"})
    with pytest.raises(ToolError, match="non-public address 192.168.0.1"):
        _web.fetch("http://evil.example/")


@respx.mock
def test_redirect_loop_is_bounded(dns):
    respx.get(f"http://{PUBLIC_IP}/loop").respond(302, headers={"location": "/loop"})
    with pytest.raises(ToolError, match="Too many redirects"):
        _web.fetch("http://example.com/loop")


@respx.mock
def test_declared_oversize_body_is_rejected(dns):
    respx.get(f"http://{PUBLIC_IP}/big").respond(200, headers={"content-length": str(_web.MAX_BYTES + 1)}, content=b"")
    with pytest.raises(ToolError, match="exceeds"):
        _web.fetch("http://example.com/big")


@respx.mock
def test_streamed_oversize_body_is_rejected(dns, monkeypatch):
    monkeypatch.setattr(_web, "MAX_BYTES", 1000)
    stream = httpx.ByteStream(b"x" * 5000)
    respx.get(f"http://{PUBLIC_IP}/big").respond(200, stream=stream)
    with pytest.raises(ToolError, match="exceeds"):
        _web.fetch("http://example.com/big")


@respx.mock
def test_http_error_status(dns):
    respx.get(f"http://{PUBLIC_IP}/missing").respond(404)
    with pytest.raises(ToolError, match="HTTP 404"):
        _web.fetch("http://example.com/missing")
