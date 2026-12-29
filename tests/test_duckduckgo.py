import pytest
from ddgs.exceptions import DDGSException
from mcp.server.mcpserver.exceptions import ToolError

from tools import duckduckgo
from tools._models import SearchResult, SearchResults


class FlakyDDGS:
    calls = 0

    def __init__(self, proxy=None):
        pass

    def text(self, **kwargs):
        FlakyDDGS.calls += 1
        if FlakyDDGS.calls == 1:
            raise DDGSException("No results found.")
        return [{"title": "T", "href": "https://t.example", "body": "B"}]


class BrokenDDGS:
    def __init__(self, proxy=None):
        pass

    def text(self, **kwargs):
        raise DDGSException("No results found.")


def test_transient_failure_is_retried(monkeypatch):
    FlakyDDGS.calls = 0
    monkeypatch.setattr(duckduckgo, "DDGS", FlakyDDGS)
    out = duckduckgo.search_text("q")
    assert out == SearchResults(engine="ddgs", results=[SearchResult(title="T", url="https://t.example", snippet="B")])


def test_falls_back_to_brave(monkeypatch):
    monkeypatch.setattr(duckduckgo, "DDGS", BrokenDDGS)
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    calls = []

    def fake_brave(query, count, offset):
        calls.append((query, count, offset))
        return SearchResults(engine="brave", results=[])

    monkeypatch.setattr(duckduckgo.brave, "search", fake_brave)
    assert duckduckgo.search_text("q", max_results=30, page=2).engine == "brave"
    assert calls == [("q", 20, 1)]


def test_error_without_brave_key(monkeypatch):
    monkeypatch.setattr(duckduckgo, "DDGS", BrokenDDGS)
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with pytest.raises(ToolError, match="DuckDuckGo text search failed"):
        duckduckgo.search_text("q")


def test_duckduckgo_redirect_links_are_unwrapped(monkeypatch):
    class RedirectDDGS(BrokenDDGS):
        def text(self, **kwargs):
            href = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2F&rut=abc"
            return [{"title": "T", "href": href, "body": "B"}]

    monkeypatch.setattr(duckduckgo, "DDGS", RedirectDDGS)
    assert duckduckgo.search_text("q").results[0].url == "https://docs.python.org/3/"
