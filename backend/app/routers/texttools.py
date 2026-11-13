"""检测、翻译、自研检测、自然度、检测模型、润色、去 AI 味。"""
from __future__ import annotations
import re
import time
from fastapi import HTTPException

from .. import self_detector as detect_engine, state
from ..api_errors import ServiceError
from ..config import settings
from ..errors import RewriteValidationError
from ..fetch import _chunk
from ..models import Article, stable_id
from ..schemas.texttools import (HumanCheckReq, HumanizeReq, HumanizeSaveReq, PolishReq, SelfDetectReq, TranslateReq)
from ..services.check import _run_model_check
from ..services.humanize import _perform_humanize, _run_polish
from ..services.quality import _fact_anchor_warnings, _naturalness_signals
from ..services.selfdetect import _self_detector_result
from ..services.style import _voice_fit_for_text
from ..services.translate import _run_translate, _text_lang_code
from ..textutil import _short_text
from ..schemas.texttools import DetectorScanOut, DetectorStatusOut, HumanCheckOut, HumanizeOut, HumanizeSaveOut, NaturalnessOut, PolishOut, SelfDetectOut, TranslateOut
from .base import ContractRouter

router = ContractRouter(tags=["texttools"])


@router.post("/check", response_model=HumanCheckOut)
def human_check(req: HumanCheckReq):
    """独立人话检测：写作模型给出自然度、AI 腔风险与逐句改写建议。

    声音贴合度复用 style_store 的真实向量检索；响应带 disclaimer，
    明确这是模型的编辑评估，不是第三方 AI 检测器分数。
    """
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if len(text) < 20:
        raise HTTPException(status_code=400, detail=(
            "文本太短，请粘贴至少 20 字再检测" if lang == "zh"
            else "Text too short — paste at least 20 characters"))
    try:
        parsed = _run_model_check(text, lang)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    except RewriteValidationError as e:
        raise HTTPException(status_code=502, detail=str(e))

    voice = _voice_fit_for_text(text, lang, req.voice_id or None)

    return {
        "model": settings.rewrite_model,
        "lang": lang,
        "naturalness": {
            "score": parsed["naturalness_score"],
            "verdict": parsed["naturalness_verdict"],
        },
        "ai_risk": {
            "level": parsed["ai_risk_level"],
            "reason": parsed["ai_risk_reason"],
        },
        "issues": parsed["issues"],
        "suggestions": parsed["suggestions"],
        "overall_comment": parsed["overall_comment"],
        "voice": voice,
        "char_count": len(re.sub(r"\s", "", text)),
        # 附带本地启发式信号，前端可做改写前后的机器化对比（零成本）
        "local_signals": _naturalness_signals(text, lang),
        "disclaimer": (
            f"以上是写作模型（{settings.rewrite_model}）的编辑评估，不是第三方 AI 检测器的结果。"
            if lang == "zh" else
            f"This is an editorial assessment by the writing model ({settings.rewrite_model}), "
            "not a third-party AI detector score."),
    }


@router.post("/translate", response_model=TranslateOut)
def translate(req: TranslateReq):
    """逐句翻译器：打散 AI 句式的可选增强档。往返模式最能打散原句式。"""
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 20:
        raise HTTPException(status_code=400, detail="文本太短，请粘贴至少 20 字")
    if not settings.rewrite_api_key:
        raise HTTPException(status_code=400, detail="写作模型还没配置，请先在“设置”里连接模型")
    direction = req.direction if req.direction in {"zh2en", "en2zh", "roundtrip"} else "roundtrip"
    try:
        out = _run_translate(text, direction, req.keep_terms)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))

    lang = _text_lang_code(text)
    warnings = _fact_anchor_warnings(text, out["result_text"], lang)
    return {
        "model": settings.rewrite_model,
        **out,
        "fact_warnings": warnings,
        "char_count_before": len(re.sub(r"\s", "", text)),
        "char_count_after": len(re.sub(r"\s", "", out["result_text"])),
        "disclaimer": (
            "逐句翻译会打散句式、增加“突发性”，但不承诺过任何检测器；"
            "翻译腔需要再顺一遍，事实数字请人工核对。"),
    }


@router.post("/self-detector/scan", response_model=SelfDetectOut)
def self_detector_scan(req: SelfDetectReq):
    """自研检测：本地规则引擎（九维）+ 可选的编辑模型建议层。

    规则层不依赖任何外部服务，因此没配模型也能返回完整检测结果。
    """
    text = (req.text or "").strip()
    requested = str(req.lang or "auto").lower()
    if requested in ("zh", "en"):
        lang = requested
    else:
        lang = "zh" if detect_engine.is_cjk_text(text) else "en"
    if len(re.sub(r"\s", "", text)) < 20:
        raise HTTPException(status_code=400, detail=(
            "文本太短，请粘贴至少 20 字再检测" if lang == "zh"
            else "Text too short — paste at least 20 characters"))
    try:
        return _self_detector_result(text, lang, req.voice_id or None, use_model=req.use_model)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/naturalness", response_model=NaturalnessOut)
def naturalness(req: HumanCheckReq):
    """本地启发式自然度信号（秒级、零依赖）。用于改写前后即时对比，非 AI 检测器。"""
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 10:
        raise HTTPException(status_code=400, detail="文本太短")
    sig = _naturalness_signals(text, lang)
    sig["lang"] = lang
    sig["disclaimer"] = ("本地启发式信号，用来对比改写前后的变化；不是 AI 检测器分数。"
                         if lang == "zh" else
                         "Local heuristic signals for before/after comparison — not an AI-detector score.")
    return sig


@router.get("/detector/status", response_model=DetectorStatusOut)
def detector_status():
    """本地零样本检测器（Fast-DetectGPT）是否可用。前端据此决定显示与否。"""
    from .. import detector
    return {"ready": detector.is_ready()}


@router.post("/detector/scan", response_model=DetectorScanOut)
def detector_scan(req: HumanCheckReq):
    """本地零样本 AI 检测（Fast-DetectGPT analytic）。可用则返回分数，不可用则降级说明。"""
    from .. import detector
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 20:
        raise HTTPException(status_code=400, detail="文本太短，请粘贴至少 20 字")
    try:
        result = detector.detect(text, lang)
    except detector.DetectorUnavailable as e:
        return {"available": False, "reason": str(e),
                "disclaimer": "本地检测器不可用（缺依赖或模型未就绪），可先用启发式自然度与逐句检测。"}
    result["available"] = True
    result["lang"] = lang
    # 实测：英文区分度好（AI 腔~87% vs 人写~1%）；中文用小参考模型分布不匹配，不可靠。
    result["reliable"] = (lang == "en")
    result["disclaimer"] = (
        "⚠ 本地检测器对中文不可靠（参考模型与生成模型分布不匹配），这个分数别当真；"
        "中文请以启发式自然度信号 + 逐句检测为准。"
        if lang == "zh" else
        "Local zero-shot detection (Fast-DetectGPT). Reliable on English; reference only.")
    return result


@router.post("/polish", response_model=PolishOut)
def polish(req: PolishReq):
    """顺句：翻译后的收尾档，只修时态/语病/翻译腔，保留打散后的句式节奏。"""
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 20:
        raise HTTPException(status_code=400, detail="文本太短，请粘贴至少 20 字")
    if not settings.rewrite_api_key:
        raise HTTPException(status_code=400, detail="写作模型还没配置，请先在“设置”里连接模型")
    try:
        result = _run_polish(text, lang)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    return {
        "model": settings.rewrite_model,
        "lang": lang,
        "polished_text": result,
        "fact_warnings": _fact_anchor_warnings(text, result, lang),
        "char_count_before": len(re.sub(r"\s", "", text)),
        "char_count_after": len(re.sub(r"\s", "", result)),
        "disclaimer": "只修了时态语病与翻译腔，句式节奏保持不变；事实请人工核对。",
    }


@router.post("/humanize", response_model=HumanizeOut)
def humanize(req: HumanizeReq):
    """人话改写管线（同步接口）。整条管线要串 4-5 次模型调用，很慢；
    前端默认走 /jobs/humanize 后台任务版，避免长连接被浏览器或代理掐断。"""
    try:
        return _perform_humanize(req, on_progress=None)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/humanize/save", response_model=HumanizeSaveOut)
def humanize_save(req: HumanizeSaveReq):
    """把工作台的稿子存为草稿。

    submit=False 存进草稿箱，submit=True 直接送审。原文一并入池，保证稿子
    永远能追回它是从哪段素材改出来的。
    """
    original = (req.original or "").strip()
    rewritten = (req.rewritten or "").strip()
    if not rewritten:
        raise HTTPException(status_code=400, detail="改写稿不能为空")
    if not original:
        original = rewritten
    title = (req.title or "").strip() or _short_text(rewritten, 40)

    article = None
    if req.article_id:
        article = state.store.get_article(req.article_id)
    if article is None:
        art = Article(
            id=stable_id("", f"workbench:{title}:{time.time_ns()}"),
            title=title,
            url="",
            source="写作工作台",
            published_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            summary=_short_text(original, 300),
            full_text=original,
            chunks=_chunk(original, 800, 100),
        )
        state.store.add_candidates([art])
        state.store.save_article(art.id)
        article = art.to_dict()

    scan = detect_engine.scan(rewritten)
    draft = state.draft_store.create(
        article,
        rewritten,
        settings.rewrite_model,
        req.note or "写作工作台：保留事实锚点的人话改写",
        [],
        submitted=bool(req.submit),
        automation={
            "prompt_version": "workbench-v1",
            "structured": {"suggested_title": title},
            "quality": {
                "style_confidence": 0.0,
                "style_status": "disabled",
                "estimated_char_count": len(re.sub(r"\s", "", rewritten)),
                "estimated_word_count": len(rewritten.split()),
                # 自研检测的规则层分数，零成本、可复核，直接存进草稿供审核页参考
                "self_detect_score": scan["ai_pattern_score"],
                "self_detect_risk": scan["risk_level"],
                "self_detect_hits": scan["rule_hits"],
                "fact_map_present": False,
                "self_check_present": False,
                "fact_guardrail_present": False,
                "fact_check_present": False,
            },
        },
    )
    return {"article_id": article.get("id", ""), "draft": draft,
            "submitted": bool(req.submit)}
