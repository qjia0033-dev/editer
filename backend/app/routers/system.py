"""健康检查。"""
from __future__ import annotations

from ..config import settings
from ..schemas.system import HealthOut
from .base import ContractRouter

router = ContractRouter(tags=["system"])


@router.get("/health", response_model=HealthOut)
def health():
    return {"status": "ok", "vector_backend": settings.vector_backend,
            "sources": len(settings.sources)}
