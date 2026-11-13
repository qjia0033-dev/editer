"""健康检查的响应模型。"""
from __future__ import annotations

from .common import Out


class HealthOut(Out):
    status: str               # ok；数据库连不上时是 degraded
    vector_backend: str
    sources: int
    database: str = "ok"      # ok / error
    database_kind: str = ""   # sqlite / postgres
