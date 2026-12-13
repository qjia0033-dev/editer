"""核心数据结构。"""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field, asdict
from typing import Optional


def stable_id(url: str, guid: str = "") -> str:
    """由 guid/url 派生稳定 ID（修复原 blueprint 用时间戳当主键的碰撞问题）。"""
    basis = (guid or url or "").strip().lower()
    return "art-" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


@dataclass
class Article:
    id: str
    title: str
    url: str
    source: str
    published_at: Optional[str] = None  # ISO 字符串
    summary: str = ""
    full_text: Optional[str] = None
    chunks: list[str] = field(default_factory=list)
    # 入库语义去重的标记：[{id, score, title_score, method}]，只提示、不丢弃（见 retrieval/dedup.py）
    possible_duplicate_of: list[dict] = field(default_factory=list)

    # 旧记录仅有来源名。区分新采集、粘贴和外部搜索，防止同名稿件误用 RSS 写作要求。
    source_kind: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Candidate:
    article: Article
    score: float
    matched_keywords: list[str] = field(default_factory=list)
    matched_snippet: str = ""
    is_duplicate: bool = False

    def to_dict(self) -> dict:
        d = self.article.to_dict()
        # 前端不需要全文/分块这种大字段，去掉减负
        d.pop("full_text", None)
        d.pop("chunks", None)
        return {
            **d,
            "score": round(self.score, 4),
            "matched_keywords": self.matched_keywords,
            "matched_snippet": self.matched_snippet,
            "is_duplicate": self.is_duplicate,
        }
