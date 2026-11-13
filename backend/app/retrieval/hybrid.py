"""关键词 + 向量混合检索。

- rrf（默认）：RRF 融合，每路按名次给 1/(k+名次)，名次从 1 起，k 默认 60。
  Hit.score 除以“每路都排第一”时的满分 n/(k+1)，落在 0-1；原始 RRF 分在 components["fusion"]。
- weighted：两路各自 min-max 归一化后加权求和（dense 权重 HYBRID_DENSE_WEIGHT）。
两种融合分都只看名次 / 本次查询内的相对大小，没有绝对刻度：向量那路给每个块都排了名，
和查询毫不相干的块也能拿到不小的融合分。所以融合分只用来排序；阈值和置信度一律用
components 里的 dense 余弦（向量那路退回哈希时是 hash 余弦），见 base.calibrated。
"""
from __future__ import annotations

from .base import Doc, Filters, Hit, empty_components, sort_hits


def rrf_fuse(rankings: list[list[Hit]], k: int = 60) -> dict[str, float]:
    """多路排名 -> {块 id: RRF 分}。每路 rankings[i] 必须已按分数降序。"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (k + rank)
    return scores


def _minmax(hits: list[Hit], key) -> dict[str, float]:
    if not hits:
        return {}
    values = [key(h) for h in hits]
    lo, hi = min(values), max(values)
    if hi - lo <= 1e-12:
        return {h.id: 1.0 for h in hits}
    return {h.id: (key(h) - lo) / (hi - lo) for h in hits}


class HybridRetriever:
    name = "hybrid"

    def __init__(self, keyword, vector, fusion: str = "rrf", rrf_k: int = 60, dense_weight: float = 0.5):
        self.keyword = keyword
        self.vector = vector
        self.fusion = fusion
        self.rrf_k = rrf_k
        self.dense_weight = dense_weight
        self.docs: list[Doc] = []

    @property
    def degraded(self) -> bool:
        return bool(getattr(self.vector, "degraded", False))

    def index(self, docs: list[Doc]) -> None:
        self.docs = list(docs)
        self.keyword.index(self.docs)
        self.vector.index(self.docs)

    def search(self, query: str, k: int | None, filters: Filters | None = None) -> list[Hit]:
        kw_hits = self.keyword.search(query, None, filters)
        vec_hits = self.vector.search(query, None, filters)
        by_id: dict[str, dict] = {}
        for hit in kw_hits + vec_hits:
            entry = by_id.setdefault(hit.id, {"doc_id": hit.doc_id, "pos": hit.pos,
                                              "components": empty_components()})
            for name, value in hit.components.items():
                if value is not None:
                    entry["components"][name] = value

        if self.fusion == "weighted":
            kw_norm = _minmax(kw_hits, lambda h: h.score)
            vec_norm = _minmax(vec_hits, lambda h: h.score)
            w = self.dense_weight
            fused = {cid: (1 - w) * kw_norm.get(cid, 0.0) + w * vec_norm.get(cid, 0.0) for cid in by_id}
            scaled = fused
        else:
            fused = rrf_fuse([kw_hits, vec_hits], self.rrf_k)
            best = 2.0 / (self.rrf_k + 1)
            scaled = {cid: s / best for cid, s in fused.items()}

        hits = []
        for cid, entry in by_id.items():
            comps = dict(entry["components"])
            comps["fusion"] = fused.get(cid, 0.0)
            hits.append(Hit(id=cid, score=scaled.get(cid, 0.0), components=comps,
                            doc_id=entry["doc_id"], pos=entry["pos"]))
        hits = sort_hits(hits)
        return hits if k is None else hits[:k]
