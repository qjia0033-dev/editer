"""编辑修订日志：把「模型写的」和「人改成什么样」完整存下来。

草稿库保存供界面浏览的修订摘要；完整修订和审核意见追加到 JSONL。

隐私提醒：这个文件里是稿件全文。它跟 data/ 下其它数据一样不进版本库。
"""
from __future__ import annotations

import json
import os
import threading
import time

_lock = threading.Lock()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class EditLog:
    """只追加的修订日志。写失败绝不影响主流程——记数据不能拖累用户操作。"""

    def __init__(self, path: str):
        self.path = path

    def _append(self, row: dict) -> None:
        try:
            directory = os.path.dirname(self.path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with _lock, open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            # 落盘失败就算了：记录失败不回滚已经保存的正文。
            pass

    def record_edit(self, draft: dict, before_title: str, before_content: str,
                    after_title: str, after_content: str) -> None:
        """记录一次实际修改前后的标题与正文。"""
        if before_content.strip() == after_content.strip() and before_title == after_title:
            return
        self._append({
            "at": _now(), "kind": "edit", "source": "human_edit",
            "draft_id": draft.get("id", ""), "article_id": draft.get("article_id", ""),
            "model": draft.get("model", ""), "prompt_version": draft.get("prompt_version", ""),
            "before_title": before_title, "after_title": after_title,
            "before": before_content, "after": after_content,
            "before_chars": len(before_content), "after_chars": len(after_content),
        })

    def record_review(self, draft: dict, kind: str, score=None, note: str = "") -> None:
        """保留审稿决定、意见和当时的正文。"""
        self._append({
            "at": _now(), "kind": kind, "source": "human_review",
            "draft_id": draft.get("id", ""), "article_id": draft.get("article_id", ""),
            "model": draft.get("model", ""), "prompt_version": draft.get("prompt_version", ""),
            "score": score, "note": note,
            "revision": int(draft.get("edit_count") or 0),
            "title": draft.get("title", ""), "content": draft.get("content", ""),
        })
