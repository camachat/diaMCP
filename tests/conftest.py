import ipaddress
import socket
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tools import _web, brave, duckduckgo, fetch

PUBLIC_IP = "93.184.215.14"
LOOPBACK = ipaddress.ip_address("127.0.0.1")


@pytest.fixture(autouse=True)
def clear_caches():
    yield
    for cached in (fetch._load, brave._request, duckduckgo._search):
        cached.cache_clear()


@pytest.fixture
def dns(monkeypatch):
    """Resolve hostnames from a dict instead of real DNS; unknown names resolve to PUBLIC_IP."""
    table: dict[str, str] = {}

    def fake_getaddrinfo(host, *args, **kwargs):
        ip = table.get(host, host if host[0].isdigit() or ":" in host else PUBLIC_IP)
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (ip, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    return table


@dataclass
class Site:
    """A local HTTP server standing in for public hosts: map paths to (status, headers, body)."""

    port: int
    routes: dict[str, tuple[int, dict[str, str], bytes]] = field(default_factory=dict)
    requests: list[dict[str, str]] = field(default_factory=list)

    def url(self, path: str, host: str = "example.com") -> str:
        return f"http://{host}:{self.port}{path}"


@pytest.fixture
def site(dns, monkeypatch):
    """Serve `Site.routes` on 127.0.0.1, with example.com resolving there and loopback allowed."""
    routes: dict = {}
    seen: list = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append({"path": self.path, **{k.lower(): v for k, v in self.headers.items()}})
            status, headers, body = routes.get(self.path, (404, {}, b"not found"))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            if "content-length" not in {k.lower() for k in headers}:
                self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    dns["example.com"] = "127.0.0.1"
    monkeypatch.setattr(_web, "is_public", lambda ip: ip == LOOPBACK or (ip.is_global and not ip.is_multicast))
    yield Site(port=server.server_address[1], routes=routes, requests=seen)
    server.shutdown()
    server.server_close()
