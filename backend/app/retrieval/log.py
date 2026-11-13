"""检索日志：每次检索追加一行 JSON 到 RETRIEVAL_LOG_PATH（默认 data/retrieval_log.jsonl）。

一行包含 ts / request_id / endpoint / corpus / mode / query（截断 500 字）/ filters / k /
candidates（前 50 篇：id、分数、各路分数）/ final（最终交出去的 id）。不写密钥：query 先过 logging_setup.redact。
超过 RETRIEVAL_LOG_MAX_BYTES 就滚动（.1 .2 .3…，保留 RETRIEVAL_LOG_BACKUPS 份）。
"""
from __future__ import annotations
import json
import logging
import os
import threading
import time

from ..logging_setup import current_request_id, redact
from . import config as rconfig

log = logging.getLogger("retrieval.log")

QUERY_MAX_CHARS = 500
CANDIDATES_MAX = 50
_lock = threading.Lock()


def _rotate(path: str, backups: int) -> None:
    for i in range(backups - 1, 0, -1):
        src, dst = f"{path}.{i}", f"{path}.{i + 1}"
        if os.path.exists(src):
            os.replace(src, dst)
    os.replace(path, f"{path}.1")


def write(entry: dict) -> None:
    """追加一行。写失败只打警告，绝不影响检索本身。"""
    cfg = rconfig.load()
    if not cfg.log_enabled:
        return
    line = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "request_id": current_request_id(),
        **entry,
    }
    line["query"] = redact((line.get("query") or "")[:QUERY_MAX_CHARS])
    line["candidates"] = list(line.get("candidates") or [])[:CANDIDATES_MAX]
    data = json.dumps(line, ensure_ascii=False, default=str) + "\n"
    path = cfg.log_path
    try:
        with _lock:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            if os.path.exists(path) and os.path.getsize(path) + len(data.encode("utf-8")) > cfg.log_max_bytes:
                _rotate(path, cfg.log_backups)
            with open(path, "a", encoding="utf-8") as f:
                f.write(data)
    except Exception as e:
        log.warning("检索日志写入失败：%s", e)
