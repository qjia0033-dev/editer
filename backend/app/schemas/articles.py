"""文章、搜索、筛选、采集相关的请求模型。"""
from __future__ import annotations
from pydantic import BaseModel, Field

from .common import JSONDict, Number, OpenOut, Out



class SearchReq(BaseModel):
    keywords: list[str]
    top_n: int | None = None
    min_score: float | None = None


class FilterReq(BaseModel):
    query: str = ""
    exclude_keywords: list[str] = Field(default_factory=list)
    source: str | None = None
    only_new: bool = True
    hide_rewritten: bool = True
    top_n: int = 30
    min_score: float | None = None


class IngestReq(BaseModel):
    # 兼容旧字段 source（单个来源）；新增 sources（多选）。两者皆空 = 全部来源。
    source: str | None = None
    sources: list[str] | None = None

    def resolved_keys(self) -> list[str]:
        """合并 source + sources，去重保序。返回空列表表示采集全部来源。"""
        keys: list[str] = []
        if self.sources:
            keys.extend(self.sources)
        if self.source:
            keys.append(self.source)
        seen: set[str] = set()
        out: list[str] = []
        for key in keys:
            key = (key or "").strip()
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out


class IdsReq(BaseModel):
    article_ids: list[str]


class ConfirmReq(BaseModel):
    article_ids: list[str]
    rewrite: bool = False
    export: bool = False


class PasteArticleReq(BaseModel):
    """粘贴文章入池：正文必填，标题/链接选填。

    入池后直接标记“已确认”，走与文章池完全相同的 brief/重写管线——
    预览即生成，不为粘贴路径单开一套逻辑。
    """
    text: str
    title: str = ""
    url: str = ""


# ----------------------------- 响应模型 -----------------------------

class ArticleOut(OpenOut):
    """文章对外视图。开放：文章 dict 来自向量库（本地 JSON 或 Pinecone），采集来源可能带额外字段。"""
    id: str
    title: str | None = None
    url: str | None = None
    source: str | None = None
    source_kind: str | None = Field(default=None, description="rss、paste 或 external，旧数据可能没有该字段")
    published_at: str | None = None
    summary: str | None = None
    status: str | None = None
    has_rewrite: bool | None = None
    # 搜索 / 筛选结果才有
    score: Number | None = None
    matched_keywords: list[str] | None = None
    matched_snippet: str | None = None
    is_duplicate: bool | None = None
    filter_reason: str | None = None
    # 入库语义去重标记：[{id, score, title_score, method}]，只提示疑似重复，不会丢文章
    possible_duplicate_of: list[JSONDict] | None = None


class ArticleDetailOut(ArticleOut):
    full_text: str | None = None
    rewrite: JSONDict | None = None


class ArticleListOut(Out):
    count: int
    articles: list[ArticleOut]
    saved_count: int
    ignored_count: int


class PasteArticleOut(Out):
    article: ArticleOut
    existed: bool


class SearchOut(Out):
    count: int
    candidates: list[ArticleOut]


class FilterEcho(Out):
    query: str
    exclude_keywords: list[str]
    source: str
    only_new: bool
    hide_rewritten: bool
    top_n: int


class FilterOut(Out):
    count: int
    candidates: list[ArticleOut]
    filters: FilterEcho


class ConfirmOut(Out):
    confirmed: int
    rewrite: str | None = None


class IgnoreOut(Out):
    ignored: int


class IngestOut(Out):
    ingested: int
    skipped_seen: int
    selected_sources: list[str]
    all_sources: bool
    source: str
    sources: list[JSONDict]
    possible_duplicates: int | None = None  # 这次新入库的文章里有几篇被标了疑似重复
