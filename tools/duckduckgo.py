import logging
import os
from urllib.parse import parse_qs, urlsplit
from typing import Annotated, Literal

from cachetools.func import ttl_cache
from ddgs import DDGS
from ddgs.exceptions import DDGSException
from ddgs.utils import _expand_proxy_tb_alias
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tools import brave
from tools._models import ImageResult, ImageResults, SearchResult, SearchResults, VideoResult, VideoResults
from tools.base import WEB, tool

logger = logging.getLogger(__name__)

ATTEMPTS = 2

Query = Annotated[str, Field(description="Search query string")]
Region = Annotated[str, Field(description="Region for search (e.g., us-en, uk-en, ru-ru)")]
SafeSearch = Annotated[Literal["on", "moderate", "off"], Field(description="Safe search setting")]
TimeLimit = Annotated[Literal["d", "w", "m", "y"] | None, Field(description="Limit to the past day, week, month or year")]
MaxResults = Annotated[int, Field(description="Maximum number of results to return", ge=1, le=50)]
Page = Annotated[int, Field(description="Page number of results", ge=1)]
Backend = Annotated[str, Field(description="Search backend: auto, or comma-separated engine names")]


def _unwrap(url: str) -> str:
    """Return the target of a DuckDuckGo redirect link (//duckduckgo.com/l/?uddg=...), else `url`."""
    parts = urlsplit(url)
    if parts.netloc.endswith("duckduckgo.com") and parts.path == "/l/":
        return parse_qs(parts.query).get("uddg", [url])[0]
    return url


@ttl_cache(maxsize=256, ttl=600)
def _search(category: str, **kwargs) -> list[dict]:
    """Run a DDGS search, retrying once because its scraped backends fail intermittently."""
    error = None
    for _ in range(ATTEMPTS):
        try:
            ddgs = DDGS(proxy=_expand_proxy_tb_alias(os.environ.get("DDGS_PROXY")))
            return getattr(ddgs, category)(**kwargs)
        except DDGSException as e:
            error = e
    raise ToolError(f"DuckDuckGo {category} search failed: {error}")


@tool(
    name="search_text",
    description="Search the web with DuckDuckGo/DDGS (falls back to Brave if configured). Returns titles, URLs and snippets.",
    annotations=WEB,
)
def search_text(
    query: Query,
    region: Region = "us-en",
    safesearch: SafeSearch = "off",
    timelimit: TimeLimit = None,
    max_results: MaxResults = 10,
    page: Page = 1,
    backend: Backend = "auto",
) -> SearchResults:
    try:
        raw = _search(
            "text",
            query=query,
            region=region,
            safesearch=safesearch,
            timelimit=timelimit,
            max_results=max_results,
            page=page,
            backend=backend,
        )
    except ToolError:
        if not brave.api_key():
            raise
        logger.warning("DDGS text search failed; falling back to Brave")
        return brave.search(query, count=min(max_results, 20), offset=min(page - 1, 9))
    return SearchResults(
        engine="ddgs",
        results=[SearchResult(title=r["title"], url=_unwrap(r["href"]), snippet=r.get("body", "")) for r in raw],
    )


@tool(name="search_news", description="Search recent news with DuckDuckGo/DDGS.", annotations=WEB)
def search_news(
    query: Query,
    region: Region = "us-en",
    safesearch: SafeSearch = "off",
    timelimit: Annotated[Literal["d", "w", "m"] | None, Field(description="Limit to the past day, week or month")] = None,
    max_results: MaxResults = 10,
    page: Page = 1,
    backend: Backend = "auto",
) -> SearchResults:
    raw = _search(
        "news",
        query=query,
        region=region,
        safesearch=safesearch,
        timelimit=timelimit,
        max_results=max_results,
        page=page,
        backend=backend,
    )
    return SearchResults(
        engine="ddgs",
        results=[
            SearchResult(
                title=r["title"], url=r["url"], snippet=r.get("body", ""), source=r.get("source"), date=r.get("date")
            )
            for r in raw
        ],
    )


@tool(name="search_images", description="Search images with DuckDuckGo/DDGS.", annotations=WEB)
def search_images(
    query: Query,
    region: Region = "us-en",
    safesearch: SafeSearch = "off",
    timelimit: TimeLimit = None,
    max_results: MaxResults = 10,
    page: Page = 1,
    backend: Backend = "auto",
    size: Annotated[Literal["Small", "Medium", "Large", "Wallpaper"] | None, Field(description="Image size")] = None,
    color: Annotated[str | None, Field(description="Image color filter (e.g., Monochrome, Red, Blue)")] = None,
    type_image: Annotated[
        Literal["photo", "clipart", "gif", "transparent", "line"] | None, Field(description="Image type")
    ] = None,
    layout: Annotated[Literal["Square", "Tall", "Wide"] | None, Field(description="Image layout")] = None,
    license_image: Annotated[
        Literal["any", "Public", "Share", "ShareCommercially", "Modify", "ModifyCommercially"] | None,
        Field(description="Image license filter"),
    ] = None,
) -> ImageResults:
    raw = _search(
        "images",
        query=query,
        region=region,
        safesearch=safesearch,
        timelimit=timelimit,
        max_results=max_results,
        page=page,
        backend=backend,
        size=size,
        color=color,
        type_image=type_image,
        layout=layout,
        license_image=license_image,
    )
    return ImageResults(
        engine="ddgs",
        results=[
            ImageResult(
                title=r.get("title", ""),
                image_url=r["image"],
                thumbnail_url=r.get("thumbnail"),
                page_url=r.get("url"),
                width=int(r["width"]) if r.get("width") else None,
                height=int(r["height"]) if r.get("height") else None,
                source=r.get("source") or None,
            )
            for r in raw
        ],
    )


@tool(name="search_videos", description="Search videos with DuckDuckGo/DDGS.", annotations=WEB)
def search_videos(
    query: Query,
    region: Region = "us-en",
    safesearch: SafeSearch = "off",
    timelimit: Annotated[Literal["d", "w", "m"] | None, Field(description="Limit to the past day, week or month")] = None,
    max_results: MaxResults = 10,
    page: Page = 1,
    backend: Backend = "auto",
    resolution: Annotated[Literal["high", "standard"] | None, Field(description="Video resolution")] = None,
    duration: Annotated[Literal["short", "medium", "long"] | None, Field(description="Video duration")] = None,
    license_videos: Annotated[
        Literal["creativeCommon", "youtube"] | None, Field(description="Video license")
    ] = None,
) -> VideoResults:
    raw = _search(
        "videos",
        query=query,
        region=region,
        safesearch=safesearch,
        timelimit=timelimit,
        max_results=max_results,
        page=page,
        backend=backend,
        resolution=resolution,
        duration=duration,
        license_videos=license_videos,
    )
    return VideoResults(
        engine="ddgs",
        results=[
            VideoResult(
                title=r.get("title", ""),
                url=r["content"],
                description=r.get("description", ""),
                publisher=r.get("publisher") or r.get("uploader"),
                duration=r.get("duration") or None,
                published=r.get("published"),
                thumbnail_url=(r.get("images") or {}).get("medium"),
            )
            for r in raw
        ],
    )
