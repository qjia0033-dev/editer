"""信息源：列表、添加、搜索。"""
from __future__ import annotations
from fastapi import HTTPException

from .. import state
from ..config import settings
from ..schemas.sources import SourceReq, SourceSearchReq
from ..services.ingest import _write_sources
from ..source_discovery import FeedDiscoveryError, discover_sources, make_source
from ..schemas.sources import SourceAddedOut, SourceSearchOut, SourcesOut
from .base import ContractRouter

router = ContractRouter(tags=["sources"])


@router.get("/sources", response_model=SourcesOut)
def sources():
    decorated = state.source_health.decorate(settings.sources)
    return {
        "count": len(decorated),
        "sources": decorated,
        "health_summary": state.source_health.summary(settings.sources),
    }


@router.post("/sources/search", response_model=SourceSearchOut)
def search_sources(req: SourceSearchReq):
    """搜索可采集来源：行业推荐 + 公开 RSS 搜索。

    公开搜索失败不影响基础推荐结果；前端只展示用户能理解的推荐方式。
    """
    try:
        payload = discover_sources(req.query, req.limit, req.max_results)
    except FeedDiscoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    existing_urls = {item.get("url") for item in settings.sources}
    for item in payload["sources"]:
        item["exists"] = item.get("url") in existing_urls
    return {"count": len(payload["sources"]), **payload}


@router.post("/sources", response_model=SourceAddedOut)
def add_source(req: SourceReq):
    """添加一个内容来源。URL 可以是 RSS/Atom，也可以是暴露 RSS 的网站。"""
    try:
        source = make_source(req.url, req.name, req.max_results)
    except FeedDiscoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"来源解析失败：{e}")

    current = list(settings.sources)
    if any(item.get("url") == source["url"] for item in current):
        raise HTTPException(status_code=400, detail="这个来源已经存在")
    if any(item.get("name") == source["name"] for item in current):
        raise HTTPException(status_code=400, detail="这个来源名称已经存在")

    current.append(source)
    _write_sources(current)
    return {"source": source, "count": len(current)}
