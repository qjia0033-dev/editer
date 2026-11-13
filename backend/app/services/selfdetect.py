"""自研检测：规则引擎 + 模型复核合并。"""
from __future__ import annotations
import json

from .. import self_detector as detect_engine
from ..api_errors import ServiceError
from ..config import settings
from ..errors import RewriteValidationError
from ..services import llm_call
from ..services.llm_call import _loads_model_json
from ..services.style import _voice_fit_for_text
from ..textutil import _short_text


# ---------------------- 自研检测（自有规则引擎 + 编辑模型建议层）----------------------
SELF_DETECT_SCHEMA_KEYS = ["sentence_reviews", "extra_hits", "overall_comment"]


def _build_self_detect_messages(text: str, lang: str, quotes: list[str]) -> list[dict]:
    """模型建议层：只做两件事——给命中句写可直接替换的替换句，补规则漏掉的句子。

    评分与风险等级由规则引擎确定，不交给模型，避免每次跑分数漂移。
    """
    if lang == "en":
        system_prompt = (
            "You are a senior line editor working inside a text-quality checker. "
            "A deterministic rule engine has already flagged sentences that read machine-written. "
            "Your job is NOT to score the text. Your job is: (1) for each flagged sentence, write a "
            "drop-in replacement that keeps every fact and reads like a human editor wrote it; "
            "(2) add any sentence the rules missed that still reads machine-written. "
            "Never invent facts, numbers, names or dates that are not already in the text. "
            "Return ONE valid JSON object only, no Markdown."
        )
        rules = [
            "sentence_reviews: one entry per flagged sentence, {quote, why, suggestion}. quote must be copied verbatim from the text.",
            "why: name the concrete textual feature (template opening, hollow summary, triadic parallelism, buzzword, prediction with no source, restatement, uniform rhythm, elevation without evidence).",
            "suggestion: a complete replacement sentence that can be pasted in as-is. Keep all facts; add none.",
            "extra_hits: up to 4 sentences the rules missed, same shape. Empty array if none.",
            "If a flagged sentence carries no information at all, the right suggestion is to delete it — write \"DELETE: <reason>\" instead of a cosmetic rewrite.",
            "Never replace one cliché with another. If your replacement still contains a template opening, a hollow summary or a buzzword, rewrite it again before answering.",
            "overall_comment: 2-3 sentences on the single most valuable fix.",
        ]
    else:
        system_prompt = (
            "你是文本质量检测器里的资深编辑层。规则引擎已经标出了读起来像机器写的句子。"
            "你不负责打分——分数由规则引擎决定。你只做两件事："
            "（1）给每个命中句写一句可以直接粘贴替换的改写句，事实一个不能丢、一个不能加；"
            "（2）补充规则没抓到、但确实像 AI 的句子。"
            "绝对不能新增原文没有的事实、数字、人名、日期。"
            "最终只输出一个合法 JSON 对象，不要 Markdown。"
        )
        rules = [
            "sentence_reviews：每个命中句一条 {quote, why, suggestion}；quote 必须是原文逐字片段。",
            "why：写清是哪一种具体文本特征（万能开头 / 空洞总结 / 三段式排比 / 套话 / 无出处预测 / 车轱辘话 / 句长均匀 / 无依据升华）。",
            "suggestion：一句完整的、可以直接替换进原文的改写句。保留全部事实，不新增任何事实。",
            "extra_hits：规则没抓到但确实像 AI 的句子，最多 4 条，结构相同；没有就给空数组。",
            "如果命中句本身没有任何信息，正确的建议就是删掉它——写成「删掉：<原因>」，不要做粉饰性改写。",
            "不要用一句套话换另一句套话。改写句里如果还有万能开头、空洞总结或套话（彰显/赋能/生态/闭环/总体而言/展望未来），就重写一遍再交出来。",
            "overall_comment：2-3 句，指出最值得改的一处。",
        ]
    user_prompt = {
        "task": "sentence_level_ai_flavor_review",
        "output_language": lang,
        "text": _short_text(text, 6000),
        "flagged_sentences": quotes[:12],
        "json_schema": {"sentence_reviews": [], "extra_hits": [], "overall_comment": ""},
        "rules": rules,
    }
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False, indent=2)},
    ]


def _parse_self_detect_json(raw: str) -> dict:
    try:
        parsed = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise RewriteValidationError(f"模型没有返回合法 JSON：{e}") from e
    if not isinstance(parsed, dict):
        raise RewriteValidationError("模型返回的不是 JSON 对象")
    for key in ("sentence_reviews", "extra_hits"):
        value = parsed.get(key)
        if value is None:
            parsed[key] = []
            continue
        if not isinstance(value, list):
            raise RewriteValidationError(f"{key} 必须是数组")
        parsed[key] = [x for x in value if isinstance(x, dict)][:12]
    parsed["overall_comment"] = str(parsed.get("overall_comment") or "")
    return parsed


def _run_self_detect_model(text: str, lang: str, quotes: list[str]) -> dict:
    """跑模型建议层。失败不抛给用户——规则层结论本身已经是完整可用的检测结果。"""
    if not settings.rewrite_api_key:
        return {"status": "unavailable",
                "reason": ("未配置写作模型，只跑了规则层；配置后可获得逐句替换建议"
                           if lang == "zh" else
                           "No writing model configured — rule layer only; connect one for rewrite suggestions."),
                "sentence_reviews": [], "extra_hits": [], "overall_comment": ""}
    messages = _build_self_detect_messages(text, lang, quotes)
    last_error = ""
    current = messages
    for attempt in range(2):
        try:
            raw = llm_call._call_rewrite_api(current, usage_type="self_detect")
        except ServiceError as e:
            return {"status": "error", "reason": str(e),
                    "sentence_reviews": [], "extra_hits": [], "overall_comment": ""}
        try:
            parsed = _parse_self_detect_json(raw)
            parsed["status"] = "ok"
            parsed["reason"] = ""
            return parsed
        except RewriteValidationError as e:
            last_error = str(e)
            current = messages + [
                {"role": "assistant", "content": raw[:4000]},
                {"role": "user", "content": (
                    f"Your previous output failed validation: {last_error}. "
                    "Return the FULL corrected JSON object again. Output valid JSON only.")},
            ]
    return {"status": "error", "reason": f"模型建议层校验失败：{last_error}",
            "sentence_reviews": [], "extra_hits": [], "overall_comment": ""}


# 这几类命中句删掉才是正解，模型的"改得好听一点"反而会留下套话。
_DELETE_FIRST_RULES = {"hollow_summary", "unfounded_elevation", "wheel_spinning", "no_facts"}


def _merge_model_suggestions(hits: list[dict], model_layer: dict, text: str) -> list[dict]:
    """把模型写的替换句合并到规则命中项上；规则的机械改写保留为兜底。"""
    reviews = {}
    for item in model_layer.get("sentence_reviews") or []:
        quote = str(item.get("quote") or "").strip()
        if quote:
            reviews[quote] = item
    for hit in hits:
        quote = hit.get("quote") or ""
        item = reviews.get(quote)
        if not item:
            # 模型可能只引用了句子的一部分，做一次包含匹配
            item = next((v for k, v in reviews.items() if k and (k in quote or quote in k)), None)
        if not item:
            continue
        suggestion = str(item.get("suggestion") or "").strip()
        why = str(item.get("why") or "").strip()
        if suggestion:
            hit["suggestion_rule"] = hit["suggestion"]
            if hit.get("rule") in _DELETE_FIRST_RULES:
                # 这几类命中句的正确处理就是删掉，规则层的决断比模型的粉饰性改写更可用
                hit["suggestion_alt"] = suggestion
                hit["suggestion_source"] = "rule"
            else:
                hit["suggestion"] = suggestion
                hit["suggestion_source"] = "model"
        if why:
            hit["why_model"] = why
    known = {h.get("quote") for h in hits}
    for item in (model_layer.get("extra_hits") or [])[:4]:
        quote = str(item.get("quote") or "").strip()
        if not quote or quote in known or quote not in text:
            continue
        hits.append({
            "rule": "model_review",
            "rule_label": "编辑模型判断",
            "rule_label_en": "Editorial model finding",
            "severity": "medium",
            "quote": quote,
            "why": str(item.get("why") or ""),
            "suggestion": str(item.get("suggestion") or ""),
            "suggestion_source": "model",
            "sentence_index": None,
        })
    return hits


def _self_detector_result(text: str, lang: str, voice_id: str | None,
                          use_model: bool = True) -> dict:
    """自研检测：规则引擎给分与证据，编辑模型只补可直接替换的改写句。

    规则层零依赖、零外部服务，没配模型也能返回完整结果；模型层失败会
    如实写进 model_layer.status，不会伪装成检测成功。
    """
    engine = detect_engine.scan(text, lang)
    hits = engine["hits"]
    quotes = [h["quote"] for h in hits if h.get("quote")]
    model_layer = ({"status": "skipped", "reason": "本次只跑规则层", "sentence_reviews": [],
                    "extra_hits": [], "overall_comment": ""}
                   if not use_model else _run_self_detect_model(text, lang, quotes))
    hits = _merge_model_suggestions(hits, model_layer, text)

    voice = _voice_fit_for_text(text, lang, voice_id)
    order = {"high": 0, "medium": 1, "low": 2}
    hits.sort(key=lambda h: order.get(h.get("severity"), 3))
    return {
        "provider": "renhua-self-detector",
        "engine": engine["engine"],
        "model": settings.rewrite_model if model_layer.get("status") == "ok" else "",
        "lang": engine["lang"],
        "overall": {
            "ai_pattern_score": engine["ai_pattern_score"],
            "naturalness_pct": engine["naturalness_pct"],
            "risk_level": engine["risk_level"],
            "confidence": engine["confidence"],
            "confidence_reason": engine["confidence_reason"],
            "verdict": model_layer.get("overall_comment") or _rule_verdict(engine, lang),
        },
        "signals": engine["signals"],
        "dimensions": engine["dimensions"],
        "rule_hits": engine["rule_hits"],
        "hits": hits[:24],
        "model_layer": {
            "status": model_layer.get("status", "unavailable"),
            "reason": model_layer.get("reason", ""),
            "overall_comment": model_layer.get("overall_comment", ""),
        },
        "voice": voice,
        "char_count": engine["signals"]["char_count"],
        "disclaimer": (
            "这是自研文本质量检测：分数与证据全部由我们自己的规则引擎在本地算出，"
            "不调用任何第三方检测服务，也不代表任何第三方检测器的结论。"
            if lang == "zh" else
            "This is Renhua's own text-quality check: every score and piece of evidence comes from "
            "our local rule engine. No third-party detector is called, and no third-party result is implied."),
    }


def _rule_verdict(engine: dict, lang: str) -> str:
    """没有模型层时，用规则命中情况生成一句可复核的结论。"""
    labels = [detect_engine.RULES[r][0 if lang == "zh" else 1]
              for r, c in sorted(engine["rule_hits"].items(), key=lambda kv: -kv[1]) if c]
    score = engine["ai_pattern_score"]
    if not labels:
        return ("规则层没有命中任何 AI 腔特征。" if lang == "zh"
                else "No AI-flavor pattern was triggered by the rule layer.")
    top = "、".join(labels[:3]) if lang == "zh" else ", ".join(labels[:3])
    return (f"AI 腔指纹分 {score}，主要问题是{top}。" if lang == "zh"
            else f"AI-pattern score {score}; the main issues are {top}.")
