"""信息源相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .common import JSONDict, OpenOut, Out



class SourceReq(BaseModel):
    url: str
    name: str | None = None
    max_results: int = 25


class SourceStyleReq(BaseModel):
    """完整替换来源规则。库名和要求都为 null 时解除绑定。"""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field(min_length=1)
    style_library: str | None = Field(min_length=1)
    instruction: str | None = Field(default=None, max_length=2000)


class SourceSearchReq(BaseModel):
    query: str
    limit: int = 8
    max_results: int = 25


# ----------------------------- 响应模型 -----------------------------

class SourcesOut(Out):
    count: int
    sources: list[JSONDict]  # 来源配置 + 健康状态，字段由 source_health.decorate 决定
    health_summary: JSONDict


class SourceStyleOut(Out):
    source: JSONDict


class SourceSearchOut(OpenOut):
    """开放：除 count 外是 source_discovery.discover_sources 的返回原样展开。"""
    count: int
    sources: list[JSONDict]
    search_mode: str | None = None
    web_error: Any = None
    web_count: int | None = None
    fallback_count: int | None = None


class SourceAddedOut(Out):
    """添加来源 / 外部订阅后的结果（/sources 和 /external/add-feed 共用）。"""
    source: JSONDict
    count: int
