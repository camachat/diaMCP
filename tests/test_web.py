import pytest
from mcp.server.mcpserver.exceptions import ToolError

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


def test_connection_is_pinned_to_checked_ip(site):
    # example.com only resolves to the local server through the checked address; curl's own
    # DNS lookup would reach the real host instead.
    site.routes["/page"] = (200, {"content-type": "text/plain; charset=utf-8"}, b"hi")
    response = _web.fetch(site.url("/page"))
    assert site.requests[-1]["host"] == f"example.com:{site.port}"
    assert response.url == site.url("/page")
    assert response.content_type == "text/plain"
    assert response.text() == "hi"


def test_redirects_are_followed_and_rechecked(site, dns):
    dns["router.local"] = "192.168.0.1"
    site.routes["/hop"] = (302, {"location": "/page"}, b"")
    site.routes["/page"] = (200, {"content-type": "text/plain"}, b"done")
    assert _web.fetch(site.url("/hop")).text() == "done"

    site.routes["/evil"] = (302, {"location": "http://router.local/admin"}, b"")
    with pytest.raises(ToolError, match="non-public address 192.168.0.1"):
        _web.fetch(site.url("/evil"))


def test_redirect_loop_is_bounded(site):
    site.routes["/loop"] = (302, {"location": "/loop"}, b"")
    with pytest.raises(ToolError, match="Too many redirects"):
        _web.fetch(site.url("/loop"))


def test_cookies_are_not_stored(site):
    site.routes["/set"] = (302, {"location": "/next", "set-cookie": "session=secret; Path=/"}, b"")
    site.routes["/next"] = (200, {"content-type": "text/plain"}, b"ok")
    _web.fetch(site.url("/set"))
    assert "cookie" not in site.requests[-1]


def test_oversize_body_is_rejected(site, monkeypatch):
    monkeypatch.setattr(_web, "MAX_BYTES", 1000)
    site.routes["/big"] = (200, {"content-type": "text/plain"}, b"x" * 5000)
    with pytest.raises(ToolError, match="exceeds 1000 bytes"):
        _web.fetch(site.url("/big"))


def test_http_error_status(site):
    with pytest.raises(ToolError, match="HTTP 404"):
        _web.fetch(site.url("/missing"))
