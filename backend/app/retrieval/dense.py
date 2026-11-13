"""稠密向量检索（fastembed / onnxruntime）。

- 模型按 EMBED_MODEL 选，第一次用到才加载（懒加载），进程内只加载一次。
- 向量按 (模型, 文本哈希) 缓存在本机 sqlite（EMBED_CACHE_PATH），重启后不用重算。
- fastembed 没装、模型下不来（离线）或加载失败：打一条警告，退回本地哈希向量，服务照常启动。
"""
from __future__ import annotations
import hashlib
import logging
import os
import sqlite3
import threading
import time

import numpy as np

from . import config as rconfig
from .base import Doc, Filters, Hit, allowed, empty_components, sort_hits
from .hash import HashRetriever

log = logging.getLogger("retrieval.dense")

# 需要加前缀的模型（e5 系列不加前缀效果明显变差）
_PREFIXES = {
    "intfloat/multilingual-e5-small": ("query: ", "passage: "),
}
# fastembed 自带列表里没有、要自己登记的模型
_CUSTOM_MODELS = {
    "intfloat/multilingual-e5-small": {"hf": "intfloat/multilingual-e5-small", "dim": 384,
                                        "model_file": "onnx/model.onnx", "size_in_gb": 0.47},
}


# ----------------------------------------------------------------- 向量缓存
class VectorCache:
    """(模型, 文本哈希) -> float32 向量。sqlite 是标准库，不加依赖。"""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._ready = False

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        if not self._ready:
            conn.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, model TEXT, "
                         "dim INTEGER, vec BLOB)")
            self._ready = True
        return conn

    @staticmethod
    def key(model: str, text: str) -> str:
        return hashlib.sha256(f"{model}\0{text}".encode("utf-8")).hexdigest()

    def get_many(self, keys: list[str]) -> dict[str, np.ndarray]:
        if not keys:
            return {}
        out: dict[str, np.ndarray] = {}
        try:
            with self._lock:
                conn = self._connect()
                try:
                    for start in range(0, len(keys), 500):
                        part = keys[start:start + 500]
                        rows = conn.execute(
                            f"SELECT key, vec FROM vectors WHERE key IN ({','.join('?' * len(part))})", part)
                        for k, blob in rows:
                            out[k] = np.frombuffer(blob, dtype=np.float32)
                finally:
                    conn.close()
        except Exception as e:  # 缓存坏了只是慢一点，不影响检索
            log.warning("向量缓存读取失败：%s", e)
        return out

    def put_many(self, model: str, items: dict[str, np.ndarray]) -> None:
        if not items:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with self._lock:
                conn = self._connect()
                try:
                    conn.executemany(
                        "INSERT OR REPLACE INTO vectors (key, model, dim, vec) VALUES (?, ?, ?, ?)",
                        [(k, model, int(v.shape[0]), np.asarray(v, dtype=np.float32).tobytes())
                         for k, v in items.items()])
                    conn.commit()
                finally:
                    conn.close()
        except Exception as e:
            log.warning("向量缓存写入失败：%s", e)


# ----------------------------------------------------------------- 编码器
def _normalize(mat: np.ndarray) -> np.ndarray:
    mat = np.asarray(mat, dtype=np.float32)
    if mat.ndim == 1:
        mat = mat[None, :]
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return mat / norms


class Embedder:
    """把文本编成 L2 归一化向量；带缓存。model 只要有 embed(list[str]) -> 可迭代向量 即可（测试可以塞桩）。"""

    def __init__(self, model_name: str, model, cache: VectorCache | None = None):
        self.model_name = model_name
        self.model = model
        self.cache = cache
        self.query_prefix, self.passage_prefix = _PREFIXES.get(model_name, ("", ""))

    def _embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        keys = [VectorCache.key(self.model_name, t) for t in texts]
        cached = self.cache.get_many(keys) if self.cache else {}
        missing = [i for i, k in enumerate(keys) if k not in cached]
        if missing:
            fresh = _normalize(np.array(list(self.model.embed([texts[i] for i in missing])),
                                        dtype=np.float32))
            new_items = {keys[i]: fresh[j] for j, i in enumerate(missing)}
            cached.update(new_items)
            if self.cache:
                self.cache.put_many(self.model_name, new_items)
        return _normalize(np.stack([cached[k] for k in keys]))

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._embed([self.passage_prefix + (t or "") for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([self.query_prefix + (text or "")])[0]


# (模型, 模型目录, 向量缓存) -> (编码器或 None, 上次加载时间, 那次是否允许下载)
_embedders: dict[tuple, tuple[Embedder | None, float, bool]] = {}
_embedders_lock = threading.Lock()          # 只护着上面的字典，加载模型时不拿它
_load_locks: dict[tuple, threading.Lock] = {}  # 每个模型一把：同一个模型只加载一次，别的模型不用等
_RETRY_AFTER = 600  # 加载失败后 10 分钟内不再重试，免得每次检索都卡在加载上


def silence_fastembed_logs() -> None:
    """fastembed 用 loguru 直接往 stderr 打 ERROR，绕过我们的 JSON 日志；失败原因由我们自己记。"""
    try:
        from loguru import logger
        logger.disable("fastembed")
    except Exception:
        pass


def _load_fastembed():
    """单独成函数：测试把它换成抛 ImportError，模拟没装 fastembed。"""
    import fastembed  # noqa: F401
    from fastembed import TextEmbedding
    silence_fastembed_logs()
    return TextEmbedding


def _register_custom(TextEmbedding, model_name: str) -> None:
    spec = _CUSTOM_MODELS.get(model_name)
    if not spec:
        return
    known = {m["model"].lower() for m in TextEmbedding.list_supported_models()}
    if model_name.lower() in known:
        return
    from fastembed.common.model_description import ModelSource, PoolingType
    TextEmbedding.add_custom_model(
        model=model_name, pooling=PoolingType.MEAN, normalization=True,
        sources=ModelSource(hf=spec["hf"]), dim=spec["dim"], model_file=spec["model_file"],
        size_in_gb=spec["size_in_gb"])


def _cached(key: tuple, allow_download: bool):
    """缓存里能直接用的结果：(True, 编码器或 None)；要重新加载返回 (False, None)。"""
    hit = _embedders.get(key)
    if not hit:
        return False, None
    embedder, at, tried_download = hit
    if embedder is not None:
        return True, embedder          # 已加载就复用，不管这次许不许下载：同一个模型只占一份内存
    if time.time() - at < _RETRY_AFTER and (tried_download or not allow_download):
        return True, None              # 刚失败过，且这次也不会比上次多试什么
    return False, None


def get_embedder(model_name: str | None = None, allow_download: bool | None = None) -> Embedder | None:
    """拿到（并缓存）一个编码器；不可用时返回 None，调用方退回哈希向量。

    allow_download 只决定“还没加载过时能不能联网下”；已经加载好的实例谁来要都给同一个。
    """
    cfg = rconfig.load()
    model_name = model_name or cfg.embed_model
    if allow_download is None:
        allow_download = not cfg.embed_local_only
    key = (model_name, cfg.embed_model_dir, cfg.embed_cache_path)
    with _embedders_lock:
        done, embedder = _cached(key, allow_download)
        if done:
            return embedder
        load_lock = _load_locks.setdefault(key, threading.Lock())
    with load_lock:
        with _embedders_lock:          # 等锁期间别的线程可能已经加载好了
            done, embedder = _cached(key, allow_download)
            if done:
                return embedder
        embedder = None
        try:
            TextEmbedding = _load_fastembed()
            _register_custom(TextEmbedding, model_name)
            os.makedirs(cfg.embed_model_dir, exist_ok=True)
            model = TextEmbedding(model_name, cache_dir=cfg.embed_model_dir,
                                  local_files_only=not allow_download)
            embedder = Embedder(model_name, model, VectorCache(cfg.embed_cache_path))
            log.info("稠密向量模型已加载：%s", model_name)
        except ImportError as e:
            log.warning("没装 fastembed，稠密检索退回本地哈希向量：%s", e)
        except Exception as e:
            log.warning("稠密向量模型 %s 不可用（%s），退回本地哈希向量",
                        model_name, "只用本机已下载的模型" if not allow_download else "加载失败",
                        extra={"error": str(e)[:300]})
        with _embedders_lock:
            _embedders[key] = (embedder, time.time(), bool(allow_download))
        return embedder


def reset_embedders() -> None:
    with _embedders_lock:
        _embedders.clear()
        _load_locks.clear()


# ----------------------------------------------------------------- 检索
class DenseRetriever:
    """余弦相似度检索。Hit.score = 余弦，components["dense"] 同值。

    编码器不可用时整个退回 HashRetriever：name 变成 "hash"，degraded=True，components 只有 hash。
    """

    def __init__(self, embedder: Embedder | None = None, model_name: str | None = None,
                 allow_download: bool | None = None):
        self.embedder = embedder if embedder is not None else get_embedder(model_name, allow_download)
        self.degraded = self.embedder is None
        self._fallback = HashRetriever() if self.degraded else None
        self.name = "hash" if self.degraded else "dense"
        self.docs: list[Doc] = []
        self.matrix: np.ndarray | None = None

    def index(self, docs: list[Doc]) -> None:
        self.docs = list(docs)
        if self.degraded:
            self._fallback.index(self.docs)
            return
        self.matrix = self.embedder.embed_passages([d.text for d in self.docs]) if self.docs else None

    def search(self, query: str, k: int | None, filters: Filters | None = None) -> list[Hit]:
        if self.degraded:
            return self._fallback.search(query, k, filters)
        if self.matrix is None or not len(self.docs):
            return []
        qv = self.embedder.embed_query(query)
        scores = self.matrix @ qv
        hits = []
        for i in allowed(self.docs, filters):
            s = float(scores[i])
            comps = empty_components()
            comps["dense"] = s
            doc = self.docs[i]
            hits.append(Hit(id=doc.id, score=s, components=comps, doc_id=doc.doc_id, pos=i))
        hits = sort_hits(hits)
        return hits if k is None else hits[:k]
