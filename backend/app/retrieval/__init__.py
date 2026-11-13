"""可插拔检索层（第二期：可评测的检索）。

模式（RETRIEVAL_MODE）：hash（默认，今天的行为）| bm25 | dense | hybrid；RERANK=on 再加交叉编码器重排。
每次检索都追加一行到检索日志（data/retrieval_log.jsonl），评测脚本从那里读候选、分数和最终上下文。
"""
from .base import COMPONENT_KEYS, Doc, Filters, Hit, Retriever, detect_language
from .chunking import DocHit, aggregate, chunk
from .engine import Retrieval, RetrievalEngine, build_retriever

__all__ = ["COMPONENT_KEYS", "Doc", "DocHit", "Filters", "Hit", "Retrieval", "RetrievalEngine",
           "Retriever", "aggregate", "build_retriever", "chunk", "detect_language"]
