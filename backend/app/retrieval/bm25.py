"""纯 Python BM25（Okapi）。分词和 embedding._tokenize 一致：拉丁/数字按词，中文按字 bigram。

Hit.score = 原始 BM25 / 本次最高分（0-1，最高的那块总是 1.0），只用来排序：它是按查询相对归一化的，
没有绝对刻度，不能和阈值比（阈值和置信度由检索入口补上哈希余弦再比，见 engine）。
原始分放在 components["bm25"]。IDF 按全库算，过滤只决定哪些块参与排序。
"""
from __future__ import annotations
import math
from collections import Counter

from .. import embedding as emb
from .base import Doc, Filters, Hit, allowed, empty_components, sort_hits


def tokenize(text: str) -> list[str]:
    return emb._tokenize(text)


class BM25Retriever:
    name = "bm25"

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs: list[Doc] = []
        self.doc_len: list[int] = []
        self.avgdl = 0.0
        self.postings: dict[str, list[tuple[int, int]]] = {}  # token -> [(块位置, 词频)]
        self.idf: dict[str, float] = {}

    def index(self, docs: list[Doc]) -> None:
        self.docs = list(docs)
        self.doc_len = []
        postings: dict[str, list[tuple[int, int]]] = {}
        for i, doc in enumerate(self.docs):
            tf = Counter(tokenize(doc.text))
            self.doc_len.append(sum(tf.values()))
            for tok, n in tf.items():
                postings.setdefault(tok, []).append((i, n))
        self.postings = postings
        n_docs = len(self.docs)
        self.avgdl = (sum(self.doc_len) / n_docs) if n_docs else 0.0
        # Lucene 式 IDF：恒为正，常见词不会变负分
        self.idf = {tok: math.log(1 + (n_docs - len(p) + 0.5) / (len(p) + 0.5))
                    for tok, p in postings.items()}

    def raw_scores(self, query: str) -> dict[int, float]:
        scores: dict[int, float] = {}
        if not self.docs or self.avgdl <= 0:
            return scores
        for tok in set(tokenize(query)):
            plist = self.postings.get(tok)
            if not plist:
                continue
            idf = self.idf[tok]
            for i, tf in plist:
                denom = tf + self.k1 * (1 - self.b + self.b * self.doc_len[i] / self.avgdl)
                scores[i] = scores.get(i, 0.0) + idf * tf * (self.k1 + 1) / denom
        return scores

    def search(self, query: str, k: int | None, filters: Filters | None = None) -> list[Hit]:
        raw = self.raw_scores(query)
        keep = set(allowed(self.docs, filters)) if filters is not None and not filters.empty() else None
        items = [(i, s) for i, s in raw.items() if s > 0 and (keep is None or i in keep)]
        top = max((s for _, s in items), default=0.0)
        hits = []
        for i, s in items:
            comps = empty_components()
            comps["bm25"] = s
            doc = self.docs[i]
            hits.append(Hit(id=doc.id, score=s / top if top > 0 else 0.0, components=comps,
                            doc_id=doc.doc_id, pos=i))
        hits = sort_hits(hits)
        return hits if k is None else hits[:k]
