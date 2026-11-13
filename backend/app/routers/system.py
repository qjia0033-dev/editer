"""健康检查。"""
from __future__ import annotations

from .. import db as dbmod
from ..config import settings
from ..schemas.system import HealthOut
from .base import ContractRouter

router = ContractRouter(tags=["system"])


@router.get("/health", response_model=HealthOut)
def health():
    db = dbmod.get_db()
    db_ok = db.ping()
    return {"status": "ok" if db_ok else "degraded", "vector_backend": settings.vector_backend,
            "sources": len(settings.sources), "database": "ok" if db_ok else "error", "database_kind": db.kind}
