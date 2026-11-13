"""后台任务相关的响应模型（任务接口的请求体复用各业务的请求模型）。"""
from __future__ import annotations
from typing import Any

from .common import JSONDict, Out


class JobOut(Out):
    """任务对外视图，字段固定（job_store.JobManager._public）。result 的形状随任务类型变：
    ingest → IngestOut，rewrite / compose → RewriteOut，rewrite_batch → 批量结果，humanize → HumanizeOut，
    matrix → 各平台版本；失败时 result 为空、error 是中文说明。"""
    id: str
    type: str
    title: str | None = None
    status: str
    progress: JSONDict
    result: Any = None
    error: Any = None
    request_id: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class JobListOut(Out):
    jobs: list[JobOut]
