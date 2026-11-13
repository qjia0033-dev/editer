"""来源健康状态库：每个来源的真实采集健康度，不只是来源列表。

记录每个来源的 last_fetch_at / last_success_at / last_error / last_count /
consecutive_failures，让首页和来源页能看懂哪个源在掉链子。JSON 持久化、原子写、
线程安全（采集任务在后台线程里更新）。
"""
from __future__ import annotations
import threading
import time

from .storage import atomic_write_json, read_json


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---- 面向用户的友好错误文案 ----
# 采集失败的底层异常（SSL/urlopen/超时/解析等）对客户没有意义，反而像故障。
# 对外一律转成可读提示，原始异常只留在内部存储和日志里。
_FRIENDLY_CONNECTION = "来源连接失败，请稍后重试或检查 RSS 地址"
_FRIENDLY_NOT_FOUND = "来源地址无法访问，请检查 RSS 地址是否正确"
_FRIENDLY_SERVER = "来源服务器暂时不可用，请稍后重试"
_FRIENDLY_PARSE = "来源内容解析失败，请确认这是有效的 RSS / Atom 源"
_FRIENDLY_GENERIC = "来源暂时无法采集，请稍后重试"

_FRIENDLY_MESSAGES = frozenset({
    _FRIENDLY_CONNECTION, _FRIENDLY_NOT_FOUND, _FRIENDLY_SERVER,
    _FRIENDLY_PARSE, _FRIENDLY_GENERIC,
})


def friendly_error(raw: str | None) -> str | None:
    """把底层采集异常转成用户能看懂的提示。

    幂等：已经是友好文案的输入原样返回，可安全地在多处重复调用。原始异常仍可由
    调用方保留在内部字段或日志中，但默认绝不直接展示给用户（不出现 urlopen /
    SSLError / EOF / traceback 等技术细节）。
    """
    if not raw:
        return None
    text = str(raw).strip()
    if not text or text in _FRIENDLY_MESSAGES:
        return text or None
    low = text.lower()
    if any(tok in low for tok in (
            "ssl", "eof", "urlopen", "urlerror", "timed out", "timeout",
            "connection", "getaddrinfo", "name or service", "network",
            "unreachable", "reset by peer", "refused", "certificate",
            "handshake", "_ssl", "max retries", "errno", "winerror")):
        return _FRIENDLY_CONNECTION
    if any(tok in low for tok in (
            "404", "not found", "403", "forbidden", "401", "unauthorized",
            "410", "gone", "no such host")):
        return _FRIENDLY_NOT_FOUND
    if any(tok in low for tok in (
            "500", "502", "503", "504", "server error", "bad gateway",
            "service unavailable", "gateway time")):
        return _FRIENDLY_SERVER
    if any(tok in low for tok in (
            "parse", "解析", "not well-formed", "syntax", "malformed",
            "invalid", "no entries", "not a feed", "feed", "xml", "html",
            "decode", "json")):
        return _FRIENDLY_PARSE
    return _FRIENDLY_GENERIC


class SourceHealthStore:
    def __init__(self, path: str):
        self.path = path
        self.health: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        data = read_json(self.path, default=None)
        if data:
            self.health = data.get("sources", {}) or {}

    def _save_locked(self) -> None:
        atomic_write_json(self.path, {"sources": self.health})

    @staticmethod
    def _key(source: dict) -> str:
        return (source.get("url") or source.get("name") or "").strip()

    def _entry(self, source: dict) -> dict:
        key = self._key(source)
        record = self.health.get(key)
        if not record:
            record = {
                "key": key,
                "name": source.get("name", ""),
                "url": source.get("url", ""),
                "last_fetch_at": None,
                "last_success_at": None,
                "last_error": None,
                "last_error_at": None,
                "last_count": None,
                "consecutive_failures": 0,
                "total_fetches": 0,
                "total_successes": 0,
                "total_articles": 0,
            }
            self.health[key] = record
        else:
            if source.get("name"):
                record["name"] = source["name"]
            if source.get("url"):
                record["url"] = source["url"]
        return record

    # ---- 采集回写 ----
    def record_attempt(self, source: dict) -> None:
        with self._lock:
            record = self._entry(source)
            record["last_fetch_at"] = _now_iso()
            record["total_fetches"] += 1
            self._save_locked()

    def record_success(self, source: dict, count: int) -> None:
        with self._lock:
            record = self._entry(source)
            record["last_success_at"] = _now_iso()
            record["last_count"] = int(count)
            record["consecutive_failures"] = 0
            record["last_error"] = None
            record["total_successes"] += 1
            record["total_articles"] += int(count)
            self._save_locked()

    def record_failure(self, source: dict, error: str) -> None:
        with self._lock:
            record = self._entry(source)
            record["last_error"] = (error or "未知错误")[:300]
            record["last_error_at"] = _now_iso()
            record["consecutive_failures"] += 1
            record["last_count"] = 0
            self._save_locked()

    # ---- 状态判定 ----
    @staticmethod
    def _status_for(record: dict | None) -> str:
        if not record or not record.get("last_fetch_at"):
            return "unknown"
        failures = record.get("consecutive_failures", 0)
        if failures >= 2:
            return "failing"
        if failures == 1:
            return "warning"
        return "healthy"

    def _public(self, source: dict, record: dict | None) -> dict:
        if record:
            health = dict(record)
        else:
            health = {
                "key": self._key(source),
                "name": source.get("name", ""),
                "url": source.get("url", ""),
                "last_fetch_at": None,
                "last_success_at": None,
                "last_error": None,
                "last_error_at": None,
                "last_count": None,
                "consecutive_failures": 0,
            }
        health["status"] = self._status_for(record)
        # 对外屏蔽原始异常：last_error 永远是友好文案。原始报错仍保留在内部
        # 记录（self.health / source_health.json）和日志里，供排查使用。
        health["last_error"] = friendly_error(health.get("last_error"))
        return health

    def get(self, source: dict) -> dict:
        with self._lock:
            return self._public(source, self.health.get(self._key(source)))

    def decorate(self, sources: list[dict]) -> list[dict]:
        """给来源列表附上 health 字段，供 /sources 直接返回。"""
        with self._lock:
            decorated = []
            for source in sources:
                item = dict(source)
                item["health"] = self._public(source, self.health.get(self._key(source)))
                decorated.append(item)
            return decorated

    def summary(self, sources: list[dict]) -> dict:
        counts = {"healthy": 0, "warning": 0, "failing": 0, "unknown": 0}
        for item in self.decorate(sources):
            status = item["health"]["status"]
            counts[status] = counts.get(status, 0) + 1
        return {"total": len(sources), **counts}
