"""检索入口：一个语料（文章候选池 / 风格库）一个 RetrievalEngine。

retrieve() 按 RETRIEVAL_MODE 选 retriever → 块级检索 → 聚合到文章级 → 补齐可比阈值的余弦 → 可选重排
→ 返回 Retrieval。调用方用完结果后调 Retrieval.commit(final_ids) 写一行检索日志（最终交出去的是哪些）。

索引都按语料指纹缓存（_rev / 条数变化就重建）：
- hash 模式：缓存文档列表和转好的向量数组，排序和旧实现逐位一致。
- 其他模式：重建（加载模型、给全部块编码）在引擎锁外面做，同一时间只有一个线程在建；
  别的请求不等它，先用上一版索引，没有上一版就临时用哈希检索（日志里 index=stale / warming）。
  退回哈希的索引也缓存，到 get_embedder 的重试间隔再重建。
- 服务启动时 warm_in_background() 在后台先把模型和索引建好（只在 mode≠hash 或开了重排时）。
"""
from __future__ import annotations
import logging
import threading
import time
from typing import Callable

import numpy as np

from .. import embedding as emb
from . import config as rconfig
from . import dense as dense_mod
from . import log as rlog
from .base import Doc, Filters
from .bm25 import BM25Retriever
from .chunking import DocHit, aggregate
from .dense import DenseRetriever
from .hash import HashRetriever
from .hybrid import HybridRetriever
from .rerank import get_reranker, sigmoid

log = logging.getLogger("retrieval")


def build_retriever(mode: str, cfg: rconfig.RetrievalConfig | None = None, embedder=None):
    """按模式造一个（还没建索引的）retriever。评测脚本也用它。"""
    cfg = cfg or rconfig.load()
    if mode == "bm25":
        return BM25Retriever()
    if mode == "dense":
        return DenseRetriever(embedder=embedder, model_name=cfg.embed_model)
    if mode == "hybrid":
        return HybridRetriever(BM25Retriever(), DenseRetriever(embedder=embedder, model_name=cfg.embed_model),
                               fusion=cfg.fusion, rrf_k=cfg.rrf_k, dense_weight=cfg.dense_weight)
    return HashRetriever()


class Retrieval:
    """一次检索的结果 + 日志。hits 是前 k 篇；candidates 是聚合后的全部候选（日志只记前 50）。"""

    def __init__(self, *, corpus: str, endpoint: str, query: str, k: int, filters: Filters | None,
                 mode: str, effective_mode: str, degraded: bool, reranked: bool,
                 candidates: list[DocHit], docs: list[Doc], index_state: str | None = None):
        self.corpus = corpus
        self.endpoint = endpoint
        self.query = query
        self.k = k
        self.filters = filters
        self.mode = mode
        self.effective_mode = effective_mode
        self.degraded = degraded
        self.reranked = reranked
        self.candidates = candidates
        self.index_state = index_state   # None = 当前索引；stale = 上一版；warming = 临时哈希
        self._docs = docs
        self._by_id: dict[str, Doc] | None = None
        self._committed = False

    @property
    def hits(self) -> list[DocHit]:
        return self.candidates[:self.k]

    @property
    def threshold_on(self) -> str:
        """阈值 / 置信度比的是哪一路余弦：dense 或 hash。"""
        for cand in self.candidates:
            _, name = cand.calibrated()
            if name:
                return name
        return "dense" if self.effective_mode in ("dense", "hybrid") else "hash"

    def doc(self, chunk_id: str) -> Doc | None:
        if self._by_id is None:
            self._by_id = {d.id: d for d in self._docs}
        return self._by_id.get(chunk_id)

    def chunk_text(self, hit: DocHit) -> str:
        doc = self.doc(hit.chunk_id)
        return doc.text if doc else ""

    def commit(self, final_ids: list[str] | None = None, extra: dict | None = None) -> None:
        """写一行检索日志；同一次检索只写一次。final_ids 缺省 = hits。"""
        if self._committed:
            return
        self._committed = True
        entry = {
            "endpoint": self.endpoint,
            "corpus": self.corpus,
            "mode": self.mode,
            "effective_mode": self.effective_mode,
            "degraded": self.degraded,
            "rerank": self.reranked,
            "query": self.query,
            "filters": self.filters.to_log() if self.filters else None,
            "k": self.k,
            "candidates": [c.to_log() for c in self.candidates[:rlog.CANDIDATES_MAX]],
            "final": list(final_ids) if final_ids is not None else [h.doc_id for h in self.hits],
        }
        if self.index_state:
            entry["index"] = self.index_state
        if extra:
            entry["extra"] = extra
        rlog.write(entry)


class _Index:
    __slots__ = ("key", "fp", "retriever", "docs", "expires")

    def __init__(self, key, fp, retriever, docs, expires):
        self.key, self.fp, self.retriever, self.docs, self.expires = key, fp, retriever, docs, expires

    def fresh(self, key, fp) -> bool:
        return self.key == key and self.fp == fp and (self.expires is None or time.monotonic() < self.expires)


class RetrievalEngine:
    def __init__(self, corpus: str, records: Callable[[], list[Doc]],
                 fingerprint: Callable[[], tuple], score_round: int | None = None):
        self.corpus = corpus
        self._records = records
        self._fingerprint = fingerprint
        self.score_round = score_round
        self._hash: _Index | None = None    # hash 模式的索引
        self._cache: _Index | None = None   # 其他模式的索引
        self._building = False
        self._lock = threading.Lock()

    def invalidate(self) -> None:
        with self._lock:
            self._cache = None
            self._hash = None

    def _hash_index(self, fp) -> tuple[HashRetriever, list[Doc]]:
        with self._lock:
            if self._hash is not None and self._hash.fp == fp:
                return self._hash.retriever, self._hash.docs
        docs = self._records()
        r = HashRetriever()
        r.index(docs)
        with self._lock:
            self._hash = _Index("hash", fp, r, docs, None)
        return r, docs

    def _retriever(self, mode: str, cfg: rconfig.RetrievalConfig):
        """返回 (retriever, docs, index_state)。"""
        fp = self._fingerprint()
        if mode == "hash":
            r, docs = self._hash_index(fp)
            return r, docs, None
        key = (mode, cfg.embed_model, cfg.embed_local_only, cfg.embed_model_dir, cfg.fusion, cfg.rrf_k,
               cfg.dense_weight)
        with self._lock:
            cur = self._cache
            if cur is not None and cur.fresh(key, fp):
                return cur.retriever, cur.docs, None
            if self._building:   # 别的线程正在建：不等它
                if cur is not None and cur.key == key:
                    return cur.retriever, cur.docs, "stale"
                building_elsewhere = True
            else:
                self._building = True
                building_elsewhere = False
        if building_elsewhere:
            r, docs = self._hash_index(fp)
            return r, docs, "warming"
        try:
            docs = self._records()
            r = build_retriever(mode, cfg)   # 加载模型 + 给全部块编码：可能慢，所以在锁外
            r.index(docs)
            degraded = bool(getattr(r, "degraded", False))
            # 退回哈希的也缓存，但到重试间隔就重建（模型可能已经能用了）
            expires = time.monotonic() + dense_mod._RETRY_AFTER if degraded else None
            with self._lock:
                self._cache = _Index(key, fp, r, docs, expires)
            return r, docs, None
        finally:
            with self._lock:
                self._building = False

    def warm(self, mode: str | None = None) -> None:
        """先把模型和索引建好（服务启动时在后台调）。hash 模式什么都不做。"""
        cfg = rconfig.load()
        mode = mode if mode in rconfig.MODES else cfg.mode
        if mode != "hash":
            self._retriever(mode, cfg)

    def retrieve(self, query: str, k: int, filters: Filters | None = None, *,
                 endpoint: str, mode: str | None = None) -> Retrieval:
        cfg = rconfig.load()
        mode = mode if mode in rconfig.MODES else cfg.mode
        k = max(0, int(k))
        retriever, docs, index_state = self._retriever(mode, cfg)
        hits = retriever.search(query, None, filters)
        candidates = aggregate(hits, cfg.aggregation, self.score_round)
        degraded = bool(getattr(retriever, "degraded", False)) or index_state == "warming"
        if index_state == "warming":
            effective = "hash"
        elif mode == "hybrid":
            effective = "hybrid(hash)" if degraded else "hybrid"
        else:
            effective = retriever.name
        result = Retrieval(corpus=self.corpus, endpoint=endpoint, query=query, k=k, filters=filters,
                           mode=mode, effective_mode=effective, degraded=degraded, reranked=False,
                           candidates=candidates, docs=docs, index_state=index_state)
        _fill_calibrated(result)
        if cfg.rerank and candidates and k > 0:
            self._rerank(result, cfg)
        return result

    def _rerank(self, result: Retrieval, cfg: rconfig.RetrievalConfig) -> None:
        reranker = get_reranker(cfg.rerank_model)
        if reranker is None:
            return
        # 只排前 RERANK_TOP_N 篇（和评测一致），其余保持原顺序排在后面
        pool, rest = result.candidates[:cfg.rerank_top_n], result.candidates[cfg.rerank_top_n:]
        try:
            scores = reranker.score(result.query, [result.chunk_text(c) for c in pool])
        except Exception as e:
            log.warning("重排失败，保持原排序：%s", e)
            return
        for cand, raw in zip(pool, scores):
            cand.components["rerank"] = raw
            cand.score = round(sigmoid(raw), self.score_round) if self.score_round is not None else sigmoid(raw)
            cand.reranked = True
        pool.sort(key=lambda c: c.score, reverse=True)
        result.candidates = pool + rest
        result.reranked = True


def _fill_calibrated(result: Retrieval) -> None:
    """bm25 模式的候选没有余弦：用块里已存的哈希向量补上 components["hash"]，阈值和置信度拿它比。"""
    missing = [c for c in result.candidates if c.calibrated()[0] is None]
    if not missing:
        return
    qv = emb.embed_texts([result.query])[0]
    for cand in missing:
        doc = result.doc(cand.chunk_id)
        if doc is None:
            continue
        vec = doc.vector if doc.vector is not None else emb.embed_texts([doc.text])[0]
        cand.components["hash"] = emb.cosine(qv, np.array(vec, dtype=np.float32))


def warm_in_background(engines) -> threading.Thread | None:
    """服务启动时在后台加载模型、建索引，第一个请求不用等。hash 模式且不重排时什么都不做。"""
    cfg = rconfig.load()
    if cfg.mode == "hash" and not cfg.rerank:
        return None
    engines = [e for e in engines if e is not None]

    def run():
        t0 = time.perf_counter()
        for engine in engines:
            try:
                engine.warm(cfg.mode)
            except Exception as e:
                log.warning("检索索引预热失败（请求时再建）：%s", e)
        if cfg.rerank:
            get_reranker(cfg.rerank_model)
        log.info("检索预热完成", extra={"mode": cfg.mode, "rerank": cfg.rerank,
                                         "seconds": round(time.perf_counter() - t0, 2)})

    thread = threading.Thread(target=run, name="retrieval-warmup", daemon=True)
    thread.start()
    return thread
