"""故障注入：演示和测试时，在真实代码路径上制造模型超时、模型乱回、检索为空、发布失败。

只有 WORKFLOW_FAULTS=on 时才生效；默认关，生产环境不会被注入。
用法：工作流节点在调用业务代码前 `with faults.active(run_id, spec):`，业务代码在注入点调用
`faults.take("llm_timeout")` 之类，返回 True 就表示这一次要出故障（每次消耗一个次数）。

spec 例子：{"llm_timeout": 2, "bad_json": 1, "empty_retrieval": true, "publish_fail": 1}
  - llm_timeout：前 N 次模型调用直接按超时失败（走真实的 LLMTimeout → ServiceError 路径）
  - bad_json：前 N 次模型调用返回一段不是 JSON 的文字（走真实的结构校验和自动重做）
  - empty_retrieval：风格样例检索当成什么都没找到
  - publish_fail：前 N 次发布按「平台暂时不可用」失败
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import threading

KINDS = ("llm_timeout", "bad_json", "empty_retrieval", "publish_fail")

_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("fault_run", default=None)
_remaining: dict[str, dict[str, int]] = {}
_lock = threading.Lock()


def enabled() -> bool:
    return os.getenv("WORKFLOW_FAULTS", "").strip().lower() in ("1", "on", "true", "yes")


def clean_spec(spec: dict | None) -> dict:
    """只留认识的键；没开故障注入时一律清空。"""
    if not spec or not enabled():
        return {}
    out = {}
    for key in KINDS:
        value = spec.get(key)
        if key == "empty_retrieval":
            if value:
                out[key] = 10 ** 6  # 整个运行期间都生效
        elif isinstance(value, int) and not isinstance(value, bool) and value > 0:
            out[key] = min(value, 10)
    return out


def arm(run_id: str, spec: dict) -> None:
    """登记一次运行的故障次数（运行开始时调一次；重试不会重新加满）。"""
    with _lock:
        _remaining[run_id] = dict(spec)


@contextlib.contextmanager
def active(run_id: str):
    token = _current.set(run_id)
    try:
        yield
    finally:
        _current.reset(token)


def take(kind: str) -> bool:
    if not enabled():
        return False
    run_id = _current.get()
    if not run_id:
        return False
    with _lock:
        left = _remaining.get(run_id, {}).get(kind, 0)
        if left <= 0:
            return False
        _remaining[run_id][kind] = left - 1
        return True


def peek(kind: str) -> bool:
    """只看不消耗（检索为空这种整段生效的用它）。"""
    if not enabled():
        return False
    run_id = _current.get()
    with _lock:
        return bool(run_id and _remaining.get(run_id, {}).get(kind, 0) > 0)
