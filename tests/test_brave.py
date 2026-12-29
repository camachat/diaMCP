import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from tools import brave

BRAVE_RESPONSE = {
    "web": {
        "results": [
            {
                "title": "Python &amp; asyncio",
                "url": "https://docs.python.org/3/library/asyncio.html",
                "description": "Write concurrent code with async/await &#x27;today&#x27;.",
                "meta_url": {"hostname": "docs.python.org"},
                "age": "2 days ago",
                "extra_snippets": ["More &lt;text&gt;"],
            },
            {"title": "No URL entry"},
        ]
    },
    "news": {"results": [{"title": "News", "url": "https://news.example/a", "description": "n"}]},
}


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)


@respx.mock
def test_results_are_structured_and_unescaped(api_key):
    route = respx.get(brave.BRAVE_URL).respond(200, json=BRAVE_RESPONSE)
    out = brave.web_search_brave("asyncio", count=5, extra_snippets=True)

    assert out.engine == "brave"
    first = out.results[0]
    assert first.title == "Python & asyncio"
    assert first.snippet == "Write concurrent code with async/await 'today'."
    assert first.source == "docs.python.org"
    assert first.date == "2 days ago"
    assert first.extra_snippets == ["More <text>"]
    assert [r.url for r in out.results] == ["https://docs.python.org/3/library/asyncio.html", "https://news.example/a"]

    request = route.calls.last.request
    assert request.headers["x-subscription-token"] == "test-key"
    assert request.url.params["result_filter"] == "web"
    assert request.url.params["text_decorations"] == "false"


@respx.mock
def test_results_are_capped_at_count(api_key):
    respx.get(brave.BRAVE_URL).respond(200, json=BRAVE_RESPONSE)
    assert len(brave.web_search_brave("asyncio", count=1).results) == 1


@respx.mock
def test_rate_limit_is_retried(api_key, monkeypatch):
    sleeps = []
    monkeypatch.setattr(brave.time, "sleep", sleeps.append)
    respx.get(brave.BRAVE_URL).side_effect = [
        respx.MockResponse(429, headers={"x-ratelimit-reset": "1, 86400"}),
        respx.MockResponse(200, json=BRAVE_RESPONSE),
    ]
    assert brave.web_search_brave("asyncio").results
    assert sleeps == [1.0]


@respx.mock
def test_rate_limit_gives_up(api_key, monkeypatch):
    monkeypatch.setattr(brave.time, "sleep", lambda s: None)
    respx.get(brave.BRAVE_URL).respond(429, headers={"retry-after": "60"})
    with pytest.raises(ToolError, match="rate limit"):
        brave.web_search_brave("asyncio")


@respx.mock
def test_invalid_key(api_key):
    respx.get(brave.BRAVE_URL).respond(401)
    with pytest.raises(ToolError, match="Invalid Brave API key"):
        brave.web_search_brave("asyncio")


def test_missing_key(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with pytest.raises(ToolError, match="not set"):
        brave.web_search_brave("asyncio")
