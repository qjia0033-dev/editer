"""共享单例：各类存储、任务管理器、发布账号、锁。整个进程只创建一次。

其他模块一律写 `from .. import state` 再用 `state.draft_store`，不要
`from ..state import draft_store`——测试会整个替换这些对象（main.draft_store = ...），
按模块属性读才能拿到替换后的那个。settings 是同一个可变对象，直接导入即可。
"""
from __future__ import annotations
import os
import threading
from pathlib import Path

from . import handoff as handoff_mod
from .config import settings
from .draft_store import DraftStore
from .edit_log import EditLog
from .job_store import JobManager
from .llm import configure as configure_llm
from .publish_accounts import PublishAccounts
from .source_health import SourceHealthStore
from .style_store import StyleVectorStore
from .usage_store import UsageStore
from .vectordb import get_store

store = get_store()
style_store = StyleVectorStore(settings.style_store_path)
draft_store = DraftStore(settings.draft_store_path)
source_health = SourceHealthStore(settings.source_health_path)
usage_store = UsageStore(settings.usage_store_path)


class _CurrentUsageStore:
    """每次记账时再取 state.usage_store：测试整个换掉用量库后，模型调用也记到新的那个里。"""

    def record(self, **fields):
        return usage_store.record(**fields)


configure_llm(usage_recorder=_CurrentUsageStore())  # 每次模型调用都记进用量统计
edit_log = EditLog(settings.edit_log_path)
job_manager = JobManager(settings.job_store_path)
EXPORT_DIR = Path(os.getenv("EXPORT_DIR", "exports"))  # 发布导出目录；测试指到临时目录

# 自动发布（官方接口）
publish_accounts = PublishAccounts(settings.publish_accounts_path)
handoff_store = handoff_mod.HandoffStore(settings.handoff_path)
_publish_log_lock = threading.Lock()
_creds_locks: dict[str, threading.Lock] = {}
_creds_locks_guard = threading.Lock()

# 设置写入串行化：避免并发 PUT 同时读改写 .env。
_settings_lock = threading.Lock()
