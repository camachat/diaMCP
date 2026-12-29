"""Structured result types shared by the search tools."""

from pydantic import BaseModel


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: str | None = None
    date: str | None = None
    extra_snippets: list[str] = []


class SearchResults(BaseModel):
    engine: str
    results: list[SearchResult]


class ImageResult(BaseModel):
    title: str
    image_url: str
    thumbnail_url: str | None = None
    page_url: str | None = None
    width: int | None = None
    height: int | None = None
    source: str | None = None


class ImageResults(BaseModel):
    engine: str
    results: list[ImageResult]


class VideoResult(BaseModel):
    title: str
    url: str
    description: str = ""
    publisher: str | None = None
    duration: str | None = None
    published: str | None = None
    thumbnail_url: str | None = None


class VideoResults(BaseModel):
    engine: str
    results: list[VideoResult]
