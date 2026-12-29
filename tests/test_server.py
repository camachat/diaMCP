import sys

import pytest
from starlette.testclient import TestClient

import server

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
}
HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def test_tools_load_as_package_modules():
    server.load_tools()
    names = set(server.ToolRegistry.get_all())
    assert {"fetch_url", "web_search_brave", "search_text", "stock_quote", "calculate"} <= names
    assert "tools.duckduckgo" in sys.modules
    assert "duckduckgo" not in sys.modules and "finance" not in sys.modules


def test_non_loopback_bind_requires_token():
    with pytest.raises(SystemExit, match="MCP_AUTH_TOKEN"):
        server.create_app("0.0.0.0", None)


def test_bearer_token_is_enforced():
    with TestClient(server.create_app("127.0.0.1", "s3cret"), base_url="http://127.0.0.1:8000") as client:
        assert client.get("/health").status_code == 200
        assert client.post("/mcp", json=INIT, headers=HEADERS).status_code == 401
        wrong = {**HEADERS, "authorization": "Bearer nope"}
        assert client.post("/mcp", json=INIT, headers=wrong).status_code == 401
        ok = {**HEADERS, "authorization": "Bearer s3cret"}
        assert client.post("/mcp", json=INIT, headers=ok).status_code == 200


def test_loopback_rejects_foreign_host_and_origin():
    with TestClient(server.create_app("127.0.0.1", None), base_url="http://127.0.0.1:8000") as client:
        assert client.post("/mcp", json=INIT, headers=HEADERS).status_code == 200
        evil_origin = {**HEADERS, "origin": "http://evil.example"}
        assert client.post("/mcp", json=INIT, headers=evil_origin).status_code == 403
        rebound = {**HEADERS, "host": "evil.example"}
        assert client.post("/mcp", json=INIT, headers=rebound).status_code == 421
