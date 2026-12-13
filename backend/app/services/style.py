"""风格库和品牌声音的解析、可信度评估。"""
from __future__ import annotations

from .. import brand_voice as brand_voice_mod, state
from ..api_errors import ServiceError
from ..config import settings


def source_by_name(sources: list[dict], name: str) -> dict | None:
    """来稿的 source 字段保存完整来源名。未关联的文章不套用名称相近的规则。"""
    matches = [source for source in sources if source.get("name") == name]
    if len(matches) > 1:
        raise ServiceError("RSS 来源重名，请先在配置里改为不同名称", 409)
    return matches[0] if matches else None


def require_style_library(library: str) -> None:
    # __all__ 是品牌声音的聚合视图，不能当作单独的样本库。
    if (not isinstance(library, str) or not library.strip()
            or library == brand_voice_mod._ALL_ID or not _style_available(library)):
        raise ServiceError("找不到指定的风格库，请先导入范文或重新选择风格库", 400)


# 只有未指定的选项继承来源默认值；显式 None 表示取消这个默认值。
INHERIT = object()


def resolve_source_style(article: dict, *, use_style: bool, style_library=INHERIT, instruction=INHERIT) -> dict:
    """按单篇请求解析来源默认值。工作流保存解析后的结果，旧接口按每篇稿件独立解析。"""
    source = {}
    library = style_library
    if library is INHERIT:
        kind, name = article.get("source_kind"), article.get("source")
        # 新文章按导入方式区分，旧文章仅能按现有唯一来源全名匹配。
        from_feed = kind == "rss" or (kind is None and name != "粘贴导入")
        if use_style and from_feed and name:
            source = source_by_name(settings.sources, name) or {}
        library = source.get("style_library")
    if library is not None:
        if not use_style:
            raise ServiceError("关闭风格匹配时不能同时指定风格库")
        require_style_library(library)
    if instruction is INHERIT:
        instruction = source.get("instruction")
    if instruction is not None and (not isinstance(instruction, str) or len(instruction) > 2000):
        raise ServiceError("写作要求必须是 2000 字以内的文本")
    return {"use_style": use_style, "style_library": library, "instruction": (instruction or "").strip() or None}


def _style_available(library: str | None) -> bool:
    if library:
        return bool(state.style_store.list_library_documents(library))
    return state.style_store.stats().get("documents", 0) > 0


# 本地哈希向量给出的余弦普遍偏小（不同主题文章常在 0.05~0.15），所以把
# “贴合度”做一条软曲线：到 _CONFIDENCE_TARGET 即视为高置信。这是启发式刻度，
# 用来给人看的 0-1 信号，不是统计概率。
# 贴合度和样本阈值一律用余弦（threshold_score：稠密余弦，没有就哈希余弦），
# 不用 bm25 / hybrid 的排序分：那两种只看名次或本次最高分，任何文字都能拿到 1.0。
_CONFIDENCE_TARGET = 0.4


def _gate_score(sample: dict) -> float:
    """和阈值 / 贴合度比的分；旧形状的样本没有 threshold_score 就用 score。"""
    value = sample.get("threshold_score")
    return float(sample.get("score") or 0) if value is None else float(value)


def _best_gate(pool: list[dict]) -> float:
    return max((_gate_score(e) for e in pool), default=0.0)


def _public_sample(sample: dict) -> dict:
    """喂给模型 / 存进草稿的样本：去掉内部用的 threshold_score。"""
    return {k: v for k, v in sample.items() if k != "threshold_score"}


def _style_confidence(best_score: float, sample_count: int) -> float:
    """把最佳样本余弦映射成 0-1 的风格贴合度。无样本则为 0。"""
    if sample_count <= 0:
        return 0.0
    return round(max(0.0, min(1.0, best_score / _CONFIDENCE_TARGET)), 3)


def _style_pool(text: str, top_k: int, library: str | None, endpoint: str):
    """风格样本召回：返回 (旧 search 形状的列表, 待提交日志的 Retrieval 或 None)。"""
    store = state.style_store
    if not hasattr(store, "retrieve"):
        search = getattr(store, "search_scored", store.search)
        return search(text, top_k, library=library), None
    if not store.chunks:
        return [], None
    retrieval = store.retrieve(text, top_k, library, endpoint=endpoint)
    return store.hits_as_dicts(retrieval), retrieval


def _resolve_style(source_text: str, use_style: bool, top_k: int,
                   library: str | None, min_score: float) -> dict:
    """解析本次风格上下文。

    返回 dict：examples（高置信样本片段）、status、confidence(0-1)、
    profile（风格画像，主信号）、diagnostics。空库/低匹配都不再 400。
    设计：风格画像是主信号，会在 matched / low_match 时都注入提示词；
    样本片段只有越过阈值（高置信）时才作为 examples 补充。
    """
    top_k = max(1, min(top_k, 5))
    if not use_style:
        return {"examples": [], "status": "disabled", "confidence": 0.0,
                "profile": {}, "diagnostics": {}}
    if not _style_available(library):
        return {"examples": [], "status": "no_style_samples", "confidence": 0.0,
                "profile": {}, "diagnostics": {"min_score": min_score}}

    profile = state.style_store.get_style_profile(library)
    # 检索层内部已先按库过滤再排序取 topN，避免“先取全局 topN 再过滤导致空”。
    pool, retrieval = _style_pool(source_text, top_k, library, "style_recall")
    best_score = _best_gate(pool)
    confidence = _style_confidence(best_score, len(pool))
    qualified = [_public_sample(e) for e in pool if _gate_score(e) >= min_score]
    if retrieval is not None:  # 最终喂给模型的只有越过阈值的样本
        retrieval.commit([e["article_id"] for e in qualified[:top_k]],
                         {"min_score": min_score, "threshold_on": retrieval.threshold_on,
                          "threshold_scores": [round(_gate_score(e), 6) for e in pool]})
    diagnostics = {
        "best_score": round(best_score, 4),
        "min_score": min_score,
        "candidates": len(pool),
        "confidence": confidence,
    }
    if not qualified:
        # 低匹配：不给样本片段，但画像仍作为主信号注入。
        return {"examples": [], "status": "low_match", "confidence": confidence,
                "profile": profile, "diagnostics": diagnostics}
    return {"examples": qualified[:top_k], "status": "matched", "confidence": confidence,
            "profile": profile, "diagnostics": diagnostics}


def _resolve_brand_voice(use_style: bool, library: str | None, lang: str) -> dict | None:
    """本次重写实际采用的品牌声音。关闭风格 / 无可用样本时返回 None。

    library 指定 → 该 voice；library 为空但仍开启风格 → 跨全部样本的聚合声音（__all__）。
    """
    if not use_style:
        return None
    if not _style_available(library):
        return None
    return brand_voice_mod.build_voice(state.style_store, library, lang)


def _brand_voice_preview(brand_voice: dict | None, tone_profile: dict,
                         voice_fit: float, lang: str) -> dict | None:
    """给前端的品牌声音预览：用哪套声音、就绪度、声音贴合度、Do/Don't、词汇、证据。"""
    if not brand_voice:
        return None
    return {
        "id": brand_voice.get("id", ""),
        "name": brand_voice.get("name", ""),
        "version": brand_voice.get("version", ""),
        "purpose": brand_voice.get("purpose", ""),
        "sample_count": brand_voice.get("sample_count", 0),
        "readiness": brand_voice.get("readiness", {}),
        "voice": brand_voice.get("voice", ""),
        "tone": brand_voice.get("tone", ""),
        "style": brand_voice.get("style", ""),
        # 用户可见：声音贴合度（technical 名 style_confidence 仍在 diagnostics 里）。
        "voice_fit": voice_fit,
        "voice_fit_pct": round(voice_fit * 100),
        "voice_fit_label": brand_voice_mod.voice_fit_label(voice_fit, lang),
        "tone_id": (tone_profile or {}).get("id", ""),
        "tone_name": (tone_profile or {}).get("name", ""),
        "default_tone_id": brand_voice.get("default_tone_id", ""),
        "allowed_tone_ids": brand_voice.get("allowed_tone_ids", []),
        "do_rules": brand_voice.get("do_rules", []),
        "dont_rules": brand_voice.get("dont_rules", []),
        "vocabulary_prefer": brand_voice.get("vocabulary_prefer", []),
        "vocabulary_avoid": brand_voice.get("vocabulary_avoid", []),
        "default_audience": brand_voice.get("default_audience", ""),
        "examples": (brand_voice.get("examples") or [])[:3],
    }


def _voice_fit_for_text(text: str, lang: str, voice_id: str | None) -> dict | None:
    """声音贴合度：真实向量检索，无样本时如实返回 None。"""
    library = None if (not voice_id or voice_id == brand_voice_mod._ALL_ID) else voice_id
    if not _style_available(library):
        return None
    store = state.style_store
    pool = getattr(store, "search_scored", store.search)(text, 5, library=library, endpoint="voice_fit")
    best_score = _best_gate(pool)
    fit = _style_confidence(best_score, len(pool))
    return {
        "voice_id": voice_id or brand_voice_mod._ALL_ID,
        "voice_fit": fit,
        "voice_fit_pct": round(fit * 100),
        "voice_fit_label": brand_voice_mod.voice_fit_label(fit, lang),
    }
