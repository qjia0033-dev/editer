"""工作流节点事件：每一步开始、重试、出错、完成都记一行，工作台按时间线展示。"""
from __future__ import annotations

import logging

from .. import db as dbmod
from ..logging_setup import redact

log = logging.getLogger("workflow")


def emit(run_id: str, node: str, kind: str, message: str, detail: dict | None = None, *, en: str = "") -> None:
    """kind：start / attempt / retry / error / flag / decision / done / status。
    message 是中文，en 是英文（工作台按界面语言选一个显示）。写库失败只记日志，不影响流程。"""
    message = redact(message or "")[:500]
    en = redact(en or "")[:500]
    try:
        dbmod.get_db().execute(
            "INSERT INTO workflow_events (run_id, at, node, kind, message, message_en, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, dbmod.now_iso(), node, kind, message, en, dbmod.dumps(detail)))
    except Exception as e:  # noqa: BLE001
        log.warning("workflow event write failed: %s", type(e).__name__)
    log.info("workflow %s %s: %s", node, kind, message, extra={"run_id": run_id, "node": node, "kind": kind})


def list_events(run_id: str) -> list[dict]:
    rows = dbmod.get_db().query(
        "SELECT id, at, node, kind, message, message_en, detail FROM workflow_events WHERE run_id = ? ORDER BY id",
        (run_id,))
    for row in rows:
        row["detail"] = dbmod.loads(row["detail"])
    return rows
