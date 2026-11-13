"""文章读取、状态、筛选文本和旧重写迁移。"""
from __future__ import annotations
import re
from fastapi import HTTPException

from .. import state
from ..config import settings
from ..textutil import _has_cjk


def _migrate_existing_rewrites():
    articles = list(getattr(state.store, "articles", {}).values()) + list(getattr(state.store, "saved", {}).values())
    for article in articles:
        rewrite = article.get("rewrite")
        article_id = article.get("id", "")
        if not rewrite or not rewrite.get("content") or state.draft_store.has_article_draft(article_id):
            continue
        state.draft_store.create(
            article,
            rewrite["content"],
            rewrite.get("model", settings.rewrite_model),
            rewrite.get("instruction", ""),
            rewrite.get("style_examples", []),
        )


def _public_article(article: dict, status: str = "new") -> dict:
    item = dict(article)
    rewrite = item.pop("rewrite", None)
    item.pop("full_text", None)
    item.pop("chunks", None)
    item["status"] = status
    item["has_rewrite"] = bool(rewrite and rewrite.get("content")) or state.draft_store.has_article_draft(item.get("id", ""))
    return item


def _article_status(article_id: str) -> str:
    saved_ids = set(getattr(state.store, "saved", {}).keys())
    ignored_ids = set(getattr(state.store, "ignored", set()))
    if article_id in saved_ids:
        return "saved"
    if article_id in ignored_ids:
        return "ignored"
    return "new"


def _get_article_or_404(article_id: str) -> dict:
    article = state.store.get_article(article_id)
    if not article:
        raise HTTPException(status_code=404, detail="文章不存在")
    return article


def _has_rewrite(article_id: str, article: dict | None = None) -> bool:
    current = article or state.store.get_article(article_id) or {}
    rewrite = current.get("rewrite") or {}
    return bool(rewrite.get("content")) or state.draft_store.has_article_draft(article_id)


def _article_filter_text(article: dict) -> str:
    return " ".join([
        article.get("title", "") or "",
        article.get("summary", "") or "",
        article.get("full_text", "") or "",
    ]).lower()


def _literal_hits(text: str, terms: list[str]) -> list[str]:
    hits = []
    for term in terms:
        term_l = term.lower()
        if not term_l:
            continue
        if _has_cjk(term_l):
            if term_l in text:
                hits.append(term)
            continue
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term_l) + r"(?![A-Za-z0-9])"
        if re.search(pattern, text):
            hits.append(term)
    return hits


def _existing_article_urls() -> set[str]:
    urls: set[str] = set()
    for article in list(getattr(state.store, "articles", {}).values()) + list(getattr(state.store, "saved", {}).values()):
        url = article.get("url")
        if url:
            urls.add(url)
    return urls
