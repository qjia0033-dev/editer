"""发布前的审核关卡和防重复发布。

规则：
1. `PUBLISH_REQUIRE_REVIEW` 里列的平台（逗号分隔，默认 website = WordPress 官网）只能发草稿库里的稿子，
   不能直接贴一段文字就发。设成 none 关掉这条。
2. 只要请求带了 draft_id，这篇草稿就必须已经审核通过（approved，或已经导出过的 published）。
3. 同一篇草稿、同一个平台、同一种发布方式只发一次：再发直接返回上次的结果，不再调平台接口。
   检查和发布在同一把锁里做，两个请求同时到也只会发出去一次。
"""
from __future__ import annotations

import os
import threading

PUBLISHABLE_STATUSES = ("approved", "published")
_DEFAULT_REQUIRED = "website"

_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_guard = threading.Lock()


class GateError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def platforms_requiring_review() -> set[str]:
    raw = os.getenv("PUBLISH_REQUIRE_REVIEW")
    raw = _DEFAULT_REQUIRED if raw is None or not raw.strip() else raw
    if raw.strip().lower() in ("none", "off", "0"):
        return set()
    return {p.strip() for p in raw.split(",") if p.strip()}


def check(platform: str, draft: dict | None, *, draft_id: str | None, platform_name: str = "") -> None:
    """不能发就抛 GateError。draft_id 给了但草稿不存在的情况由调用方先处理（404）。"""
    name = platform_name or platform
    if platform in platforms_requiring_review() and not draft_id:
        raise GateError(f"{name}只发审核通过的稿子：请从草稿发布（请求里要带 draft_id）")
    if draft is not None and draft.get("status") not in PUBLISHABLE_STATUSES:
        raise GateError("这篇稿子还没审核通过，不能发布")


def previous_publish(draft: dict | None, platform: str, mode: str) -> dict | None:
    """这篇草稿以前用同一平台、同一方式发成功过，就返回那条记录。"""
    if not draft:
        return None
    for entry in reversed(draft.get("published_to") or []):
        # 平台回的 mode 可能和请求的不同（公众号请求 publish、回 submitted），所以优先比请求时的方式
        asked = entry.get("requested_mode") or entry.get("mode")
        if entry.get("platform") == platform and asked == mode and entry.get("remote_id"):
            return entry
    return None


def lock_for(draft_id: str | None, platform: str):
    """同一篇草稿发同一平台时串行。没有 draft_id 不需要锁（也没法判重）。"""
    if not draft_id:
        return _NullLock()
    with _locks_guard:
        return _locks.setdefault((draft_id, platform), threading.Lock())


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
