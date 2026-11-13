"""本地哈希向量检索：今天的行为，作为基线。

逐块用已存的哈希向量和 embedding.cosine 算分，和旧 vectordb / style_store 的 search 数值完全一致
（同一函数、同样的 float32 数组，不做矩阵化，免得 BLAS 求和顺序带来末位差异）。
"""
from __future__ import annotations
import numpy as np

from .. import embedding as emb
from .base import Doc, Filters, Hit, allowed, empty_components, sort_hits


class HashRetriever:
    name = "hash"

    def __init__(self):
        self.docs: list[Doc] = []
        self._vecs: list[np.ndarray] = []

    def index(self, docs: list[Doc]) -> None:
        self.docs = list(docs)
        # 建索引时就转成 float32 数组（和旧实现每次现转的数组完全一样），查询时不再重复转
        self._vecs = [np.array(d.vector if d.vector is not None else emb.embed_texts([d.text])[0],
                               dtype=np.float32) for d in self.docs]

    def search(self, query: str, k: int | None, filters: Filters | None = None) -> list[Hit]:
        qv = emb.embed_texts([query])[0]
        hits = []
        for i in allowed(self.docs, filters):
            doc = self.docs[i]
            score = emb.cosine(qv, self._vecs[i])
            comps = empty_components()
            comps["hash"] = score
            hits.append(Hit(id=doc.id, score=score, components=comps, doc_id=doc.doc_id, pos=i))
        hits = sort_hits(hits)
        return hits if k is None else hits[:k]
