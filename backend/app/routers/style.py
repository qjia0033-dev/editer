"""风格库、语气预设、品牌声音。"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import HTTPException

from .. import auto_plan, brand_voice as brand_voice_mod, state
from ..api_errors import ServiceError
from ..models import Article
from ..schemas.sources import SourceReq
from ..schemas.style import BmiSourcesOut, BrandVoiceTestReq
from ..services.style import _CONFIDENCE_TARGET, _best_gate, _gate_score, _style_available, _style_confidence
from ..source_discovery import make_source
from ..style_store import summarize_profile
from ..textutil import _short_text
from ..schemas.style import BrandVoiceDetailOut, BrandVoiceTestOut, BrandVoicesOut, StyleDocumentOut, StyleDocumentsOut, StyleIngestOut, StyleLibrariesOut, StyleLibraryOut, StyleStatsOut, TonePresetsOut
from .base import ContractRouter

router = ContractRouter(tags=["style"])


_BMI_SOURCES = Path(__file__).resolve().parents[1] / "resources" / "bmi-style-sources.json"


@router.get("/style/bmi-sources", response_model=BmiSourcesOut)
def bmi_sources():
    """与应用一同发布的原刊索引，独立于已导入的全文范文。"""
    return {"items": json.loads(_BMI_SOURCES.read_text(encoding="utf-8"))}


@router.get("/style", response_model=StyleStatsOut)
def style_status():
    return state.style_store.stats()


@router.get("/style/documents", response_model=StyleDocumentsOut)
def style_documents():
    stats = state.style_store.stats()
    items = state.style_store.list_documents()
    return {"items": items, **stats}


@router.get("/style/libraries", response_model=StyleLibrariesOut)
def style_libraries():
    stats = state.style_store.stats()
    libraries = state.style_store.list_libraries()
    return {"libraries": libraries, "library_count": len(libraries), **stats}


@router.get("/style/libraries/{library_name}", response_model=StyleLibraryOut)
def style_library(library_name: str):
    docs = state.style_store.list_library_documents(library_name)
    if not docs:
        raise HTTPException(status_code=404, detail="品牌声音不存在")
    profile = state.style_store.get_style_profile(library_name)
    return {
        "name": library_name,
        "documents": len(docs),
        "chunks": sum(int(doc.get("chunks") or 0) for doc in docs),
        "profile": profile,
        "profile_summary": summarize_profile(profile),
        "items": docs,
    }


@router.get("/style/documents/{document_id}", response_model=StyleDocumentOut)
def style_document(document_id: str):
    doc = state.style_store.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="风格样本不存在")
    return doc


@router.post("/style/ingest", response_model=StyleIngestOut)
def ingest_style(req: SourceReq):
    """导入风格样本。RSS/Atom 会批量导入；普通网页会按单篇导入。"""
    name = (req.name or "").strip() or "style-source"
    if name == brand_voice_mod._ALL_ID:
        raise HTTPException(status_code=400, detail="请换一个库名，__all__ 代表全部风格库")
    try:
        source = make_source(req.url, name, req.max_results)
    except Exception as feed_error:
        source = {"name": name, "url": req.url, "max_results": 1}
        existing = None
        for article in list(getattr(state.store, "articles", {}).values()) + list(getattr(state.store, "saved", {}).values()):
            if article.get("url") == req.url:
                existing = article
                break
        if existing:
            article = Article(**{k: existing.get(k) for k in
                                 ("id", "title", "url", "source", "published_at",
                                  "summary", "full_text", "chunks")})
            article.source = name
            imported = state.style_store.add_articles([article])
            mode = "existing_article"
        else:
            try:
                imported = state.style_store.import_page(req.url, name)
                mode = "page"
            except ServiceError:
                raise
            except Exception as page_error:
                raise HTTPException(
                    status_code=400,
                    detail=f"风格导入失败：RSS 解析失败：{feed_error}；网页正文抓取失败：{page_error}",
                )
    else:
        try:
            imported = state.style_store.import_feed(source)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        mode = "feed"

    return {"mode": mode, "source": source, "imported": imported, "style": state.style_store.stats()}


@router.get("/tone/presets", response_model=TonePresetsOut)
def tone_presets(lang: str = "zh"):
    """语气库：返回 8 个可见语气预设（含说明、适合场景、提示词片段）。前端只读渲染。"""
    lang = "en" if str(lang).lower() == "en" else "zh"
    return {"lang": lang, "presets": auto_plan.tone_presets_public(lang)}


@router.get("/brand-voices", response_model=BrandVoicesOut)
def brand_voices(lang: str = "zh"):
    """品牌声音资产列表：每套对应一个样本库（library）。"""
    lang = "en" if str(lang).lower() == "en" else "zh"
    voices = brand_voice_mod.list_voices(state.style_store, lang)
    return {"lang": lang, "voices": voices, "count": len(voices)}


@router.get("/brand-voices/{voice_id}", response_model=BrandVoiceDetailOut)
def brand_voice_detail(voice_id: str, lang: str = "zh"):
    """单套品牌声音详情：声音指纹、Do/Don't、标志词汇、样本证据。"""
    lang = "en" if str(lang).lower() == "en" else "zh"
    if voice_id != brand_voice_mod._ALL_ID and not _style_available(voice_id):
        raise HTTPException(status_code=404, detail="品牌声音不存在")
    return brand_voice_mod.build_voice(state.style_store, voice_id, lang)


@router.post("/brand-voices/test", response_model=BrandVoiceTestOut)
def brand_voice_test(req: BrandVoiceTestReq):
    """测试一段文字与某套品牌声音的贴合度。复用 style_store.search。"""
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="请输入一段文字" if lang == "zh" else "Enter some text to test")
    voice_id = req.voice_id or None
    if voice_id and voice_id != brand_voice_mod._ALL_ID and not _style_available(voice_id):
        raise HTTPException(status_code=404, detail="品牌声音不存在")
    library = None if (not voice_id or voice_id == brand_voice_mod._ALL_ID) else voice_id

    top_k = max(1, min(int(req.top_k or 5), 5))
    store = state.style_store
    pool = getattr(store, "search_scored", store.search)(text, top_k, library=library,
                                                         endpoint="/brand-voices/test")
    # 贴合度按余弦算（hash 模式下就是原来的 score），不用 bm25 / hybrid 的排序分
    best_score = _best_gate(pool)
    voice_fit = _style_confidence(best_score, len(pool))
    matched_examples = [{
        "title": e.get("title", ""),
        "url": e.get("url", ""),
        "source": e.get("source", ""),
        "score": _gate_score(e),
        "score_pct": round(_gate_score(e) / _CONFIDENCE_TARGET * 100),
        "snippet": _short_text(e.get("snippet", ""), 320),
    } for e in pool]
    return {
        "voice_id": voice_id or brand_voice_mod._ALL_ID,
        "lang": lang,
        "voice_fit": voice_fit,
        "voice_fit_pct": round(voice_fit * 100),
        "voice_fit_label": brand_voice_mod.voice_fit_label(voice_fit, lang),
        "matched_examples": matched_examples,
        # 技术诊断：保留原始 raw score / style_confidence，给进阶用户与排查用。
        "diagnostics": {
            "style_confidence": voice_fit,
            "raw_best_score": round(best_score, 4),
            "candidates": len(pool),
        },
    }
