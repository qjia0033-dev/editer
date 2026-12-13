"""文章列表、详情、粘贴、搜索、筛选、确认 / 忽略、采集。"""
from __future__ import annotations
import time
from fastapi import HTTPException

from .. import state
from ..api_errors import ServiceError
from ..fetch import _chunk
from ..matcher import match, match_deferred
from ..models import Article, stable_id
from ..schemas.articles import ConfirmReq, FilterReq, IdsReq, IngestReq, PasteArticleReq, SearchReq
from ..services.articles import (_article_filter_text, _article_status, _get_article_or_404, _literal_hits, _public_article)
from ..services.ingest import _perform_ingest, flag_possible_duplicates
from ..textutil import _has_cjk, _short_text, _split_terms
from ..schemas.articles import ArticleDetailOut, ArticleListOut, ConfirmOut, FilterOut, IgnoreOut, IngestOut, PasteArticleOut, SearchOut
from .base import ContractRouter

router = ContractRouter(tags=["articles"])


@router.get("/articles", response_model=ArticleListOut)
def articles():
    """返回已采集文章，供前端直接展示。"""
    if not hasattr(state.store, "articles"):
        return {"count": 0, "articles": [], "saved_count": 0, "ignored_count": 0}

    saved_ids = set(getattr(state.store, "saved", {}).keys())
    ignored_ids = set(getattr(state.store, "ignored", set()))
    items = []
    for article in state.store.articles.values():
        aid = article.get("id", "")
        status = "saved" if aid in saved_ids else "ignored" if aid in ignored_ids else "new"
        items.append(_public_article(article, status))

    items.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    return {
        "count": len(items),
        "articles": items,
        "saved_count": len(saved_ids),
        "ignored_count": len(ignored_ids),
    }


@router.get("/articles/{article_id}", response_model=ArticleDetailOut)
def article_detail(article_id: str):
    """返回单篇文章详情，包括正文和已保存的重写结果。"""
    article = _get_article_or_404(article_id)
    result = _public_article(article, _article_status(article_id))
    result["full_text"] = article.get("full_text") or article.get("summary") or ""
    result["rewrite"] = article.get("rewrite")
    return result


@router.post("/articles/paste", response_model=PasteArticleOut)
def paste_article(req: PasteArticleReq):
    """粘贴正文建成真实文章：入池 + 直接标记已确认，之后走标准改写管线。

    ID 由内容哈希派生：同一篇内容重复粘贴幂等返回已有文章，不会刷池。
    """
    text = (req.text or "").strip()
    if len(text) < 40:
        raise HTTPException(status_code=400, detail="正文太短，请粘贴完整文章内容（至少 40 字）")
    title = (req.title or "").strip() or _short_text(text, 40)
    url = (req.url or "").strip()
    art_id = stable_id(url, f"paste:{title}:{text[:4000]}")

    existing = state.store.get_article(art_id)
    if existing:
        state.store.save_article(art_id)
        return {"article": _public_article(existing, _article_status(art_id)), "existed": True}

    article = Article(
        id=art_id,
        title=title,
        url=url,
        source="粘贴导入", source_kind="paste",
        published_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        summary=_short_text(text, 300),
        full_text=text,
        chunks=_chunk(text, 800, 100),
    )
    flag_possible_duplicates([article])
    state.store.add_candidates([article])
    state.store.save_article(art_id)
    saved = state.store.get_article(art_id) or article.to_dict()
    return {"article": _public_article(saved, "saved"), "existed": False}


@router.post("/ingest", response_model=IngestOut)
def ingest(req: IngestReq | None = None):
    """从所选 RSS 源采集 → 抓全文+分块 → 入候选池（同步接口，保持原行为）。"""
    source_keys = req.resolved_keys() if req else []
    try:
        return _perform_ingest(source_keys)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/search", response_model=SearchOut)
def search(req: SearchReq):
    """关键词 → 排序候选列表。"""
    cands = match(state.store, req.keywords, req.top_n, req.min_score)
    return {"count": len(cands), "candidates": [c.to_dict() for c in cands]}


@router.post("/filter", response_model=FilterOut)
def filter_articles(req: FilterReq):
    """文章池筛选：主题召回后按来源、状态、排除词和重写状态收窄。"""
    query_terms = _split_terms(req.query)
    exclude_terms = [term.lower() for term in req.exclude_keywords if term.strip()]
    source = (req.source or "").strip()
    top_n = max(1, min(req.top_n, 100))

    has_cjk_query = any(_has_cjk(term) for term in query_terms)
    matched = None  # 主题召回的检索日志等筛完再写：final 记的是真正返回的文章
    if query_terms and not has_cjk_query:
        matched = match_deferred(state.store, query_terms, top_n * 3, req.min_score, endpoint="/filter")
        raw_items = [candidate.to_dict() for candidate in matched.candidates]
    else:
        raw_items = sorted([
            _public_article(article, _article_status(article.get("id", "")))
            for article in getattr(state.store, "articles", {}).values()
        ], key=lambda item: item.get("published_at") or "", reverse=True)

    if query_terms:
        seen_ids = {item.get("id") for item in raw_items}
        literal_items = []
        for article in getattr(state.store, "articles", {}).values():
            article_id = article.get("id", "")
            if article_id in seen_ids:
                continue
            text = _article_filter_text(article)
            hits = _literal_hits(text, query_terms)
            if not hits:
                continue
            public = _public_article(article, _article_status(article_id))
            public["score"] = max(float(public.get("score") or 0), 0.0)
            public["matched_keywords"] = hits
            public["matched_snippet"] = _short_text(text, 220)
            literal_items.append(public)
        literal_items.sort(key=lambda item: item.get("published_at") or "", reverse=True)
        raw_items.extend(literal_items)

    recalled_ids = {c.article.id for c in matched.candidates} if matched else set()
    dropped = {"source": 0, "only_new": 0, "hide_rewritten": 0, "no_literal_hit": 0, "excluded": 0}
    results = []
    for item in raw_items:
        article_id = item.get("id", "")
        article = state.store.get_article(article_id) or item
        status = _article_status(article_id)
        public = _public_article(article, status)

        for key in ("score", "matched_keywords", "matched_snippet", "is_duplicate"):
            if key in item:
                public[key] = item[key]

        if source and public.get("source") != source:
            dropped["source"] += 1
            continue
        if req.only_new and status != "new":
            dropped["only_new"] += 1
            continue
        if req.hide_rewritten and public.get("has_rewrite"):
            dropped["hide_rewritten"] += 1
            continue

        filter_text = _article_filter_text(article)
        literal_hits = _literal_hits(filter_text, query_terms)
        if query_terms and not literal_hits:
            dropped["no_literal_hit"] += 1
            continue
        excluded = [term for term in exclude_terms if term in filter_text]
        if excluded:
            dropped["excluded"] += 1
            continue

        public["matched_keywords"] = sorted(set((public.get("matched_keywords") or []) + literal_hits))
        public["filter_reason"] = (
            f"匹配主题：{' / '.join(query_terms)}" if query_terms else "最新更新"
        )
        results.append(public)
        if len(results) >= top_n:
            break

    if matched is not None:
        final_ids = [item.get("id", "") for item in results]
        # 召回阶段（阈值过滤后）的分数改名留着；final_scores 换成真正返回的那几篇
        matched.extra["recall_threshold_scores"] = matched.extra.pop("threshold_scores", [])
        matched.extra["recall_final_scores"] = matched.extra.pop("final_scores", [])
        post_filter = {
            "recalled": len(matched.candidates),
            "returned_from_recall": sum(1 for i in final_ids if i in recalled_ids),
            "added_by_literal_match": sum(1 for i in final_ids if i not in recalled_ids),
            "dropped": {k: v for k, v in dropped.items() if v},
        }
        matched.commit(final_ids, {"final_scores": [round(float(i.get("score") or 0), 6) for i in results],
                                   "post_filter": post_filter})

    return {
        "count": len(results),
        "candidates": results,
        "filters": {
            "query": req.query,
            "exclude_keywords": exclude_terms,
            "source": source,
            "only_new": req.only_new,
            "hide_rewritten": req.hide_rewritten,
            "top_n": top_n,
        },
    }


@router.post("/confirm", response_model=ConfirmOut)
def confirm(req: ConfirmReq):
    """确认选题：存入 saved、回流画像。发布导出只走重写稿审核流程。"""
    if req.export:
        raise HTTPException(status_code=400, detail="确认选题不能导出，请先重写并审核发布")

    saved = []
    for aid in req.article_ids:
        art = state.store.get_article(aid)
        state.store.save_article(aid)
        if art:
            saved.append(art)
    result = {"confirmed": len(saved)}
    if req.rewrite:
        result["rewrite"] = "请使用 /rewrite 生成独立重写稿"
    return result


@router.post("/ignore", response_model=IgnoreOut)
def ignore(req: IdsReq):
    """负反馈：标记忽略，后续不再推荐。"""
    for aid in req.article_ids:
        state.store.ignore_article(aid)
    return {"ignored": len(req.article_ids)}
