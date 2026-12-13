"""重写草稿库：独立保存、编辑、审核（通过/驳回）、评分备注、修订历史、发布。

线程安全（后台任务会并发创建草稿）、原子写（崩溃不留半截文件）。审核流程从
“草稿 / 通过 / 发布”扩展为更接近商业化的工作台：支持驳回原因、审核评分与备注、
每次编辑/审批/驳回都进修订历史，并记录编辑改动比例。
"""
from __future__ import annotations
import difflib
import hashlib
import threading
import time

from .storage import atomic_write_json, read_json

_MAX_HISTORY = 50


def _is_submitted(draft: dict) -> bool:
    """历史草稿没有 submitted_at 字段——它们来自"生成即送审"的旧流程，按已送审处理。"""
    if "submitted_at" not in draft:
        return True
    return bool(draft.get("submitted_at"))


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _draft_id(article_id: str, created_at: str) -> str:
    basis = f"{article_id}:{created_at}:{time.time_ns()}"
    return "draft-" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


def _excerpt(value: str | None, limit: int = 160) -> str:
    text = " ".join((value or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _change_ratio(before: str, after: str) -> float:
    """编辑改动比例：1 - 相似度。两边都空算 0（没改）。"""
    before, after = before or "", after or ""
    if not before and not after:
        return 0.0
    similarity = difflib.SequenceMatcher(None, before, after).ratio()
    return round(max(0.0, min(1.0, 1.0 - similarity)), 3)


class RevisionConflict(ValueError):
    """编辑或审批的内容版本已过期。"""


def check_revision(draft: dict, expected_revision: int | None) -> None:
    if expected_revision is not None and int(draft.get("edit_count") or 0) != expected_revision:
        raise RevisionConflict("草稿已被修改，请刷新并核对最新内容后再操作。")


class DraftStore:
    VALID_STATUSES = ("draft", "approved", "rejected", "published")

    def __init__(self, path: str):
        self.path = path
        self.drafts: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self):
        data = read_json(self.path, default=None)
        if data:
            self.drafts = data.get("drafts", {}) or {}

    def _save_locked(self):
        atomic_write_json(self.path, {"drafts": self.drafts})

    def list(self) -> list[dict]:
        with self._lock:
            items = []
            for draft in self.drafts.values():
                item = dict(draft)
                # 列表里去掉大字段，详情接口仍返回完整内容。
                item.pop("prompt_messages", None)
                item.pop("structured", None)
                item["submitted"] = _is_submitted(draft)
                items.append(item)
        return sorted(
            items,
            key=lambda draft: draft.get("updated_at") or draft.get("created_at") or "",
            reverse=True,
        )

    def stats(self) -> dict:
        counts = {"draft": 0, "approved": 0, "rejected": 0, "published": 0}
        unsubmitted = 0
        pending_review = 0
        with self._lock:
            for draft in self.drafts.values():
                status = draft.get("status", "draft")
                if status in counts:
                    counts[status] += 1
                if status == "draft":
                    if _is_submitted(draft):
                        pending_review += 1
                    else:
                        unsubmitted += 1
            total = len(self.drafts)
        # unsubmitted = 草稿箱里还没送审的；pending_review = 已送审待处理的。
        return {"count": total, **counts,
                "unsubmitted": unsubmitted, "pending_review": pending_review}

    def has_article_draft(self, article_id: str) -> bool:
        with self._lock:
            return any(draft.get("article_id") == article_id for draft in self.drafts.values())

    def create(self, article: dict, content: str, model: str, instruction: str,
               style_examples: list[dict], automation: dict | None = None,
               submitted: bool = True) -> dict:
        """新建草稿。

        submitted=False 表示"保存草稿"——留在草稿箱，不进审核队列；
        submitted=True 表示直接送审（自动生成的草稿默认送审，与旧行为一致）。
        """
        created_at = _now_iso()
        automation = automation or {}
        structured = automation.get("structured") or {}
        with self._lock:
            draft_id = _draft_id(article.get("id", ""), created_at)
            draft = {
                "id": draft_id,
                "article_id": article.get("id", ""),
                "source_title": article.get("title", ""),
                "source_url": article.get("url", ""),
                "source": article.get("source", ""),
                "title": structured.get("suggested_title") or article.get("title", ""),
                "content": content,
                "ai_summary": structured.get("ai_summary", ""),
                "image_prompt": structured.get("image_prompt", ""),
                "original_image_use_suggestion": structured.get("original_image_use_suggestion", ""),
                "editorial_review_notes": structured.get("editorial_review_notes", ""),
                "related_reference_articles": structured.get("related_reference_articles", ""),
                "duplicate_check": structured.get("duplicate_check", ""),
                "style_match_notes": structured.get("style_match_notes", ""),
                "fact_guardrail_notes": structured.get("fact_guardrail_notes", ""),
                "fact_map": structured.get("fact_map", ""),
                "style_analysis": structured.get("style_analysis", ""),
                "writing_plan": structured.get("writing_plan", ""),
                "self_check": structured.get("self_check", ""),
                "structured": structured,
                "status": "draft",
                "model": model,
                "instruction": instruction,
                "prompt_version": automation.get("prompt_version", ""),
                "prompt_messages": automation.get("prompt_messages", []),
                "structured_brief": automation.get("structured_brief"),
                "style_library": automation.get("style_library"),
                "style_status": automation.get("style_status", ""),
                "style_diagnostics": automation.get("style_diagnostics", {}),
                "quality": automation.get("quality", {}),
                "style_examples": style_examples,
                # 商业化审核字段
                "review_score": None,
                "review_note": "",
                "reject_reason": "",
                "edit_count": 0,
                "last_change_ratio": None,
                "revision_history": [],
                "created_at": created_at,
                "updated_at": created_at,
                "submitted_at": created_at if submitted else None,
                "approved_at": None,
                "rejected_at": None,
                "published_at": None,
                "publish": None,
            }
            self.drafts[draft_id] = draft
            self._save_locked()
            return dict(draft)

    def get(self, draft_id: str) -> dict | None:
        with self._lock:
            draft = self.drafts.get(draft_id)
            if not draft:
                return None
            item = dict(draft)
            item["submitted"] = _is_submitted(draft)
            return item

    def _append_history(self, draft: dict, entry: dict) -> None:
        history = draft.setdefault("revision_history", [])
        history.append(entry)
        if len(history) > _MAX_HISTORY:
            del history[: len(history) - _MAX_HISTORY]

    def update(self, draft_id: str, title: str | None = None,
               content: str | None = None, *, expected_revision: int | None = None) -> dict:
        with self._lock:
            draft = self._require(draft_id)
            check_revision(draft, expected_revision)
            if draft.get("status") == "published":
                raise ValueError("已发布草稿不能再编辑")
            old_title = draft.get("title", "") or ""
            old_content = draft.get("content", "") or ""
            new_title = old_title if title is None else title
            new_content = old_content if content is None else content
            if new_title == old_title and new_content == old_content:
                return dict(draft)
            ratio = _change_ratio(old_content, new_content)
            now = _now_iso()
            draft["edit_count"] = int(draft.get("edit_count") or 0) + 1
            draft["last_change_ratio"] = ratio
            self._append_history(draft, {
                "type": "edit",
                "at": now,
                "from_title": old_title,
                "to_title": new_title,
                "from_excerpt": _excerpt(old_content),
                "to_excerpt": _excerpt(new_content),
                "from_char_count": len(old_content),
                "to_char_count": len(new_content),
                "change_ratio": ratio,
            })
            draft["title"] = new_title
            draft["content"] = new_content
            # 编辑后回到待审核，原审批/驳回状态作废。
            draft["status"] = "draft"
            draft["approved_at"] = None
            draft["rejected_at"] = None
            # 旧评分和意见仍可从修订历史查看，不继承到新稿。
            draft["review_score"] = None
            draft["review_note"] = ""
            draft["reject_reason"] = ""
            draft["updated_at"] = now
            self._save_locked()
            return dict(draft)

    def review(self, draft_id: str, score: int | None = None, note: str = "") -> dict:
        """只记录审核评分/备注，不改变状态。"""
        with self._lock:
            draft = self._require(draft_id)
            now = _now_iso()
            if score is not None:
                draft["review_score"] = int(score)
            if note:
                draft["review_note"] = note
            draft["updated_at"] = now
            self._append_history(draft, {
                "type": "review",
                "at": now,
                "score": draft.get("review_score"),
                "note": note,
            })
            self._save_locked()
            return dict(draft)

    def approve(self, draft_id: str, score: int | None = None, note: str = "", *,
                expected_revision: int | None = None) -> dict:
        with self._lock:
            draft = self._require(draft_id)
            check_revision(draft, expected_revision)
            if draft.get("status") == "published":
                raise ValueError("已发布草稿不能重复审核")
            if not (draft.get("title") or "").strip() or not (draft.get("content") or "").strip():
                raise ValueError("标题和正文不能为空")
            now = _now_iso()
            if score is not None:
                draft["review_score"] = int(score)
            if note:
                draft["review_note"] = note
            draft["status"] = "approved"
            draft["approved_at"] = now
            draft["rejected_at"] = None
            draft["reject_reason"] = ""
            draft["updated_at"] = now
            self._append_history(draft, {
                "type": "approve",
                "at": now,
                "score": draft.get("review_score"),
                "note": note,
            })
            self._save_locked()
            return dict(draft)

    def reject(self, draft_id: str, reason: str = "", score: int | None = None, *,
               expected_revision: int | None = None) -> dict:
        with self._lock:
            draft = self._require(draft_id)
            check_revision(draft, expected_revision)
            if draft.get("status") == "published":
                raise ValueError("已发布草稿不能驳回")
            now = _now_iso()
            reason = (reason or "").strip()
            if score is not None:
                draft["review_score"] = int(score)
            if reason:
                draft["review_note"] = reason
            draft["status"] = "rejected"
            draft["reject_reason"] = reason
            draft["rejected_at"] = now
            draft["approved_at"] = None
            draft["updated_at"] = now
            self._append_history(draft, {
                "type": "reject",
                "at": now,
                "reason": reason,
                "score": draft.get("review_score"),
            })
            self._save_locked()
            return dict(draft)

    def submit(self, draft_id: str) -> dict:
        """送审：把草稿箱里的稿子推进审核队列。已送审的重复调用是幂等的。"""
        with self._lock:
            draft = self._require(draft_id)
            if draft.get("status") == "published":
                raise ValueError("已发布草稿不能再送审")
            if not draft.get("submitted_at"):
                now = _now_iso()
                draft["submitted_at"] = now
                draft["updated_at"] = now
                self._append_history(draft, {"type": "submit", "at": now})
                self._save_locked()
            item = dict(draft)
            item["submitted"] = True
            return item

    def publish(self, draft_id: str, publish_result: dict) -> dict:
        with self._lock:
            draft = self._require(draft_id)
            if draft.get("status") != "approved":
                raise ValueError("只有审核通过的草稿才能发布")
            now = _now_iso()
            draft["status"] = "published"
            draft["published_at"] = now
            draft["updated_at"] = now
            draft["publish"] = publish_result
            self._append_history(draft, {"type": "publish", "at": now})
            self._save_locked()
            return dict(draft)

    def record_publish(self, draft_id: str, entry: dict) -> dict:
        """记一次接口发布（不改审核状态）：追加到 published_to。"""
        with self._lock:
            draft = self._require(draft_id)
            now = _now_iso()
            item = dict(entry)
            item.setdefault("at", now)
            draft.setdefault("published_to", []).append(item)
            draft["updated_at"] = now
            self._append_history(draft, {"type": "publish_api", "at": now,
                                         "platform": item.get("platform", ""), "mode": item.get("mode", "")})
            self._save_locked()
            return dict(draft)

    def _require(self, draft_id: str) -> dict:
        draft = self.drafts.get(draft_id)
        if not draft:
            raise KeyError(draft_id)
        return draft
