"""人工味检测（模型版）。"""
from __future__ import annotations
import json

from ..api_errors import ServiceError
from ..config import settings
from ..errors import RewriteValidationError
from ..services import llm_call
from ..services.llm_call import _loads_model_json
from ..textutil import _short_text


CHECK_SCHEMA_KEYS = [
    "naturalness_score", "naturalness_verdict", "ai_risk_level",
    "ai_risk_reason", "issues", "suggestions", "overall_comment",
]


def _build_check_messages(text: str, lang: str) -> list[dict]:
    """人话检测提示词：要求每条问题引用原文原句，评估可复核，不允许泛泛而谈。"""
    if lang == "en":
        system_prompt = (
            "You are a senior line editor judging whether a passage reads like it was "
            "written by a human ('human-voice check'). Read sentence by sentence, then "
            "output a JSON assessment. Be conservative and verifiable: every issue MUST "
            "quote a verbatim fragment of the original text — no vague generalities. "
            "Return ONE valid JSON object only, no Markdown."
        )
        rules = [
            "naturalness_score: integer 0-100 — how much this reads like a human wrote it; 90+ means almost no AI flavor.",
            "naturalness_verdict: one-sentence conclusion.",
            "ai_risk_level: low / medium / high — the risk a reader would sense this is AI-generated, judged from text features (template sentence shapes, hollow parallelism, one-size-fits-all openings/closings, over-balanced clauses, connector stuffing).",
            "ai_risk_reason: the concrete text features behind your judgement.",
            "issues: array, max 5 items of {quote, problem}; quote must appear verbatim in the text.",
            "suggestions: array, max 5 items of {original, revised, reason}; revised must be a drop-in natural replacement.",
            "overall_comment: 2-3 sentences on the most valuable direction to revise.",
        ]
    else:
        system_prompt = (
            "你是一位资深中文编辑，负责判断一段文字是否像真人写的（“人话检测”）。"
            "逐句阅读后输出 JSON 评估。评分要保守、可复核：每条问题都必须引用原文原句，"
            "不允许泛泛而谈。最终只输出一个合法 JSON 对象，不要 Markdown。"
        )
        rules = [
            "naturalness_score：0-100 整数——读起来像真人写的程度；90 分以上表示几乎没有 AI 腔。",
            "naturalness_verdict：一句话结论。",
            "ai_risk_level：low / medium / high——读者感觉这段文字是 AI 生成的风险，依据文本特征判断（模板句式、空洞排比、万能开头结尾、过度对仗、堆砌连接词等）。",
            "ai_risk_reason：写明判断依据的具体文本特征。",
            "issues：数组，最多 5 条 {quote, problem}；quote 必须是原文中逐字出现的片段。",
            "suggestions：数组，最多 5 条 {original, revised, reason}；revised 必须是可直接替换的自然改写。",
            "overall_comment：2-3 句总评，指出最值得改的方向。",
        ]
    user_prompt = {
        "task": "human_voice_check",
        "output_language": lang,
        "text": _short_text(text, 6000),
        "json_schema": {key: "" for key in CHECK_SCHEMA_KEYS},
        "rules": rules,
    }
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False, indent=2)},
    ]


def _parse_check_json(raw: str) -> dict:
    try:
        parsed = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise RewriteValidationError(f"模型没有返回合法 JSON：{e}") from e
    if not isinstance(parsed, dict):
        raise RewriteValidationError("模型返回的不是 JSON 对象")
    missing = [key for key in CHECK_SCHEMA_KEYS if key not in parsed]
    if missing:
        raise RewriteValidationError(f"JSON 缺少字段：{', '.join(missing)}")
    try:
        score = int(parsed.get("naturalness_score"))
    except (TypeError, ValueError):
        raise RewriteValidationError("naturalness_score 不是整数")
    parsed["naturalness_score"] = max(0, min(100, score))
    level = str(parsed.get("ai_risk_level") or "").strip().lower()
    if level not in {"low", "medium", "high"}:
        raise RewriteValidationError("ai_risk_level 必须是 low/medium/high")
    parsed["ai_risk_level"] = level
    for key in ("issues", "suggestions"):
        value = parsed.get(key)
        if not isinstance(value, list):
            raise RewriteValidationError(f"{key} 必须是数组")
        parsed[key] = [item for item in value if isinstance(item, dict)][:5]
    return parsed


def _run_model_check(text: str, lang: str) -> dict:
    """运行自研检测的编辑模型层：必须返回结构化 JSON，失败就暴露错误。"""
    if not settings.rewrite_api_key:
        raise ServiceError(
            "写作模型还没配置，请先在“设置”里连接模型" if lang == "zh"
            else "The writing model is not configured yet — connect it in Settings first",
            400)

    messages = _build_check_messages(text, lang)
    parsed = None
    last_error = ""
    current_messages = messages
    for attempt in range(2):
        raw = llm_call._call_rewrite_api(current_messages, usage_type="self_detect")
        try:
            parsed = _parse_check_json(raw)
            break
        except RewriteValidationError as e:
            last_error = str(e)
            current_messages = messages + [
                {"role": "assistant", "content": raw[:4000]},
                {"role": "user", "content": (
                    "Your previous output failed validation: "
                    f"{last_error}. Return the FULL corrected JSON object again, "
                    "fixing only this problem. Output valid JSON only, no prose."
                )},
            ]
    if parsed is None:
        raise RewriteValidationError(f"检测结果校验失败（已自动重试一次）：{last_error}")
    return parsed
