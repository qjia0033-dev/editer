"""检索层配置：全部读环境变量，每次现取（测试可以直接 monkeypatch.setenv）。

默认值保持今天的行为：RETRIEVAL_MODE=hash、RERANK=off、去重跟着检索模式（hash 模式不碰稠密模型）、
服务只用本机已下载的模型（EMBED_LOCAL_ONLY=1，模型由 scripts/download_models.py 显式下载）。
其他模式和阈值都是待评测定的临时值。
"""
from __future__ import annotations
import os
from dataclasses import dataclass

MODES = ("hash", "bm25", "dense", "hybrid")
# 默认多语模型：中 / 英 / 马来文都能用，约 220MB（量化 ONNX）
DEFAULT_EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_RERANK_MODEL = "BAAI/bge-reranker-base"


def _env(name: str, default: str) -> str:
    value = os.getenv(name, "")
    return value.strip() if value and value.strip() else default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _on(name: str, default: bool) -> bool:
    return _env(name, "on" if default else "off").lower() in ("1", "on", "true", "yes")


@dataclass(frozen=True)
class RetrievalConfig:
    mode: str
    rerank: bool
    rerank_model: str
    rerank_top_n: int
    embed_model: str
    embed_local_only: bool
    embed_model_dir: str
    embed_cache_path: str
    fusion: str
    rrf_k: int
    dense_weight: float
    aggregation: str
    log_enabled: bool
    log_path: str
    log_max_bytes: int
    log_backups: int
    dedup_threshold_hash: float
    dedup_threshold_dense: float
    dedup_title_threshold: float
    dedup_embed: str

    def dedup_method(self) -> str:
        """去重用哪种向量：auto（本机已下载的稠密模型，没有就哈希）| dense | hash。

        DEDUP_EMBED=follow（默认）跟着检索模式：dense / hybrid 用 auto，hash / bm25 用 hash。
        """
        if self.dedup_embed == "follow":
            return "auto" if self.mode in ("dense", "hybrid") else "hash"
        return self.dedup_embed

    def dedup_threshold(self, method: str) -> float:
        """两种向量的余弦刻度不一样，阈值分开设。"""
        return self.dedup_threshold_dense if method == "dense" else self.dedup_threshold_hash


def load() -> RetrievalConfig:
    mode = _env("RETRIEVAL_MODE", "hash").lower()
    fusion = _env("HYBRID_FUSION", "rrf").lower()
    agg = _env("RETRIEVAL_AGG", "max").lower()
    dedup_embed = _env("DEDUP_EMBED", "follow").lower()
    return RetrievalConfig(
        mode=mode if mode in MODES else "hash",
        rerank=_on("RERANK", False),
        rerank_model=_env("RERANK_MODEL", DEFAULT_RERANK_MODEL),
        rerank_top_n=max(1, _int("RERANK_TOP_N", 20)),
        embed_model=_env("EMBED_MODEL", DEFAULT_EMBED_MODEL),
        # 只用本机已下载的模型、绝不在请求里联网下载（默认开；模型用 scripts/download_models.py 下）
        embed_local_only=_on("EMBED_LOCAL_ONLY", True),
        embed_model_dir=_env("EMBED_MODEL_DIR", "data/models"),
        embed_cache_path=_env("EMBED_CACHE_PATH", "data/embed_cache.sqlite3"),
        fusion=fusion if fusion in ("rrf", "weighted") else "rrf",
        rrf_k=max(1, _int("RRF_K", 60)),
        dense_weight=min(1.0, max(0.0, _float("HYBRID_DENSE_WEIGHT", 0.5))),
        aggregation=agg if agg in ("max", "mean_top2") else "max",
        log_enabled=_on("RETRIEVAL_LOG", True),
        log_path=_env("RETRIEVAL_LOG_PATH", "data/retrieval_log.jsonl"),
        log_max_bytes=max(64 * 1024, _int("RETRIEVAL_LOG_MAX_BYTES", 20 * 1024 * 1024)),
        log_backups=max(1, _int("RETRIEVAL_LOG_BACKUPS", 3)),
        # 都是临时值，等评测标注出来再调。DEDUP_THRESHOLD 是旧名字，只管哈希那条
        dedup_threshold_hash=_float("DEDUP_THRESHOLD_HASH", _float("DEDUP_THRESHOLD", 0.85)),
        dedup_threshold_dense=_float("DEDUP_THRESHOLD_DENSE", 0.9),
        dedup_title_threshold=_float("DEDUP_TITLE_THRESHOLD", 0.9),
        dedup_embed=dedup_embed if dedup_embed in ("follow", "auto", "dense", "hash") else "follow",
    )
