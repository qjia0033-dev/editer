"""编辑修订日志：把「模型写的」和「人改成什么样」完整存下来。

为什么单开一个文件
------------------
`draft_store.json` 是热路径——每次列草稿都要整个读进来。修订前后的全文动辄几千字，
塞进去会让它迅速膨胀到读不动。所以草稿库里仍然只留 160 字摘要（给 UI 显示历史用），
完整前后文写进这里的只追加 JSONL。两边职责分开，互不影响。

为什么值得存
------------
这是**唯一的对齐信号**。老师模型的输出只能教模型模仿那个模型的口味；
只有真人编辑把稿子改成什么样，才是"什么算好"的答案。
训练侧见 `train/build_dataset.py --human`。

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
            # 落盘失败就算了：这是给将来训练攒的数据，不值得让编辑的保存操作失败。
            pass

    def record_edit(self, draft: dict, before_title: str, before_content: str,
                    after_title: str, after_content: str) -> None:
        """人工编辑：模型写的 → 人改成什么样。训练价值最高的一类。"""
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
        """通过 / 驳回 / 评分：偏好信号。存正文以便将来做偏好对（DPO 之类）。"""
        self._append({
            "at": _now(), "kind": kind, "source": "human_review",
            "draft_id": draft.get("id", ""), "article_id": draft.get("article_id", ""),
            "model": draft.get("model", ""), "prompt_version": draft.get("prompt_version", ""),
            "score": score, "note": note,
            "content": draft.get("content", ""),
        })

    def stats(self) -> dict:
        """攒了多少数据、够不够训练——给设置页显示用。"""
        counts = {"edit": 0, "approve": 0, "reject": 0, "review": 0}
        chars = 0
        last = None
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    kind = row.get("kind", "")
                    if kind in counts:
                        counts[kind] += 1
                    chars += int(row.get("after_chars") or 0)
                    last = row.get("at") or last
        except FileNotFoundError:
            pass
        # 门槛不是拍脑袋：train/README.md 记录了 135 条配对训不出东西（学生只会复读），
        # 窄任务的经验值是 1000+ 配对，一次人工修订通常能拆出若干句子级配对。
        target = 300
        return {
            "edits": counts["edit"],
            "approvals": counts["approve"],
            "rejections": counts["reject"],
            "edited_chars": chars,
            "last_at": last,
            "retrain_target": target,
            "ready_pct": min(100, round(counts["edit"] / target * 100)) if target else 0,
        }
