"""外部搜索：搜文章、找 RSS、导入、加订阅。"""
from __future__ import annotations
import logging
from fastapi import HTTPException

from .. import external_search as ext_search, state
from ..config import settings
from ..fetch import enrich
from ..models import Article, stable_id
from ..schemas.external import AddFeedReq, ExternalImportReq, ExternalSearchReq, FeedSearchReq
from ..services.articles import _existing_article_urls
from ..services.ingest import edit_sources
from ..services.settings import _resolve_search_key
from ..source_discovery import FeedDiscoveryError, discover_feed_url, make_source, source_name_from_url
from ..schemas.external import ExternalImportOut, ExternalSearchOut, FeedSearchOut
from ..schemas.sources import SourceAddedOut
from .base import ContractRouter

log = logging.getLogger("main")

router = ContractRouter(tags=["external"])


@router.post("/external/search", response_model=ExternalSearchOut)
def external_search_articles(req: ExternalSearchReq):
    """按 query 搜外部文章。provider/key 未配置时返回 400，明确提示去设置页配置。"""
    provider = settings.search_provider
    if not provider:
        raise HTTPException(
            status_code=400,
            detail="未配置外部搜索服务，请到设置页选择 Tavily 或 Brave 并填写 API key。")
    key = _resolve_search_key(provider)
    try:
        result = ext_search.external_search(
            provider, key, req.query, req.topic, req.time_range, req.max_results)
    except ext_search.ExternalSearchError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))

    existing = _existing_article_urls()
    for item in result["results"]:
        item["exists"] = item.get("url") in existing
    result["count"] = len(result["results"])
    return result


@router.post("/external/feedsearch", response_model=FeedSearchOut)
def external_feedsearch(req: FeedSearchReq):
    """按网站 URL 找 RSS/Atom/JSON feed。

    优先用 Feedsearch（免 key）；它被上游人机校验拦截时，回退到本地 feed 发现
    （抓站点 HTML 找 <link> feed），保证“按网站找 RSS”在 feedsearch.dev 不可用时仍可用。
    """
    try:
        result = ext_search.feed_search(req.url)
    except ext_search.ExternalSearchError as primary_error:
        try:
            feed_url = discover_feed_url(req.url)
        except Exception:
            # 本地发现也失败：把 Feedsearch 的明确失败信息返回，不假装成功。
            raise HTTPException(status_code=primary_error.status_code, detail=str(primary_error))
        result = {
            "query": req.url,
            "count": 1,
            "feeds": [{
                "url": feed_url,
                "title": source_name_from_url(feed_url),
                "site_name": source_name_from_url(req.url),
                "item_count": None, "last_updated": None, "score": None,
                "content_type": "", "is_podcast": False, "via": "local-discovery",
            }],
            "fallback": "local-discovery",
            "note": "已通过智能来源发现补充结果。",
        }
        log.info("feedsearch 回退到本地来源发现：%s（%s）", req.url, primary_error)
    existing = {item.get("url") for item in settings.sources}
    for feed in result["feeds"]:
        feed["exists"] = feed.get("url") in existing
    return result


@router.post("/external/import", response_model=ExternalImportOut)
def external_import(req: ExternalImportReq):
    """把选中的外部搜索结果导入候选池：建 Article → enrich 抓全文（失败用 snippet）→ 去重入池。"""
    if not req.items:
        raise HTTPException(status_code=400, detail="请选择要导入的文章")

    existing_urls = _existing_article_urls()
    seen_now: set[str] = set()
    fresh: list[Article] = []
    imported: list[dict] = []
    skipped: list[dict] = []

    for item in req.items:
        url = (item.url or "").strip()
        if not url:
            skipped.append({"url": "", "reason": "缺少 URL"})
            continue
        art_id = stable_id(url, "")
        if art_id in seen_now:
            skipped.append({"url": url, "reason": "本次重复"})
            continue
        seen_now.add(art_id)
        if url in existing_urls or state.store.is_seen(art_id) or state.store.get_article(art_id):
            skipped.append({"url": url, "reason": "已在内容池"})
            continue
        article = Article(
            id=art_id,
            title=(item.title or "").strip() or url,
            url=url,
            source=(item.source or "").strip() or "external-search", source_kind="external",
            published_at=item.published_at,
            summary=(item.snippet or "").strip(),
        )
        enrich(article)  # 抓全文；失败回退 snippet/title（enrich 内部已保证不中断）
        fresh.append(article)
        imported.append({"id": art_id, "title": article.title, "url": url})

    if fresh:
        state.store.add_candidates(fresh)
    return {
        "imported": len(imported),
        "skipped": len(skipped),
        "imported_items": imported,
        "skipped_items": skipped,
    }


@router.post("/external/add-feed", response_model=SourceAddedOut)
def external_add_feed(req: AddFeedReq):
    """把 Feedsearch 找到的 feed 加入来源，复用 make_source/写来源逻辑，避免重复。"""
    try:
        source = make_source(req.url, req.name, req.max_results)
    except FeedDiscoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"来源解析失败：{e}")

    with edit_sources() as current:
        if any(item.get("url") == source["url"] for item in current):
            raise HTTPException(status_code=400, detail="这个来源已经存在")
        # 批量添加时保证最终名称唯一，来源规则按完整名称查找。
        names = {item.get("name") for item in current}
        base, suffix = source["name"], len(current) + 1
        while source["name"] in names:
            source["name"] = f"{base}-{suffix}"
            suffix += 1
        current.append(source)
    return {"source": source, "count": len(current)}
