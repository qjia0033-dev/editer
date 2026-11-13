"""重写、批量重写、合写、选题简报。"""
from __future__ import annotations
from fastapi import HTTPException

from .. import state
from ..api_errors import ServiceError
from ..schemas.rewrite import BatchRewriteReq, ComposeReq, RewriteReq
from ..services.articles import _article_status, _get_article_or_404, _has_rewrite
from ..services.rewrite import (_build_brief_summary, _perform_compose, _perform_single_rewrite, _plan_context, _rewrite_req_from_batch)
from ..services.style import _brand_voice_preview, _resolve_brand_voice, _resolve_style
from ..style_store import summarize_profile
from ..schemas.rewrite import RewriteBatchOut, RewriteBriefOut, RewriteOut
from .base import ContractRouter

router = ContractRouter(tags=["rewrite"])


@router.post("/rewrite/brief", response_model=RewriteBriefOut)
def rewrite_brief(req: RewriteReq):
    """返回真实发送给后端的草稿要求摘要 + 本次风格匹配预览，用于前端实时预览。

    自动识别（输出类型 + 语气库）在这里就完成，并与真正生成时共用同一套
    _plan_context，所以前端预览到的 format/tone 就是生成时实际采用的。
    """
    structured = req.structured.model_dump() if req.structured else None
    article = state.store.get_article(req.article_id)
    source_text = ""
    if article:
        source_text = article.get("full_text") or article.get("summary") or article.get("title") or ""
    lang = "en" if str((structured or {}).get("output_language", "zh")).lower() == "en" else "zh"
    brand_voice = _resolve_brand_voice(req.use_style, req.style_library, lang)
    plan_ctx = _plan_context(structured, article, brand_voice)
    effective = plan_ctx["effective"]
    style_ctx = _resolve_style(
        source_text, req.use_style, req.style_top_k, req.style_library, req.style_min_score)
    profile = style_ctx["profile"]
    profile_summary = summarize_profile(profile, plan_ctx["lang"])
    brand_voice_preview = _brand_voice_preview(
        brand_voice, plan_ctx["tone_profile"], style_ctx["confidence"], plan_ctx["lang"])
    return {
        "summary": _build_brief_summary(
            effective, req.style_library, req.style_top_k,
            req.use_style, style_ctx["status"], req.style_min_score,
            style_ctx["confidence"], profile_summary, plan_ctx),
        # structured 返回“补全后”的具体值，前端据此展示已识别的输出类型/语气。
        "structured": effective,
        # auto_plan：自动识别的完整结果，前端只读卡片直接用。
        "auto_plan": {
            "detected_format": plan_ctx["plan"]["detected_format"],
            "detected_format_id": plan_ctx["plan"]["detected_format_id"],
            "recommended_tone": plan_ctx["plan"]["recommended_tone"],
            "recommended_tone_id": plan_ctx["plan"]["recommended_tone_id"],
            "recommended_length": plan_ctx["plan"]["recommended_length"],
            "recommended_audience": plan_ctx["plan"]["recommended_audience"],
            "recommended_angle": plan_ctx["plan"]["recommended_angle"],
            "reason": plan_ctx["plan"]["reason"],
            "confidence": plan_ctx["plan"]["confidence"],
            "format_auto": plan_ctx["format_auto"],
            "tone_auto": plan_ctx["tone_auto"],
        },
        # 语气库：本次最终采用的语气画像 + 来源 + 理由，前端右侧可见。
        "tone_profile": plan_ctx["tone_profile"],
        "tone_id": plan_ctx["tone_profile"].get("id", ""),
        "tone_source": plan_ctx["tone_source"],
        "tone_reason": plan_ctx["tone_reason"],
        "style_library": req.style_library,
        "style_top_k": req.style_top_k,
        "use_style": req.use_style,
        "style_status": style_ctx["status"],
        "style_confidence": style_ctx["confidence"],
        "style_profile": profile,
        "style_profile_summary": profile_summary,
        "style_diagnostics": style_ctx["diagnostics"],
        "brand_voice_preview": brand_voice_preview,
    }


@router.post("/compose", response_model=RewriteOut)
def compose(req: ComposeReq):
    """独立 AI 写作（同步接口）。前端一般走 /jobs/compose。"""
    try:
        return _perform_compose(req)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/rewrite", response_model=RewriteOut)
def rewrite(req: RewriteReq):
    """对已确认文章进行重写，并保存重写结果（同步接口，保持原行为）。"""
    try:
        return _perform_single_rewrite(req)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/rewrite/batch", response_model=RewriteBatchOut)
def rewrite_batch(req: BatchRewriteReq):
    if not req.article_ids:
        raise HTTPException(status_code=400, detail="请选择要重写的文章")

    drafts = []
    skipped = []
    for article_id in req.article_ids:
        article = _get_article_or_404(article_id)
        if _article_status(article_id) != "saved":
            raise HTTPException(status_code=400, detail=f"请先确认文章：{article.get('title', article_id)}")
        if _has_rewrite(article_id, article):
            skipped.append(article_id)
            continue
        try:
            result = _perform_single_rewrite(_rewrite_req_from_batch(req, article_id))
        except ServiceError as e:
            raise HTTPException(status_code=e.status_code, detail=str(e))
        drafts.append(result["draft"])

    return {"rewritten": len(drafts), "skipped": len(skipped), "drafts": drafts, "skipped_ids": skipped}
