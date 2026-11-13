"""用量统计第一版：记录每次重写 API 调用，提供汇总。

每条记录：类型、模型、成功/失败、耗时、时间、HTTP 状态、错误摘要、token 用量
（响应里有就记，没有就空）。绝不记录请求体里的密钥；错误摘要只取响应文本片段，
不含 Authorization 头。JSON 持久化、原子写、线程安全，记录数有上限防止无限增长。
"""
from __future__ import annotations
import threading
import time
import uuid

from .logging_setup import request_id_var, run_id_var
from .storage import atomic_write_json, read_json

_MAX_RECORDS = 500
# prompt_cache_hit/miss_tokens 是 DeepSeek 给的缓存命中拆分，算费用要用
_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens", "prompt_cache_hit_tokens", "prompt_cache_miss_tokens")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class UsageStore:
    def __init__(self, path: str):
        self.path = path
        self.records: list[dict] = []
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        data = read_json(self.path, default=None)
        if data:
            self.records = data.get("records", []) or []

    def _save_locked(self) -> None:
        atomic_write_json(self.path, {"records": self.records[-_MAX_RECORDS:]})

    @staticmethod
    def _clean_usage(usage) -> dict:
        if not isinstance(usage, dict):
            return {}
        out = {}
        for key in _TOKEN_KEYS:
            value = usage.get(key)
            if isinstance(value, (int, float)):
                out[key] = int(value)
        return out

    def record(self, *, type: str, model: str, ok: bool, latency_ms: int,
               error: str | None = None, usage=None, status_code: int | None = None,
               attempts: int = 1) -> dict:
        entry = {
            "id": "use-" + uuid.uuid4().hex[:12],
            "type": type,
            "model": model,
            "ok": bool(ok),
            "latency_ms": int(latency_ms),
            "status_code": status_code,
            "attempts": int(attempts or 1),  # 含重试在内一共发了几次请求
            "error": (str(error)[:300] if error else None),
            "usage": self._clean_usage(usage),
            "request_id": request_id_var.get(),  # 哪次请求（或哪个后台任务的发起请求）调的
            "run_id": run_id_var.get(),  # 编辑部工作流的哪次运行调的（不是工作流就是 None）
            "at": _now_iso(),
        }
        with self._lock:
            self.records.append(entry)
            if len(self.records) > _MAX_RECORDS:
                self.records = self.records[-_MAX_RECORDS:]
            self._save_locked()
        return entry

    def for_run(self, run_id: str) -> list[dict]:
        """某次编辑部工作流运行的全部模型调用。"""
        with self._lock:
            return [dict(r) for r in self.records if r.get("run_id") == run_id]

    def summary(self) -> dict:
        with self._lock:
            records = list(self.records)
        total = len(records)
        success = sum(1 for r in records if r.get("ok"))
        failed = total - success
        latencies = [r["latency_ms"] for r in records if isinstance(r.get("latency_ms"), int)]
        avg_latency = int(sum(latencies) / len(latencies)) if latencies else 0
        tokens = {key: 0 for key in _TOKEN_KEYS}
        by_model: dict[str, dict] = {}
        for record in records:
            model = record.get("model") or "unknown"
            bucket = by_model.setdefault(model, {"calls": 0, "success": 0, "failed": 0, "total_tokens": 0})
            bucket["calls"] += 1
            bucket["success" if record.get("ok") else "failed"] += 1
            usage = record.get("usage") or {}
            for key in _TOKEN_KEYS:
                tokens[key] += int(usage.get(key, 0) or 0)
            bucket["total_tokens"] += int(usage.get("total_tokens", 0) or 0)
        recent = [
            {key: record.get(key) for key in
             ("type", "model", "ok", "latency_ms", "status_code", "error", "usage", "at")}
            for record in records[-10:]
        ][::-1]
        return {
            "total_calls": total,
            "success": success,
            "failed": failed,
            "success_rate": round(success / total, 3) if total else None,
            "avg_latency_ms": avg_latency,
            "tokens": tokens,
            "by_model": by_model,
            "recent": recent,
            "last_call_at": records[-1]["at"] if records else None,
        }
