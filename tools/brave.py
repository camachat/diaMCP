import html
import os
import time
from typing import Annotated, Literal

import httpx
from cachetools.func import ttl_cache
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tools import _web
from tools._models import SearchResult, SearchResults
from tools.base import WEB, tool

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
CATEGORIES = ("web", "news", "videos", "discussions")
MAX_RETRIES = 2
MAX_RETRY_WAIT = 5.0


def api_key() -> str | None:
    return os.getenv("BRAVE_API_KEY") or os.getenv("BRAVE_SEARCH_API_KEY")


def _retry_wait(response: httpx.Response) -> float:
    # Brave sends "X-RateLimit-Reset: <per-second window>, <per-month window>".
    value = response.headers.get("retry-after") or response.headers.get("x-ratelimit-reset", "1")
    try:
        return min(float(value.split(",")[0]), MAX_RETRY_WAIT)
    except ValueError:
        return 1.0


@ttl_cache(maxsize=256, ttl=600)
def _request(params: tuple[tuple[str, str], ...]) -> dict:
    key = api_key()
    if not key:
        raise ToolError("BRAVE_API_KEY or BRAVE_SEARCH_API_KEY environment variable is not set.")
    headers = {"X-Subscription-Token": key, "Accept": "application/json"}

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = _web.client.get(BRAVE_URL, headers=headers, params=dict(params))
        except httpx.HTTPError as e:
            raise ToolError(f"Brave API request failed: {e}") from e
        if response.status_code == 429:
            if attempt < MAX_RETRIES:
                time.sleep(_retry_wait(response))
                continue
            raise ToolError("Brave API rate limit exceeded; try again shortly.")
        if response.status_code in (401, 403):
            raise ToolError("Invalid Brave API key.")
        if response.is_error:
            raise ToolError(f"Brave API error {response.status_code}: {response.text}")
        return response.json()


def search(
    query: str,
    count: int = 10,
    offset: int = 0,
    country: str = "US",
    search_lang: str = "en",
    ui_lang: str = "en-US",
    safesearch: str = "off",
    freshness: str | None = None,
    result_filter: str = "web",
    goggles_id: str | None = None,
    units: str | None = None,
    extra_snippets: bool = False,
) -> SearchResults:
    params = {
        "q": query,
        "count": str(count),
        "offset": str(offset),
        "country": country,
        "search_lang": search_lang,
        "ui_lang": ui_lang,
        "safesearch": safesearch,
        "result_filter": result_filter,
        "text_decorations": "false",
        "extra_snippets": str(extra_snippets).lower(),
    }
    optional = {"freshness": freshness, "goggles_id": goggles_id, "units": units}
    params |= {k: v for k, v in optional.items() if v}
    data = _request(tuple(sorted(params.items())))

    results = [
        SearchResult(
            title=html.unescape(r.get("title", "Untitled")),
            url=r["url"],
            snippet=html.unescape(r.get("description", "")),
            source=(r.get("meta_url") or {}).get("hostname") or (r.get("profile") or {}).get("name"),
            date=r.get("age") or r.get("page_age"),
            extra_snippets=[html.unescape(x) for x in r.get("extra_snippets", [])],
        )
        for category in CATEGORIES
        for r in data.get(category, {}).get("results", [])
        if r.get("url")
    ]
    # Brave applies `count` to web results only; other categories come back in their own sizes.
    return SearchResults(engine="brave", results=results[:count])


@tool(
    name="web_search_brave",
    description="Search the web with the Brave Search API. Returns titles, URLs and snippets.",
    annotations=WEB,
)
def web_search_brave(
    query: Annotated[str, Field(description="The search query")],
    count: Annotated[int, Field(description="Number of results to return", ge=1, le=20)] = 10,
    offset: Annotated[int, Field(description="Zero-based page offset", ge=0, le=9)] = 0,
    country: Annotated[str, Field(description="Country code (ISO 3166-1 alpha-2)")] = "US",
    search_lang: Annotated[str, Field(description="Language for search results (ISO 639-1)")] = "en",
    ui_lang: Annotated[str, Field(description="UI locale, e.g. en-US, en-GB, fr-FR, de-DE")] = "en-US",
    safesearch: Annotated[Literal["off", "moderate", "strict"], Field(description="Safe search level")] = "off",
    freshness: Annotated[
        str | None, Field(description="pd, pw, pm, py, or YYYY-MM-DDtoYYYY-MM-DD")
    ] = None,
    result_filter: Annotated[
        str, Field(description="Comma-separated result types: web, news, videos, discussions")
    ] = "web",
    goggles_id: Annotated[str | None, Field(description="Custom Brave Goggles ID")] = None,
    units: Annotated[Literal["metric", "imperial"] | None, Field(description="Measurement units")] = None,
    extra_snippets: Annotated[bool, Field(description="Return up to 5 extra snippets per result")] = False,
) -> SearchResults:
    return search(
        query,
        count=count,
        offset=offset,
        country=country,
        search_lang=search_lang,
        ui_lang=ui_lang,
        safesearch=safesearch,
        freshness=freshness,
        result_filter=result_filter,
        goggles_id=goggles_id,
        units=units,
        extra_snippets=extra_snippets,
    )
