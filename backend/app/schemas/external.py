"""外部搜索 / 导入相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel

from .common import JSONDict, OpenOut, Out



class ExternalSearchReq(BaseModel):
    query: str
    topic: str = "general"          # general | news | finance
    time_range: str | None = None   # day | week | month | year | None
    max_results: int = 10


class FeedSearchReq(BaseModel):
    url: str


class ExternalImportItem(BaseModel):
    url: str
    title: str = ""
    snippet: str = ""
    source: str | None = None
    published_at: str | None = None


class ExternalImportReq(BaseModel):
    items: list[ExternalImportItem]


class AddFeedReq(BaseModel):
    url: str
    name: str | None = None
    max_results: int = 25


# ----------------------------- 响应模型 -----------------------------

class ExternalSearchOut(OpenOut):
    """开放：Tavily / Brave 的结果整理在 external_search 模块里，这里只加了 count 和每条的 exists。"""
    provider: str | None = None
    topic: str | None = None
    time_range: Any = None
    query: str | None = None
    answer: Any = None
    results: list[JSONDict]
    count: int


class FeedSearchOut(OpenOut):
    """开放：Feedsearch 的结果；回退到本地发现时多 fallback、note 两个键。"""
    query: str | None = None
    count: int
    feeds: list[JSONDict]
    fallback: str | None = None
    note: str | None = None


class ExternalImportOut(Out):
    imported: int
    skipped: int
    imported_items: list[JSONDict]
    skipped_items: list[JSONDict]
