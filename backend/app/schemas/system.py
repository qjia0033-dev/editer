"""健康检查的响应模型。"""
from __future__ import annotations

from .common import Out


class HealthOut(Out):
    status: str
    vector_backend: str
    sources: int
