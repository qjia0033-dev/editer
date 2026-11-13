"""检索层的公共类型：Doc（被检索的块）、Hit（命中）、Filters（元数据过滤）、Retriever 协议。

所有 retriever 都按“块”检索：Doc.id 是块 id（如 art-xxx::0），Doc.doc_id 是所属文章 id；
聚合到文章级在 chunking.aggregate 里做。
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

# components 固定这五个键（没算的为 None），日志和评测脚本按这个读。fusion 只有 hybrid 有（原始 RRF / 加权分）
COMPONENT_KEYS = ("bm25", "dense", "hash", "rerank", "fusion")
# 有绝对刻度、能和阈值比的分（余弦）；按这个顺序取第一个有值的。bm25 / fusion / 重排都是排序用的相对分
CALIBRATED_KEYS = ("dense", "hash")


def empty_components() -> dict:
    return {key: None for key in COMPONENT_KEYS}


def calibrated(components: dict) -> tuple[float | None, str | None]:
    """阈值 / 置信度用的分：稠密余弦，没有就哈希余弦。返回 (分, 哪一路)；都没有返回 (None, None)。"""
    for key in CALIBRATED_KEYS:
        value = components.get(key)
        if value is not None:
            return float(value), key
    return None, None


@dataclass
class Doc:
    id: str
    text: str
    doc_id: str = ""
    meta: dict = field(default_factory=dict)   # source / language / published_at / title
    vector: list | None = None                 # 已存的本地哈希向量（没有就现算）

    def __post_init__(self):
        if not self.doc_id:
            self.doc_id = self.id


@dataclass
class Hit:
    id: str
    score: float                 # 本模式的排序分（只管排序；和阈值比用 calibrated(components)）
    components: dict = field(default_factory=empty_components)
    doc_id: str = ""
    pos: int = 0                 # 在索引里的位置：同分时按它保序，保证和旧实现排序一致

    def __post_init__(self):
        if not self.doc_id:
            self.doc_id = self.id

    def to_log(self) -> dict:
        return {"id": self.id, "score": _round(self.score), "components": {
            k: _round(v) for k, v in self.components.items()}}


def _round(value):
    return round(float(value), 6) if isinstance(value, (int, float)) else value


# ----------------------------------------------------------------- 元数据过滤
_CJK_CHAR_RE = re.compile("[㐀-鿿豈-﫿]")
_LATIN_WORD_RE = re.compile(r"[a-z][a-z'\-]+")


def detect_language(text: str) -> str:
    """和 style_store._detect_language 同一规则：中文字数 vs 拉丁词数。"""
    cjk = len(_CJK_CHAR_RE.findall(text or ""))
    latin = len(_LATIN_WORD_RE.findall((text or "").lower()))
    if cjk > latin:
        return "zh"
    if latin > 0:
        return "en"
    return "unknown"


@dataclass
class Filters:
    """检索前先按元数据收窄（先过滤再取 topN，避免“先取全局 topN 再过滤导致空”）。"""
    source: str | list[str] | None = None      # 来源 / 媒体 / 风格库名，精确匹配
    language: str | list[str] | None = None    # zh / en / unknown
    date_from: str | None = None               # ISO 日期，按字符串前缀比较（含当天）
    date_to: str | None = None

    def empty(self) -> bool:
        return not (self.source or self.language or self.date_from or self.date_to)

    def allows(self, meta: dict) -> bool:
        if self.source:
            wanted = [self.source] if isinstance(self.source, str) else list(self.source)
            if (meta.get("source") or "") not in wanted:
                return False
        if self.language:
            wanted = [self.language] if isinstance(self.language, str) else list(self.language)
            if (meta.get("language") or "unknown") not in wanted:
                return False
        if self.date_from or self.date_to:
            day = (meta.get("published_at") or "")[:10]
            if not day:
                return False  # 设了日期范围却没有日期：不放进来
            if self.date_from and day < self.date_from[:10]:
                return False
            if self.date_to and day > self.date_to[:10]:
                return False
        return True

    def to_log(self) -> dict | None:
        if self.empty():
            return None
        return {k: v for k, v in (("source", self.source), ("language", self.language),
                                  ("date_from", self.date_from), ("date_to", self.date_to)) if v}


def allowed(docs: list[Doc], filters: Filters | None) -> list[int]:
    if filters is None or filters.empty():
        return list(range(len(docs)))
    return [i for i, d in enumerate(docs) if filters.allows(d.meta)]


def sort_hits(hits: list[Hit]) -> list[Hit]:
    """分数降序，同分按索引位置（Python 排序稳定，先按 pos 排好再按分数排）。"""
    return sorted(sorted(hits, key=lambda h: h.pos), key=lambda h: h.score, reverse=True)


@runtime_checkable
class Retriever(Protocol):
    name: str

    def index(self, docs: list[Doc]) -> None: ...

    def search(self, query: str, k: int | None, filters: Filters | None = None) -> list[Hit]: ...
