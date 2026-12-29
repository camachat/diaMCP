import socket

import pytest

from tools import brave, duckduckgo, fetch

PUBLIC_IP = "93.184.215.14"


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
