"""后台任务：各类任务的执行函数和注册。导入本模块即完成注册（只注册一次）。"""
from __future__ import annotations

from . import state
from .api_errors import ServiceError
from .schemas.rewrite import BatchRewriteReq, ComposeReq, RewriteReq
from .schemas.texttools import HumanizeReq
from .services.articles import _article_status, _has_rewrite
from .services.humanize import _perform_humanize
from .services.ingest import _perform_ingest
from .services.matrix import _job_matrix
from .services.rewrite import _perform_compose, _perform_single_rewrite, _rewrite_req_from_batch
from .source_health import friendly_error


# ----------------------------- 后台任务 -----------------------------
# 采集、重写、批量重写改为后台任务：有状态、有进度、有失败信息、有结果，可轮询。
# 任务内部复用上面的 _perform_ingest / _perform_single_rewrite，不破坏同步老接口。
def _job_ingest(payload: dict, ctx) -> dict:
    source_keys = list(payload.get("sources") or [])
    if not source_keys and payload.get("source"):
        source_keys = [payload["source"]]
    return _perform_ingest(source_keys, on_progress=ctx.progress)


def _job_rewrite(payload: dict, ctx) -> dict:
    req = RewriteReq(**payload)
    ctx.progress(0, 1, "重写中")
    result = _perform_single_rewrite(req)
    draft = result.get("draft") or {}
    rewrite = result.get("rewrite") or {}
    ctx.progress(1, 1, "完成")
    # 只回传校验摘要，不回传正文：正文已经在草稿库里，前端拿 draft_id 去取，
    # 免得任务库里存两份大文本。
    return {
        "article_id": result.get("article_id"),
        "draft_id": draft.get("id"),
        "title": draft.get("title"),
        "status": draft.get("status"),
        "fact_anchors": rewrite.get("fact_anchors") or [],
        "omitted_facts": rewrite.get("omitted_facts") or [],
        "strict_self_check": rewrite.get("strict_self_check") or {},
        "number_check": rewrite.get("number_check") or {},
        "length_note": (rewrite.get("structured") or {}).get("length_note", ""),
    }


def _job_rewrite_batch(payload: dict, ctx) -> dict:
    req = BatchRewriteReq(**payload)
    ids = req.article_ids or []
    total = len(ids)
    drafts, skipped, errors = [], [], []
    for index, article_id in enumerate(ids):
        ctx.progress(index, total, f"重写 {index + 1}/{total}")
        article = state.store.get_article(article_id)
        if not article:
            errors.append({"article_id": article_id, "error": "文章不存在"})
            continue
        if _article_status(article_id) != "saved":
            errors.append({"article_id": article_id, "error": "请先确认文章"})
            continue
        if req.skip_existing and _has_rewrite(article_id, article):
            skipped.append(article_id)
            continue
        try:
            result = _perform_single_rewrite(_rewrite_req_from_batch(req, article_id))
            draft = result.get("draft") or {}
            drafts.append({"draft_id": draft.get("id"), "title": draft.get("title"),
                           "article_id": article_id})
        except ServiceError as e:
            errors.append({"article_id": article_id, "error": str(e)})
    ctx.progress(total, total, "完成")
    return {
        "rewritten": len(drafts),
        "skipped": len(skipped),
        "failed": len(errors),
        "drafts": drafts,
        "skipped_ids": skipped,
        "errors": errors,
    }


def _job_compose(payload: dict, ctx) -> dict:
    req = ComposeReq(**payload)
    ctx.progress(0, 1, "创作中")
    result = _perform_compose(req)
    draft = result.get("draft") or {}
    ctx.progress(1, 1, "完成")
    return {
        "article_id": result.get("article_id"),
        "draft_id": draft.get("id"),
        "title": draft.get("title"),
        "status": draft.get("status"),
    }


def _job_humanize(payload: dict, ctx) -> dict:
    req = HumanizeReq(**payload)
    ctx.progress(0, 1, "准备中")
    return _perform_humanize(req, on_progress=lambda d, t, m: ctx.progress(d, t, m))


def _public_job(job: dict | None) -> dict | None:
    """对外任务视图：把采集结果里的来源错误转成友好文案。

    采用浅拷贝，不改动 job_manager 内存与已落盘的任务数据；同时兼容历史任务里
    可能残留的原始报错，保证任务列表/详情里不出现技术细节。
    """
    if not job:
        return job
    result = job.get("result")
    if isinstance(result, dict) and isinstance(result.get("sources"), list):
        job = dict(job)
        result = dict(result)
        result["sources"] = [
            {**src, "error": friendly_error(src.get("error"))}
            if isinstance(src, dict) and src.get("error") else src
            for src in result["sources"]
        ]
        job["result"] = result
    return job


# 注册顺序与原 main.py 一致；本模块只会被导入一次，所以每种任务只注册一次
state.job_manager.register("humanize", _job_humanize)
state.job_manager.register("matrix", _job_matrix)
state.job_manager.register("ingest", _job_ingest)
state.job_manager.register("rewrite", _job_rewrite)
state.job_manager.register("rewrite_batch", _job_rewrite_batch)
state.job_manager.register("compose", _job_compose)
