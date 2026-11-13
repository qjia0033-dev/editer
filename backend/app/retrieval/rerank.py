"""可选的交叉编码器重排（fastembed TextCrossEncoder），只对前 RERANK_TOP_N 篇做，其余保持原顺序排在后面。

懒加载、可降级：模型不可用时 get_reranker 返回 None，检索结果保持原排序。
重排后 score = sigmoid(原始分)，落在 0-1，只用来排序；原始分在 components["rerank"]。
阈值和置信度仍用向量余弦（base.calibrated），不看重排分。
"""
from __future__ import annotations
import logging
import math
import os
import threading
import time

from . import config as rconfig

log = logging.getLogger("retrieval.rerank")


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    z = math.exp(x)
    return z / (1.0 + z)


class Reranker:
    """model 只要有 rerank(query, documents) -> 可迭代分数 即可（测试可以塞桩）。"""

    def __init__(self, model_name: str, model):
        self.model_name = model_name
        self.model = model

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self.model.rerank(query, list(texts))]


_rerankers: dict[tuple, tuple[Reranker | None, float]] = {}
_lock = threading.Lock()                      # 只护着上面的字典，加载模型时不拿它
_load_locks: dict[tuple, threading.Lock] = {}
_RETRY_AFTER = 600


def _load_cross_encoder():
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    from .dense import silence_fastembed_logs
    silence_fastembed_logs()
    return TextCrossEncoder


def _cached(key: tuple):
    hit = _rerankers.get(key)
    if hit and (hit[0] is not None or time.time() - hit[1] < _RETRY_AFTER):
        return True, hit[0]
    return False, None


def get_reranker(model_name: str | None = None) -> Reranker | None:
    cfg = rconfig.load()
    model_name = model_name or cfg.rerank_model
    key = (model_name, cfg.embed_local_only, cfg.embed_model_dir)
    with _lock:
        done, reranker = _cached(key)
        if done:
            return reranker
        load_lock = _load_locks.setdefault(key, threading.Lock())
    with load_lock:
        with _lock:
            done, reranker = _cached(key)
            if done:
                return reranker
        reranker = None
        try:
            TextCrossEncoder = _load_cross_encoder()
            os.makedirs(cfg.embed_model_dir, exist_ok=True)
            model = TextCrossEncoder(model_name, cache_dir=cfg.embed_model_dir,
                                     local_files_only=cfg.embed_local_only)
            reranker = Reranker(model_name, model)
            log.info("重排模型已加载：%s", model_name)
        except ImportError as e:
            log.warning("没装 fastembed，跳过重排：%s", e)
        except Exception as e:
            log.warning("重排模型 %s 不可用，跳过重排", model_name, extra={"error": str(e)[:300]})
        with _lock:
            _rerankers[key] = (reranker, time.time())
        return reranker


def reset_rerankers() -> None:
    with _lock:
        _rerankers.clear()
        _load_locks.clear()
