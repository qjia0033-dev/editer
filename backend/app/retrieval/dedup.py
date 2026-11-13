"""入库时的语义去重：只打标记，不丢文章（是不是重复由人判断）。

对每篇新文章，找库里（和同一批里更早的）最像的文章：
- 内容相似度：DEDUP_EMBED=follow（默认，跟着检索模式：hash / bm25 用哈希向量，dense / hybrid 用 auto）
  | auto（本机已下载的稠密模型，没有就哈希；绝不为了去重联网下模型）| dense | hash
- 标题相似度：标题分词（同 embedding._tokenize）的 Jaccard，标题至少 3 个词才算
内容 ≥ 该方法的阈值（DEDUP_THRESHOLD_HASH / DEDUP_THRESHOLD_DENSE，两种余弦刻度不同）或标题 ≥
DEDUP_TITLE_THRESHOLD 就记进 article.possible_duplicate_of，每条都带 method，评测能分开看。
阈值都是临时值，等评测标注出来再调。URL / ID 精确去重仍在 vectordb.is_seen。
库里文章的向量按（方法, 文章 id, 文本指纹）缓存在内存里，每次入库只给新文章和改过的文章编码。
"""
from __future__ import annotations
import hashlib
import logging
import threading

import numpy as np

from .. import embedding as emb
from . import config as rconfig
from .dense import get_embedder

log = logging.getLogger("retrieval.dedup")

MAX_MATCHES = 5
_TEXT_CHARS = 2000
_MIN_TITLE_TOKENS = 3
_CACHE_MAX = 50000                       # 超过就整个清掉重来（一篇一条向量，几十 MB 以内）
_vec_cache: dict[str, dict[str, tuple[str, np.ndarray]]] = {}   # 方法键 -> 文章 id -> (文本指纹, 向量)
_vec_lock = threading.Lock()


def _get(article, key: str):
    return article.get(key) if isinstance(article, dict) else getattr(article, key, None)


def doc_text(article) -> str:
    body = _get(article, "full_text") or _get(article, "summary") or ""
    return f"{_get(article, 'title') or ''}\n{body[:_TEXT_CHARS]}".strip()


def _title_tokens(title: str) -> set[str]:
    return set(emb._tokenize(title or ""))


def _jaccard(ta: set[str], tb: set[str]) -> float:
    if len(ta) < _MIN_TITLE_TOKENS or len(tb) < _MIN_TITLE_TOKENS:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def title_similarity(a: str, b: str) -> float:
    return _jaccard(_title_tokens(a), _title_tokens(b))


def _vectorizer(embedder, cfg):
    """返回 (方法名, 缓存键或 None, 文本列表 -> 归一化矩阵)。"""
    method = cfg.dedup_method()
    if embedder is None and method != "hash":
        allow = False if method == "auto" else None
        embedder = get_embedder(cfg.embed_model, allow_download=allow)
    if embedder is not None:
        name = getattr(embedder, "model_name", None)
        key = f"dense:{name}" if isinstance(name, str) and name else None   # 没有模型名的桩不进缓存
        return "dense", key, lambda texts: embedder.embed_passages(texts)

    def hash_vectors(texts):
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        return np.stack(emb.embed_texts(texts))  # 已 L2 归一化（空文本是零向量）
    return "hash", f"hash:{emb.EMBEDDING_VERSION}", hash_vectors


def _fingerprint(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _vectors(refs: list, cache_key: str | None, vectorize) -> np.ndarray:
    """refs 的文章向量；有缓存键时只给缓存里没有（或文本变了）的文章编码。"""
    texts = [doc_text(a) for a in refs]
    if cache_key is None or not refs:
        return vectorize(texts)
    ids = [_get(a, "id") or "" for a in refs]
    prints = [_fingerprint(t) for t in texts]
    with _vec_lock:
        cache = _vec_cache.setdefault(cache_key, {})
        rows = [cache.get(i) for i in ids]
    rows = [r[1] if r and r[0] == p else None for r, p in zip(rows, prints)]
    todo = [n for n, r in enumerate(rows) if r is None]
    if todo:
        fresh = vectorize([texts[n] for n in todo])
        for j, n in enumerate(todo):
            rows[n] = np.asarray(fresh[j], dtype=np.float32)
        with _vec_lock:
            if sum(len(c) for c in _vec_cache.values()) + len(todo) > _CACHE_MAX:
                _vec_cache.clear()
            cache = _vec_cache.setdefault(cache_key, {})
            for n in todo:
                if ids[n]:
                    cache[ids[n]] = (prints[n], rows[n])
    return np.stack(rows)


def reset_cache() -> None:
    with _vec_lock:
        _vec_cache.clear()


def flag_duplicates(new_articles: list, existing: list[dict], *, embedder=None,
                    threshold: float | None = None, title_threshold: float | None = None) -> int:
    """给 new_articles 里疑似重复的文章设 possible_duplicate_of=[{id, score, title_score, method}]。

    返回被标记的文章数。existing 是库里已有的文章 dict（不会被修改）。
    """
    if not new_articles:
        return 0
    cfg = rconfig.load()
    title_threshold = cfg.dedup_title_threshold if title_threshold is None else title_threshold
    new_ids = {_get(a, "id") for a in new_articles}
    pool = [a for a in existing if a.get("id") and a.get("id") not in new_ids]

    method, cache_key, vectorize = _vectorizer(embedder, cfg)
    threshold = cfg.dedup_threshold(method) if threshold is None else threshold
    refs = pool + list(new_articles)            # 新文章也和同一批里更早的比
    ref_vecs = _vectors(refs, cache_key, vectorize)
    ref_titles = [_title_tokens(_get(a, "title")) for a in refs]
    sims = ref_vecs[len(pool):] @ ref_vecs.T if len(refs) else np.zeros((0, 0))

    flagged = 0
    for i, art in enumerate(new_articles):
        matches = []
        my_title = ref_titles[len(pool) + i]
        for j in range(len(pool) + i):
            content = float(sims[i, j])
            title = _jaccard(my_title, ref_titles[j])
            if content >= threshold or title >= title_threshold:
                matches.append({"id": _get(refs[j], "id"), "score": round(content, 4),
                                "title_score": round(title, 4), "method": method})
        matches.sort(key=lambda m: (m["score"], m["title_score"]), reverse=True)
        if matches:
            flagged += 1
        if isinstance(art, dict):
            art["possible_duplicate_of"] = matches[:MAX_MATCHES]
        else:
            art.possible_duplicate_of = matches[:MAX_MATCHES]
    if flagged:
        log.info("入库语义去重：%d 篇疑似重复（只标记不丢弃）", flagged,
                 extra={"method": method, "threshold": threshold, "title_threshold": title_threshold})
    return flagged
