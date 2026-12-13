"""编辑部工作流的运行管理：开始、人工拍板、重试、停止、查看。

一次运行 = 一篇文章走一遍状态图，LangGraph 的 thread_id 就是 run_id。
运行在后台线程里跑（模型调用要几十秒），工作台轮询 GET /workflow/runs/{id}。
运行状态存在 workflow_runs 表；每一步的完整状态存在 LangGraph 检查点里。

状态：
  running            正在跑
  waiting_duplicate  停在「重复确认」，等编辑选继续或不写了
  waiting_review     停在「人工审核」，等编辑通过或退回
  failed             某一步重试用完还失败，停在这一步；可以重试（从这一步的检查点接着跑）或停止
  interrupted        服务重启时正在跑，被打断；可以重试
  stopped            编辑手动停止
  dropped / rejected / approved / published   正常结束
"""
from __future__ import annotations

import contextvars
import logging
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from langgraph.types import Command

from .. import db as dbmod, faults, pricing, state as app_state
from ..logging_setup import run_id_var
from ..services.style import INHERIT, resolve_source_style
from ..draft_store import RevisionConflict, check_revision
from . import editorial_graph as eg, events

log = logging.getLogger("workflow")

ACTIVE = ("running",)
WAITING = ("waiting_duplicate", "waiting_review")
RETRYABLE = ("failed", "interrupted")
OPEN = ACTIVE + WAITING + RETRYABLE
_OPEN_MARKS = ",".join("?" for _ in OPEN)
# 与 JSON 草稿库一样，协调单个应用进程内的并发请求。不得在锁内调用模型、发布或跑图。
review_ownership_lock = threading.Lock()
FINAL = ("stopped", "dropped", "rejected", "approved", "published")
PUBLISH_PLATFORMS = ("website",)
PUBLISH_MODES = ("draft", "publish")

_graph = None
_graph_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None


class RunError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def graph():
    global _graph
    with _graph_lock:
        if _graph is None:
            _graph = eg.build_graph(dbmod.get_db().checkpointer())
        return _graph


def reset() -> None:
    """测试用：换库之后重建图和线程池。"""
    global _graph, _executor
    with _graph_lock:
        _graph = None
        if _executor is not None:
            _executor.shutdown(wait=True)
        _executor = None


def _sync() -> bool:
    return os.getenv("WORKFLOW_SYNC", "").strip().lower() in ("1", "on", "true", "yes")


def _submit(fn, *args) -> None:
    """后台跑；WORKFLOW_SYNC=1（测试）时当场跑完再返回。带上当前请求 ID。"""
    global _executor
    ctx = contextvars.copy_context()
    if _sync():
        ctx.run(fn, *args)
        return
    with _graph_lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=max(1, int(os.getenv("WORKFLOW_WORKERS", "2"))),
                                           thread_name_prefix="workflow")
    _executor.submit(ctx.run, fn, *args)


def _config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def _set(run_id: str, status: str, **summary_updates) -> None:
    db = dbmod.get_db()
    row = db.query_one("SELECT summary FROM workflow_runs WHERE run_id = ?", (run_id,))
    summary = dbmod.loads(row["summary"]) if row else {}
    summary.update(summary_updates)
    current = summary_updates.get("current_node")
    db.execute("UPDATE workflow_runs SET status = ?, updated_at = ?, summary = ?"
               + (", current_node = ?" if current is not None else "") + " WHERE run_id = ?",
               (status, dbmod.now_iso(), dbmod.dumps(summary), *([current] if current is not None else []), run_id))


def _claim(run_id: str, allowed: tuple[str, ...]) -> bool:
    """原子地把状态改成 running；不在允许的状态里就返回 False（两个人同时点也只有一个生效）。"""
    marks = ",".join("?" for _ in allowed)
    n = dbmod.get_db().execute(
        f"UPDATE workflow_runs SET status = 'running', updated_at = ? WHERE run_id = ? AND status IN ({marks})",
        (dbmod.now_iso(), run_id, *allowed))
    return n == 1


def _drive(run_id: str, payload) -> None:
    """跑到下一个停点：人工节点、出错、或结束。"""
    g = graph()
    cfg = _config(run_id)
    token = run_id_var.set(run_id)  # 这次运行里的模型调用和日志都记上 run_id
    try:
        if payload is None:
            # A checkpoint from an earlier graph can point at a retired pre-review step.
            # Resume from its completed validation without regenerating or signing off on the draft.
            snap = g.get_state(cfg)
            values = snap.values or {}
            if (not any(node in eg.NODE_LABELS for node in snap.next)
                    and values.get("checks") and values.get("draft_id")
                    and not values.get("review") and not values.get("outcome")):
                g.update_state(cfg, {"checks": values["checks"]}, as_node="validate")
        g.invoke(payload, cfg)
    except Exception as e:  # noqa: BLE001 — 任何一步失败都停在检查点，交给人
        snap = g.get_state(cfg)
        node = snap.next[0] if snap.next else ""
        message = getattr(e, "message", None) or str(e) or type(e).__name__
        en = getattr(e, "en", "") or ""
        if isinstance(e, eg.TransientError):
            n = eg.retry_policy().max_attempts
            message = f"一共试了 {n} 次仍失败：{message}"
            en = f"Failed after {n} attempts: {en or 'temporary failure'}"
        elif not isinstance(e, eg.StepFailed):
            log.exception("workflow step crashed", extra={"node": node})
            message = f"{type(e).__name__}: {message}"
            en = f"Unexpected error ({type(e).__name__})"
        events.emit(run_id, node or "workflow", "error", message, en=en)
        _set(run_id, "failed", current_node=node, error=message, error_en=en)
        return
    finally:
        run_id_var.reset(token)
    snap = g.get_state(cfg)
    if snap.next:
        node = snap.next[0]
        pending = _pending_interrupt(snap)
        status = "waiting_duplicate" if (pending or {}).get("type") == "duplicate" else "waiting_review"
        events.emit(run_id, node, "status", "等编辑处理",
                    en="Waiting for a reviewer" if node == "human_review" else "Waiting for an editor")
        _set(run_id, status, current_node=node, error="", error_en="", pending=pending,
             draft_id=(snap.values or {}).get("draft_id", ""))
        return
    values = snap.values or {}
    outcome = values.get("outcome")
    if not outcome:
        error = "流程缺少结束记录。请检查草稿，停止本次流程后重新处理。"
        error_en = "The checkpoint has no recorded outcome. Inspect the draft, then stop and restart this run."
        events.emit(run_id, "workflow", "error", error, en=error_en)
        _set(run_id, "failed", error=error, error_en=error_en, pending=None)
        return
    zh = {"published": "流程结束：已发布", "approved": "流程结束：审核通过",
          "rejected": "流程结束：退回", "dropped": "流程结束：判定重复，没有改写"}.get(outcome, f"流程结束：{outcome}")
    en = {"published": "Done: published", "approved": "Done: approved",
          "rejected": "Done: rejected", "dropped": "Done: skipped as duplicate"}.get(outcome, f"Done: {outcome}")
    events.emit(run_id, "workflow", "status", zh, en=en)
    _set(run_id, outcome, current_node="", error="", error_en="", pending=None, draft_id=values.get("draft_id", ""))


def _pending_interrupt(snap) -> dict | None:
    for task in snap.tasks or ():
        for it in getattr(task, "interrupts", ()) or ():
            return it.value if isinstance(it.value, dict) else {"value": it.value}
    return None


# ------------------------------------------------------------------ 对外
def start(article_id: str, *, user: str = "", publish_platform: str | None = None,
          publish_mode: str | None = None, use_style: bool = True, style_library=INHERIT,
          instruction=INHERIT, fault_spec: dict | None = None,
          output_language: str = "zh") -> dict:
    from ..services.articles import _article_status
    article = app_state.store.get_article(article_id)
    if not article:
        raise RunError("文章不存在", 404)
    if _article_status(article_id) != "saved":
        raise RunError("先在文章库确认这篇文章，再开始流程")
    if publish_platform and publish_platform not in PUBLISH_PLATFORMS:
        raise RunError(f"流程只支持发布到：{'、'.join(PUBLISH_PLATFORMS)}")
    if publish_mode and publish_mode not in PUBLISH_MODES:
        raise RunError("发布方式只能是 draft（存草稿）或 publish（直接发布）")
    db = dbmod.get_db()
    run_id = "run-" + uuid.uuid4().hex[:12]
    now = dbmod.now_iso()
    if output_language not in ("en", "zh"):
        raise RunError("稿子语言只能是 en 或 zh")
    options = {"output_language": output_language,
               "publish_platform": publish_platform or None, "publish_mode": publish_mode or None,
               **resolve_source_style(article, use_style=use_style, style_library=style_library, instruction=instruction)}
    spec = faults.clean_spec(fault_spec)
    with review_ownership_lock:
        busy = db.query_one(
            f"SELECT run_id FROM workflow_runs WHERE article_id = ? AND status IN ({_OPEN_MARKS})",
            (article_id, *OPEN))
        if busy:
            raise RunError(f"这篇文章已经有一个没走完的流程：{busy['run_id']}", 409)
        existing = eg._existing_draft(article_id)
        if existing and existing.get("status") != "draft":
            raise RunError("这篇来稿已经审核过，请到「审核发布」查看或修改已有稿件。", 409)
        summary = {"options": options, "faults": spec}
        if existing:
            summary["draft_id"] = existing["id"]
        db.execute("INSERT INTO workflow_runs (run_id, article_id, status, current_node, created_by, created_at, "
                   "updated_at, summary) VALUES (?, ?, 'running', 'load_article', ?, ?, ?, ?)",
                   (run_id, article_id, user, now, now, dbmod.dumps(summary)))
    if spec:
        faults.arm(run_id, spec)
    events.emit(run_id, "workflow", "start", "流程开始" + (f"（注入故障：{spec}）" if spec else ""), {"by": user},
                en=f"Run started by {user or 'local'}" + (f" (injected fault: {spec})" if spec else ""))
    _submit(_drive, run_id, {"run_id": run_id, "article_id": article_id, "options": options})
    return get(run_id)


def decide(run_id: str, decision: str, *, user: str = "", note: str = "", score: int | None = None,
           expected_revision: int | None = None) -> dict:
    row = _row(run_id)
    expect = {"waiting_duplicate": ("continue", "stop"), "waiting_review": ("approve", "reject")}.get(row["status"])
    if not expect:
        raise RunError("这个流程现在不在等人拍板", 409)
    if decision not in expect:
        raise RunError(f"现在只能选：{' / '.join(expect)}")
    answer = {"decision": decision, "by": user, "note": note, "score": score}
    if row["status"] == "waiting_review":
        summary = dbmod.loads(row.get("summary"))
        draft_id = (summary.get("pending") or {}).get("draft_id") or get(run_id).get("draft_id")
        draft = app_state.draft_store.get(draft_id)
        if not draft:
            raise RunError("草稿不存在", 404)
        try:
            check_revision(draft, expected_revision)
        except RevisionConflict as e:
            raise RunError(str(e), 409) from e
        # 旧客户端未发版本时也将本次确认绑定到接收请求时的内容。
        answer["expected_revision"] = int(draft.get("edit_count") or 0)
    if not _claim(run_id, (row["status"],)):
        raise RunError("别人刚处理过这个流程，刷新看看", 409)
    _submit(_drive, run_id, Command(resume=answer))
    result = get(run_id)
    if result["status"] == "waiting_review" and (result.get("pending") or {}).get("revision_conflict"):
        raise RunError(result["pending"]["question"], 409)
    return result


def retry(run_id: str, *, user: str = "") -> dict:
    row = _row(run_id)
    if row["status"] not in RETRYABLE:
        raise RunError("只有失败或被打断的流程能重试", 409)
    if not _claim(run_id, RETRYABLE):
        raise RunError("别人刚处理过这个流程，刷新看看", 409)
    events.emit(run_id, row["current_node"] or "workflow", "start", "从断点重试（前面做完的步骤不重做）", {"by": user},
                en="Retrying from the last checkpoint (finished steps are not re-run)")
    _submit(_drive, run_id, None)  # None = 从最后一个检查点接着跑
    return get(run_id)


def stop(run_id: str, *, user: str = "") -> dict:
    row = _row(run_id)
    if row["status"] not in RETRYABLE + WAITING:
        raise RunError("正在跑或已经结束的流程不能停止", 409)
    # 停止与重试、审核竞争同一条运行。不得把已由其他请求恢复的运行误标为停止。
    if not _claim(run_id, (row["status"],)):
        raise RunError("别人刚处理过这个流程，刷新看看", 409)
    events.emit(run_id, row["current_node"] or "workflow", "status", "编辑手动停止", {"by": user},
                en=f"Stopped by {user or 'local'}")
    _set(run_id, "stopped", pending=None, current_node="", error="", error_en="")
    return get(run_id)


def recover_on_startup() -> int:
    """服务启动时：上次还在跑的运行标成 interrupted（检查点还在，可以重试）。返回处理了几条。"""
    db = dbmod.get_db()
    rows = db.query("SELECT run_id, current_node FROM workflow_runs WHERE status = 'running'")
    for row in rows:
        events.emit(row["run_id"], row["current_node"] or "workflow", "error",
                    "服务重启，正在跑的流程被打断；点重试从断点继续",
                    en="Server restarted while this run was in progress; retry to resume from the checkpoint")
        _set(row["run_id"], "interrupted", error="服务重启时被打断", error_en="Interrupted by a server restart")
    return len(rows)


def _row(run_id: str) -> dict:
    row = dbmod.get_db().query_one("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,))
    if not row:
        raise RunError("流程不存在", 404)
    return row


def _public_row(row: dict) -> dict:
    summary = dbmod.loads(row.get("summary"))
    return {"run_id": row["run_id"], "article_id": row["article_id"], "status": row["status"],
            "current_node": row.get("current_node", ""),
            "current_label": eg.NODE_LABELS.get(row.get("current_node", ""), ""),
            "current_label_en": eg.NODE_LABELS_EN.get(row.get("current_node", ""), ""),
            "created_by": row.get("created_by", ""), "created_at": row["created_at"], "updated_at": row["updated_at"],
            "options": summary.get("options") or {}, "faults": summary.get("faults") or {},
            "error": summary.get("error", ""), "error_en": summary.get("error_en", ""), "pending": summary.get("pending"),
            "draft_id": summary.get("draft_id", "")}


def get(run_id: str) -> dict:
    out = _public_row(_row(run_id))
    values = graph().get_state(_config(run_id)).values or {}
    out["state"] = {k: values.get(k) for k in ("article", "duplicates", "style", "draft_id", "checks", "attention",
                                               "attention_en", "review", "publish",
                                               "outcome") if k in values}
    if values.get("draft_id"):
        out["draft_id"] = values["draft_id"]
    out["events"] = events.list_events(run_id)
    out["metrics"] = run_metrics(run_id, out["events"])
    return out


def run_metrics(run_id: str, evs: list[dict] | None = None) -> dict:
    """这次运行花了多少：模型调用次数、Token、模型耗时、估算费用、从开始到等审核用了多久、自动重试几次。"""
    calls = app_state.usage_store.for_run(run_id)
    tokens_in = sum(int((c.get("usage") or {}).get("prompt_tokens") or 0) for c in calls)
    tokens_out = sum(int((c.get("usage") or {}).get("completion_tokens") or 0) for c in calls)
    evs = evs if evs is not None else events.list_events(run_id)
    started = next((e["at"] for e in evs if e["kind"] == "start"), None)
    ready = next((e["at"] for e in evs if e["node"] == "human_review" and e["kind"] == "status"), None)
    return {
        "model_calls": len(calls),
        # 成功的改写调用次数：1 = 第一次就通过校验；2 = 被打回重做过一次
        "rewrite_calls": sum(1 for c in calls if c.get("type") == "rewrite" and c.get("ok")),
        "tokens_in": tokens_in, "tokens_out": tokens_out,
        "model_seconds": round(sum(int(c.get("latency_ms") or 0) for c in calls) / 1000, 1),
        "cost_usd": round(sum(pricing.estimate(c.get("usage")) for c in calls), 5),
        "seconds_to_review": _seconds_between(started, ready),
        "auto_retries": sum(1 for e in evs if e["kind"] == "retry"),
    }


def _seconds_between(a: str | None, b: str | None) -> float | None:
    if not (a and b):
        return None
    import datetime as dt
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    try:
        return (dt.datetime.strptime(b, fmt) - dt.datetime.strptime(a, fmt)).total_seconds()
    except ValueError:
        return None


def stats() -> dict:
    """工作台顶部的概览：各状态有几条、平均每篇多久到审核、花了多少钱、自动重试和转人工各几次。"""
    db = dbmod.get_db()
    by_status = {r["status"]: int(r["n"]) for r in db.query(
        "SELECT status, COUNT(*) AS n FROM workflow_runs GROUP BY status")}
    run_ids = [r["run_id"] for r in db.query("SELECT run_id FROM workflow_runs")]
    metrics = [run_metrics(rid) for rid in run_ids]
    to_review = [m["seconds_to_review"] for m in metrics if m["seconds_to_review"] is not None]
    drafted = [m for m in metrics if m["rewrite_calls"]]
    first_pass = sum(1 for m in drafted if m["rewrite_calls"] == 1)
    return {
        "runs": len(run_ids),
        "by_status": by_status,
        "waiting": by_status.get("waiting_review", 0) + by_status.get("waiting_duplicate", 0),
        "needs_attention": by_status.get("failed", 0) + by_status.get("interrupted", 0),
        "avg_seconds_to_review": round(sum(to_review) / len(to_review), 1) if to_review else None,
        "first_pass_rate": round(first_pass / len(drafted), 3) if drafted else None,
        "auto_retries": sum(m["auto_retries"] for m in metrics),
        "cost_usd": round(sum(m["cost_usd"] for m in metrics), 4),
        "tokens": sum(m["tokens_in"] + m["tokens_out"] for m in metrics),
        "price": pricing.prices(),
    }


def list_runs(limit: int = 50) -> list[dict]:
    rows = dbmod.get_db().query("SELECT * FROM workflow_runs ORDER BY updated_at DESC, run_id DESC LIMIT ?",
                                (max(1, min(int(limit), 200)),))
    return [_public_row(r) for r in rows]


def _desk_rows(rows: list[dict]) -> list[dict]:
    """队列与独立审批使用同一个归属判断，覆盖后台任务中断和旧检查点。"""
    items = [_public_row(row) for row in rows]
    latest = None
    for item in items:
        if item["status"] not in OPEN:
            continue
        draft_id = (item["pending"] or {}).get("draft_id") or item["draft_id"]
        if not draft_id:
            # 生成器写入草稿到流程写入检查点之间，也不能走独立审批。
            # 旧运行尚未保存 draft_id 时，与 generate 选择同一篇最新的草稿。
            if latest is None:
                latest = eg.latest_drafts()
            draft_id = latest.get(item["article_id"], {}).get("id", "")
        item["draft_id"] = draft_id
    return items


def desk_queue() -> list[dict]:
    """历史记录的条数限制不能隐藏未完成的稿件。"""
    rows = dbmod.get_db().query(
        f"SELECT * FROM workflow_runs WHERE status IN ({_OPEN_MARKS}) "
        "OR run_id IN (SELECT run_id FROM workflow_runs ORDER BY updated_at DESC, run_id DESC LIMIT 50) "
        "ORDER BY updated_at DESC, run_id DESC", OPEN)
    return _desk_rows(rows)


def pending_review_for(draft: dict) -> bool:
    if not draft.get("article_id"):
        return False
    rows = dbmod.get_db().query(
        f"SELECT * FROM workflow_runs WHERE article_id = ? AND status IN ({_OPEN_MARKS})",
        (draft["article_id"], *OPEN))
    return any(item["draft_id"] == draft["id"] for item in _desk_rows(rows))


def mermaid() -> str:
    return graph().get_graph().draw_mermaid()
