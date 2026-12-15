"""草稿审核留痕、导出文件。"""
from __future__ import annotations
import csv
import json
import time
from fastapi import HTTPException

from .. import state
from .rewrite_parse import check_draft_numbers, published_date_words


def _get_draft_or_404(draft_id: str) -> dict:
    draft = state.draft_store.get(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="草稿不存在")
    return draft


def _publish_draft_export(draft: dict) -> dict:
    state.EXPORT_DIR.mkdir(exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    base = f"published-{draft['id']}-{ts}"
    json_path = state.EXPORT_DIR / f"{base}.json"
    csv_path = state.EXPORT_DIR / f"{base}.csv"
    payload = {
        "title": draft.get("title", ""),
        "content": draft.get("content", ""),
        "source_title": draft.get("source_title", ""),
        "source_url": draft.get("source_url", ""),
        "model": draft.get("model", ""),
        "approved_at": draft.get("approved_at"),
        "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(payload.keys()))
        writer.writeheader()
        writer.writerow(payload)
    return {
        "json": str(json_path),
        "csv": str(csv_path),
        "json_url": f"/exports/{json_path.name}",
        "csv_url": f"/exports/{csv_path.name}",
    }


def with_current_check(draft: dict) -> dict:
    """按本次返回的草稿核对数字，保留初稿检查记录。"""
    revision = int(draft.get("edit_count") or 0)
    article = state.store.get_article(draft["article_id"]) if draft.get("article_id") else None
    body = (article.get("full_text") or article.get("summary") or "").strip() if article else ""
    if not body:
        return {**draft, "current_check": {"available": False, "revision": revision}}
    source = (article.get("title") or "") + "\n" + body
    check = check_draft_numbers(source, draft.get("title") or "", draft.get("content") or "",
                                published_date_words(article.get("published_at")), evidence=True)
    return {**draft, "current_check": {"available": True, "revision": revision, **check}}
