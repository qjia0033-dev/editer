"""分块策略 + 块分数聚合到文章级。

分块（评测时用来对比；线上入库仍是 fetch._chunk 的 800/100）：
- whole：整篇一块
- fixed：定长字符 + 重叠（和 fetch._chunk 完全同一实现）
- sentence_window：按句切，每块 window 句、步长 stride 句

聚合：
- max：取文章里分最高的那块（今天的行为）
- mean_top2：文章里最高两块的平均（只有一块就是那块）
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

from .base import Hit, calibrated, empty_components

_SPLIT_RE = re.compile(r"(?<=[。！？!?])|(?<=\.)\s+|\n+")


def whole(text: str) -> list[str]:
    text = " ".join((text or "").split())
    return [text] if text else []


def fixed(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    from ..fetch import _chunk
    return _chunk(text, size, overlap)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT_RE.split(text or "") if s and s.strip()]


def sentence_window(text: str, window: int = 3, stride: int = 2) -> list[str]:
    sentences = split_sentences(text)
    if not sentences:
        return []
    window = max(1, window)
    stride = max(1, stride)
    out = []
    for start in range(0, len(sentences), stride):
        out.append(" ".join(sentences[start:start + window]))
        if start + window >= len(sentences):
            break
    return out


STRATEGIES = {"whole": whole, "fixed": fixed, "sentence_window": sentence_window}


def chunk(text: str, strategy: str = "fixed", **params) -> list[str]:
    if strategy not in STRATEGIES:
        raise ValueError(f"未知分块策略：{strategy}（可选 {', '.join(STRATEGIES)}）")
    return STRATEGIES[strategy](text, **params)


# ----------------------------------------------------------------- 聚合
@dataclass
class DocHit:
    doc_id: str
    score: float
    chunk_id: str
    components: dict = field(default_factory=empty_components)
    reranked: bool = False      # 在重排池子里（score 已换成 sigmoid(重排分)）

    def calibrated(self) -> tuple[float | None, str | None]:
        return calibrated(self.components)

    def to_log(self) -> dict:
        return {"id": self.doc_id, "chunk": self.chunk_id,
                "score": round(float(self.score), 6),
                "components": {k: (round(float(v), 6) if isinstance(v, (int, float)) else v)
                               for k, v in self.components.items()}}


def aggregate(hits: list[Hit], method: str = "max", score_round: int | None = None) -> list[DocHit]:
    """块 -> 文章。按索引位置遍历、严格大于才替换、最后稳定排序，和旧 search 的同分次序一致。

    score_round：风格库旧实现存的是 round(score, 4)、但拿原始分去比，这里照做。
    """
    ordered = sorted(hits, key=lambda h: h.pos)
    if method == "mean_top2":
        groups: dict[str, list[Hit]] = {}
        for h in ordered:
            groups.setdefault(h.doc_id, []).append(h)
        out = []
        for doc_id, items in groups.items():
            top = sorted(items, key=lambda h: h.score, reverse=True)[:2]
            score = sum(h.score for h in top) / len(top)
            if score_round is not None:
                score = round(score, score_round)
            out.append(DocHit(doc_id=doc_id, score=score, chunk_id=top[0].id,
                              components=dict(top[0].components)))
        return sorted(out, key=lambda d: d.score, reverse=True)

    best: dict[str, DocHit] = {}
    for h in ordered:
        cur = best.get(h.doc_id)
        if cur is None or h.score > cur.score:
            score = round(h.score, score_round) if score_round is not None else h.score
            best[h.doc_id] = DocHit(doc_id=h.doc_id, score=score, chunk_id=h.id,
                                    components=dict(h.components))
    return sorted(best.values(), key=lambda d: d.score, reverse=True)
