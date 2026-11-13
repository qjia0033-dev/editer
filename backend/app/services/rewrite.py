"""重写、合写：提示词构建、调用模型、生成草稿（同步接口和后台任务共用）。"""
from __future__ import annotations
import logging
import json
import re
import time

from .. import auto_plan, state
from ..api_errors import ServiceError
from ..config import settings
from ..errors import RewriteValidationError
from ..fetch import _chunk
from ..models import Article, stable_id
from ..schemas.rewrite import BatchRewriteReq, ComposeReq, RewriteReq
from ..services import llm_call
from ..services.articles import _article_status, _has_rewrite
from ..services.rewrite_parse import (ARTICLE_REWRITE_KEYS, ARTICLE_STRICT_KEYS, JSON_SCHEMA_KEYS, _parse_article_rewrite_json,
                                      _parse_rewrite_json, published_date_words)
from ..services.style import _brand_voice_preview, _resolve_brand_voice, _resolve_style
from ..style_store import summarize_profile
from ..textutil import _short_text


log = logging.getLogger("rewrite")

def _build_rewrite_instruction(article: dict, base_instruction: str,
                               style_examples: list[dict]) -> str:
    title = article.get("title", "") or "(无标题)"
    source = article.get("source", "") or "unknown"
    summary = _short_text(article.get("summary") or article.get("full_text") or title, 520)
    style_lines = []
    for idx, example in enumerate(style_examples, 1):
        style_lines.append(
            f"{idx}. {example.get('source', 'unknown')} / {example.get('title', '')} / 相似度 {example.get('score')}"
        )
    style_text = "\n".join(style_lines) if style_lines else "未使用风格样本"

    return (
        "请按下面这篇文章的具体内容重写，不能使用固定模板。\n"
        f"用户基础要求：{base_instruction.strip()}\n\n"
        f"本次文章标题：{title}\n"
        f"本次文章来源：{source}\n"
        f"本次文章核心内容：{summary}\n\n"
        "本次采用的风格依据：\n"
        f"{style_text}\n\n"
        "写作要求：\n"
        "1. 只使用原文事实，不新增原文没有的人物、数字、结论。\n"
        "2. 开头要围绕本篇文章的具体冲突或机会，不要写通用开场。\n"
        "3. 结构和语气参考风格样本，但不能照抄样本句子。\n"
        "4. 输出一篇可进入审核的中文商业短文，标题和正文都要给出。"
    )


def _style_guidance(style_status: str, output_language: str) -> str:
    """根据风格匹配状态告诉模型该不该模仿，避免低匹配时假装模仿。"""
    if output_language == "en":
        table = {
            "matched": "Style samples are provided. Learn ONLY tone, rhythm, structure, "
                       "opening style and pacing from them — never their facts or sentences.",
            "low_match": "Style samples existed but matched poorly, so NONE are provided. "
                         "Write in a clean neutral editorial voice. Do NOT pretend to imitate any style.",
            "no_style_samples": "No brand voice samples are available. Write in a clean neutral "
                                "editorial voice. Do NOT pretend to imitate any style.",
            "disabled": "Brand Voice is intentionally off for this draft. Write in a clean "
                        "neutral editorial voice. Do NOT pretend to imitate any style.",
        }
    else:
        table = {
            "matched": "提供了风格样本。只从中学习语气、节奏、结构、开头方式和表达密度，"
                       "绝不借用它们的事实或句子。",
            "low_match": "存在风格样本但相似度过低，因此本次不提供任何样本。"
                         "请用干净中性的主编笔触写作，不要假装在模仿某种风格。",
            "no_style_samples": "品牌声音没有可用样本。请用干净中性的主编笔触写作，"
                                "不要假装在模仿某种风格。",
            "disabled": "本次主动关闭品牌声音。请用干净中性的主编笔触写作，"
                        "不要假装在模仿某种风格。",
        }
    return table.get(style_status, table["no_style_samples"])


def _style_profile_directive(profile: dict | None, confidence: float, lang: str) -> str:
    """让模型“按画像写”，而不是只靠样本正文。画像是主信号，样本是补充。"""
    if not profile:
        return ""
    if lang == "en":
        return (
            "A style_profile (sentence length, paragraph rhythm, punctuation habits, "
            "frequent terms, opening patterns, tone) is the PRIMARY style signal — "
            "match it deliberately. Treat style_references excerpts only as supplementary, "
            f"and only when style_confidence is high (current: {round(confidence, 3)}). "
            "Match rhythm and tone, never copy sample sentences or facts."
        )
    return (
        "style_profile（句长、段落节奏、标点习惯、高频词、开头方式、语气）是本次的"
        "主要风格信号，请刻意贴合它。style_references 样本片段只是补充，"
        f"且仅在风格贴合度较高时参考（当前：{round(confidence, 3)}）。"
        "只学节奏与语气，绝不照抄样本的句子或事实。"
    )


def _build_rewrite_messages(article: dict, base_instruction: str,
                            style_examples: list[dict],
                            structured: dict | None = None,
                            output_language: str = "zh",
                            style_status: str = "no_style_samples",
                            style_profile: dict | None = None,
                            style_confidence: float = 0.0,
                            tone_profile: dict | None = None,
                            brand_voice: dict | None = None) -> list[dict]:
    """文章改写提示词。

    这个提示词的唯一任务是**把这篇文章重新写一遍**，不是总结它、不是点评它、
    也不是给它写一份分析报告。历史上模型最容易跑偏的三种输出——摘要、评估
    报告、商业机会分析——在规则里逐条封死，并由后端 `_parse_article_rewrite_json`
    做硬校验（合法 JSON / rewritten_text / fact_anchors / strict_self_check / 数字）。
    """
    source_text = article.get("full_text") or article.get("summary") or ""
    style_refs = []
    for idx, example in enumerate(style_examples, 1):
        style_refs.append({
            "rank": idx,
            "source": example.get("source", ""),
            "title": example.get("title", ""),
            "url": example.get("url", ""),
            "similarity_score": example.get("score"),
            "style_excerpt": _short_text(example.get("snippet", ""), 700),
        })

    lang = "en" if str(output_language).lower() == "en" else "zh"
    s = structured or {}
    fmt = (s.get("format") or ("English business article" if lang == "en" else "中文商业文章")).strip()
    audience = (s.get("audience") or ("business readers and founders" if lang == "en" else "商业读者和创业者")).strip()
    angle = (s.get("angle") or "").strip()
    tone = (s.get("tone") or ("professional, direct, restrained" if lang == "en" else "专业、直接、克制")).strip()
    length = (s.get("length") or "").strip()
    output_fields = (s.get("output_fields") or "").strip()
    tone_guidance = (tone_profile or {}).get("guidance", "").strip()
    style_note = _style_guidance(style_status, lang)
    profile_directive = _style_profile_directive(style_profile, style_confidence, lang)
    profile_summary = summarize_profile(style_profile, lang)

    if lang == "en":
        system_prompt = (
            "You REWRITE articles. You do not summarise them, review them, or turn them into "
            "an analyst report. "
            "The output must be a complete article a reader can read on its own, carrying the "
            "same facts as the source, in your own sentences. "
            "The source article is the ONLY source of truth: every person, company, number, date, "
            "quote and causal claim in your output must already exist in it. "
            f"{style_note} {profile_directive} "
            "Work in this order: fact_anchors (list what must survive) -> rewritten_text -> "
            "strict_self_check. "
            "Output ALL field VALUES in English; field NAMES stay in English. "
            "Return ONE valid JSON object only: no Markdown, no code fences, no prose outside JSON."
        )
        rules = [
            "rewritten_text MUST be a complete article — headline-worthy opening, body, ending. "
            "NOT a summary, NOT an abstract, NOT bullet points, NOT a review of the article.",
            "Never write about the article ('this piece argues', 'the author notes'). Write the story itself.",
            "fact_anchors: list every concrete fact in the source — names, companies, numbers, dates, "
            "places, quotes, stated causes. These must survive verbatim in meaning.",
            "Add nothing that is not in the source: no extra background, no extra data, no invented "
            "examples, no new people, no new dates.",
            "Do NOT add market-opportunity, investment or trend analysis unless the source itself analyses it.",
            "Do NOT write hollow conclusion sentences ('this shows that…', 'this means that…', "
            "'this reflects the importance of…').",
            "Numbers are locked: every number in your text must exist in the source with the same value "
            "(unit conversions are fine, values are not). Never introduce a number the source does not have.",
            "omitted_facts: if length forces you to leave something out, list it here honestly. "
            "Never silently drop a fact.",
            "Let paragraphs advance on facts. Do not scaffold with 'first / second / finally'.",
            "editorial_review_notes: what a human editor should double-check.",
            "strict_self_check: an object of booleans — is_full_article_not_summary, no_new_facts, "
            "no_new_numbers, no_added_analysis, no_hollow_conclusions, length_not_padded. "
            "If any of them cannot be true, rewrite before answering. Never return false.",
        ]
        if length:
            rules.insert(1, (
                f"Length target: \"{length}\". Get close to it by telling the source's facts in full — "
                "explaining what actually happened, who said what, what the numbers were. "
                "NEVER pad with invented content, filler or repetition to reach the target."))
        rules.append(
            f"Center the piece on the angle \"{angle}\", but the facts stay the source's." if angle
            else "Pick the angle from the source's own strongest fact; no generic openings.")
        if output_fields:
            rules.append(f"Also cover these field semantics: {output_fields}.")
        labels = {
            "angle_auto": "decided by the model from the facts",
            "length_auto": "unspecified; follow the source's own length",
            "task": ("Rewrite source_article into a complete, publishable article for a human editor "
                     "to review. Keep every fact, add nothing, and do not summarise."),
        }
    else:
        system_prompt = (
            "你的工作是**把文章重新写一遍**，不是总结它、不是点评它、也不是把它写成分析报告。"
            "输出必须是一篇完整的、能独立阅读的文章：读者不看原文，也能读到原文里的全部事实。"
            "原文是唯一事实来源——你写的每一个人名、公司、数字、日期、地点、引述、因果关系，"
            "都必须已经在原文里出现过。"
            f"{style_note} {profile_directive} "
            "工作顺序固定为：fact_anchors（先列出必须保住的事实）-> rewritten_text -> strict_self_check。"
            "所有字段值用中文输出，字段名保持英文。"
            "最终只输出一个合法 JSON 对象，不要 Markdown，不要代码块，不要 JSON 之外的任何解释。"
        )
        rules = [
            "rewritten_text 必须是一篇**完整文章**：有开头、有正文、有结尾。"
            "不是摘要，不是提要，不是要点罗列，不是对这篇文章的点评。",
            "不要写「本文指出」「文章认为」「作者提到」这类转述句——直接写这件事本身。",
            "fact_anchors：先列出原文里全部具体事实——人名、公司名、数字、日期、地点、引述、"
            "原文写明的因果。这些事实必须在改写稿里原意保留。",
            "不新增原文没有的信息：不补背景、不补数据、不补案例、不补人物、不补时间、不补评价。",
            "不做商业机会分析、趋势判断、投资建议——除非原文本身就在做这件事。",
            "不写空泛总结句：「这说明……」「这意味着……」「这反映出……的重要性」「由此可见」一律不要。",
            "数字锁定：改写稿里的每个数字都必须在原文出现过且数值相同（单位换算可以，数值不能变）；"
            "绝对不能出现原文没有的数字。",
            "omitted_facts：如果篇幅实在放不下某个事实，如实列在这里，不许悄悄丢掉。",
            "段落靠事实推进，不要用「首先/其次/最后」搭骨架，也不要三项排比。",
            "editorial_review_notes：写给人工编辑，指出需要复核的事实或风险点。",
            "strict_self_check：必须是对象，六项全部为 true——is_full_article_not_summary、no_new_facts、"
            "no_new_numbers、no_added_analysis、no_hollow_conclusions、length_not_padded。"
            "任何一项做不到，就先重写，不要把不合格的结果交出来，也不要填 false。",
        ]
        if length:
            rules.insert(1, (
                f"篇幅目标「{length}」。靠**把原文的事实讲完整**来接近这个长度："
                "补上事情的经过、谁说了什么、数字是多少、发生在什么时候。"
                "绝对不许为了凑字数编内容、灌水或重复。"
                "如果原文材料确实撑不到这个长度，就写短一点，并在 editorial_review_notes 里说明。"))
        rules.append(
            f"全文围绕选题角度「{angle}」展开，但事实仍以原文为准。" if angle
            else "选题角度取原文本身最有力的事实，不要写通用开场。")
        if output_fields:
            rules.append(f"改写稿还需覆盖以下字段语义：{output_fields}。")
        labels = {
            "angle_auto": "由模型基于原文事实判断",
            "length_auto": "未指定，跟随原文自身篇幅",
            "task": ("把 source_article 重新写成一篇完整的、可进入人工审核的文章。"
                     "保留全部事实，不新增任何信息，不要写成总结或点评。"),
        }

    if profile_directive:
        rules.append(profile_directive)
    if tone_guidance:
        rules.append((f"Tone library guidance — hold this voice across the whole piece: {tone_guidance}")
                     if lang == "en" else f"语气库说明——全篇保持这一语气：{tone_guidance}")

    # 品牌声音（Brand Voice）注入：do/don't 规则、标志词汇、默认读者。
    bv = brand_voice or {}
    bv_do = [r for r in (bv.get("do_rules") or []) if str(r).strip()]
    bv_dont = [r for r in (bv.get("dont_rules") or []) if str(r).strip()]
    bv_prefer = [w for w in (bv.get("vocabulary_prefer") or []) if str(w).strip()]
    bv_avoid = [w for w in (bv.get("vocabulary_avoid") or []) if str(w).strip()]
    if bv:
        if lang == "en":
            for r in bv_do:
                rules.append(f"Brand voice DO: {r}")
            for r in bv_dont:
                rules.append(f"Brand voice DON'T: {r}")
            if bv_prefer:
                rules.append("Prefer the brand's vocabulary where natural: " + ", ".join(bv_prefer))
            if bv_avoid:
                rules.append("Avoid these words/phrases: " + ", ".join(bv_avoid))
        else:
            for r in bv_do:
                rules.append(f"品牌声音 Do：{r}")
            for r in bv_dont:
                rules.append(f"品牌声音 Don't：{r}")
            if bv_prefer:
                rules.append("在自然的前提下优先使用品牌高频词：" + "、".join(bv_prefer))
            if bv_avoid:
                rules.append("避免使用这些词/说法：" + "、".join(bv_avoid))

    user_prompt = {
        "pipeline_stage": "article_rewrite_to_editor_review",
        "output_language": lang,
        "style_status": style_status,
        "style_policy": style_note,
        "style_confidence": round(style_confidence, 3),
        "style_profile": style_profile or {},
        "style_profile_summary": profile_summary,
        "user_instruction": base_instruction.strip(),
        "structured_brief": {
            "format": fmt,
            "audience": audience,
            "angle": angle or labels["angle_auto"],
            "tone": tone,
            "length": length or labels["length_auto"],
            "output_fields": output_fields,
        },
        "tone_profile": {
            "id": (tone_profile or {}).get("id", ""),
            "name": (tone_profile or {}).get("name", tone),
            "guidance": tone_guidance,
            "good_for": (tone_profile or {}).get("scene", ""),
        },
        "brand_voice": {
            "id": bv.get("id", ""),
            "name": bv.get("name", ""),
            "version": bv.get("version", ""),
            "voice": bv.get("voice", ""),
            "default_audience": bv.get("default_audience", ""),
            "do_rules": bv_do,
            "dont_rules": bv_dont,
            "vocabulary_prefer": bv_prefer,
            "vocabulary_avoid": bv_avoid,
        } if bv else {},
        "source_article": {
            "title": article.get("title", ""),
            "url": article.get("url", ""),
            "source": article.get("source", ""),
            "published_at": article.get("published_at", ""),
            "summary": article.get("summary", ""),
            # 原文截断到 5000 字符：实测当前写作模型对长上下文很慢（1500 字原文即需
            # 200s+），再长会顶到超时。需要更完整的原文时，请在设置页换更快的模型。
            "full_text": _short_text(source_text, 5000),
        },
        "forbidden_output_shapes": (
            ["摘要 / 提要", "对这篇文章的点评或书评", "分析报告 / 评估报告",
             "商业机会分析（原文没有分析时）", "要点罗列", "编者按"] if lang == "zh" else
            ["a summary or abstract", "a review of the article", "an analyst report",
             "market-opportunity analysis the source does not make", "bullet points", "an editor's note"]),
        "reasoning_order": ["fact_anchors", "rewritten_text", "strict_self_check"],
        "style_references": style_refs,
        "task": labels["task"],
        "json_schema": {
            **{key: "" for key in ARTICLE_REWRITE_KEYS if key not in
               ("fact_anchors", "omitted_facts", "strict_self_check")},
            "fact_anchors": [],
            "omitted_facts": [],
            "strict_self_check": {key: True for key in ARTICLE_STRICT_KEYS},
        },
        "rules": rules,
    }

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False, indent=2)},
    ]


def _plan_context(structured: dict | None, article: dict | None,
                  brand_voice: dict | None = None) -> dict:
    """编排“自动识别 + 语气库 + 品牌声音”：把 structured 里为空/auto 的字段补成具体值。

    /rewrite/brief（预览）与 /rewrite（真正生成）都调用本函数，传入相同的
    structured 与 brand_voice，因此结果完全一致——预览看到什么，生成就用什么。

    品牌声音的作用：
      - audience 留空时优先用该声音的 default_audience。
      - 自动推荐语气时，尽量落在该声音的 allowed_tone_ids 内；若推荐语气不在白名单，
        改用 default_tone_id（或白名单第一个）。用户手动选的语气始终优先，不受白名单限制。

    返回额外带上 brand_voice，供调用方注入提示词 / 生成预览。
    """
    s = dict(structured or {})
    lang = "en" if str(s.get("output_language", "zh")).lower() == "en" else "zh"
    plan = auto_plan.infer_plan(article or {}, lang)

    effective = dict(s)
    format_auto = auto_plan.is_auto(s.get("format"))
    if format_auto:
        effective["format"] = plan["detected_format"]
    if not str(s.get("audience", "")).strip():
        # 品牌声音的默认读者优先于通用推荐读者。
        effective["audience"] = (brand_voice or {}).get("default_audience") or plan["recommended_audience"]
    if auto_plan.is_auto(s.get("length")):
        effective["length"] = plan["recommended_length"]
    # angle 留空时仍交给模型基于事实判断（不强行写死），plan 里另有 recommended_angle 供展示。

    # 自动推荐语气：先让品牌声音的白名单约束推荐值，再交给 resolve_tone。
    recommended_id = plan["recommended_tone_id"]
    allowed = [t for t in (brand_voice or {}).get("allowed_tone_ids", []) if t in auto_plan.PRESET_BY_ID]
    voice_constrained = False
    if allowed and recommended_id not in allowed:
        default_tone_id = (brand_voice or {}).get("default_tone_id")
        recommended_id = default_tone_id if default_tone_id in allowed else allowed[0]
        voice_constrained = True

    tone_profile, tone_source = auto_plan.resolve_tone(
        s.get("tone_id"), s.get("tone"), recommended_id, lang)
    effective["tone"] = auto_plan.preset_name(tone_profile, lang)
    tone_auto = tone_source == "auto"
    if tone_auto and voice_constrained:
        vname = (brand_voice or {}).get("name", "")
        tone_reason = ({"zh": f"按文章内容推荐，并对齐品牌声音「{vname}」的语气范围。",
                        "en": f"Recommended from the article and aligned to the \"{vname}\" brand voice."}[lang])
    elif tone_auto:
        tone_reason = plan["reason"]
    elif tone_source == "custom":
        tone_reason = {"zh": "使用你填写的自定义语气。", "en": "Using your custom tone."}[lang]
    else:
        tone_reason = {"zh": "你在语气库里手动选择了这个语气。",
                       "en": "You picked this tone from the library."}[lang]

    return {
        "effective": effective,
        "plan": plan,
        "tone_profile": auto_plan.public_preset(tone_profile, lang),
        "tone_source": tone_source,
        "tone_reason": tone_reason,
        "format_auto": format_auto,
        "tone_auto": tone_auto,
        "voice_constrained": voice_constrained,
        "brand_voice": brand_voice,
        "lang": lang,
    }


def _build_brief_summary(structured: dict | None, library: str | None,
                         top_k: int, use_style: bool = True,
                         style_status: str = "", min_score: float = 0.18,
                         style_confidence: float = 0.0,
                         profile_summary: str = "",
                         plan_ctx: dict | None = None) -> str:
    s = structured or {}
    lang = "en" if str(s.get("output_language", "zh")).lower() == "en" else "zh"
    style_line = {
        "matched": {"zh": "高置信，画像 + 样本片段一起用", "en": "high confidence: profile + sample excerpts"},
        "low_match": {"zh": "低置信，按风格画像写，不引用样本片段", "en": "low confidence: write to the profile, no excerpts"},
        "no_style_samples": {"zh": "品牌声音无可用样本，本次按中性笔触生成", "en": "no brand voice samples, neutral mode"},
        "disabled": {"zh": "已关闭品牌声音", "en": "Brand Voice disabled"},
    }.get(style_status, {"zh": "生成时再检索品牌声音", "en": "Brand Voice resolved at draft time"})[lang]
    confidence_pct = f"{round(style_confidence * 100)}%"
    # 自动识别区块：让用户看到“输出类型/语气是系统按内容识别出来的”，而不是自己随便选的。
    auto_lines: list[str] = []
    if plan_ctx:
        plan = plan_ctx.get("plan", {})
        det_conf = f"{round(float(plan.get('confidence', 0)) * 100)}%"
        fmt_tag = ({"zh": "自动识别", "en": "auto-detected"} if plan_ctx.get("format_auto")
                   else {"zh": "手动指定", "en": "manual"})[lang]
        tone_tag = ({"zh": "自动推荐", "en": "auto-recommended"} if plan_ctx.get("tone_auto")
                    else {"zh": "手动选择", "en": "your choice"})[lang]
        tone_name = (plan_ctx.get("tone_profile") or {}).get("name", "")
        if lang == "en":
            auto_lines = [
                "[Auto-detected from the article]",
                f"Output type: {s.get('format')} ({fmt_tag})",
                f"Why: {plan.get('reason', '')}",
                f"Tone: {tone_name} ({tone_tag}) — {plan_ctx.get('tone_reason', '')}",
                f"Recommended angle: {plan.get('recommended_angle', '')}",
                f"Detection confidence: {det_conf}",
                "",
            ]
        else:
            auto_lines = [
                "【自动识别结果（按文章内容推断）】",
                f"输出类型：{s.get('format')}（{fmt_tag}）",
                f"识别理由：{plan.get('reason', '')}",
                f"语气：{tone_name}（{tone_tag}）—— {plan_ctx.get('tone_reason', '')}",
                f"建议角度：{plan.get('recommended_angle', '')}",
                f"识别置信度：{det_conf}",
                "",
            ]
    if lang == "en":
        lines = auto_lines + [
            "[Draft brief actually sent to the backend]",
            f"Output type: {s.get('format') or 'English business brief'}",
            f"Draft language: English",
            f"Audience: {s.get('audience') or 'business readers and founders'}",
            f"Angle: {s.get('angle') or 'decided by the model from the facts'}",
            f"Tone: {s.get('tone') or 'professional, direct, restrained'}",
            f"Length: {s.get('length') or 'unspecified; follow the output type'}",
            f"Extra output fields: {s.get('output_fields') or 'default draft fields'}",
            f"Use Brand Voice: {'yes' if use_style else 'no'} ({style_line})",
            f"Brand Voice: {library or 'auto (all voices)'}",
            f"Voice fit: {confidence_pct}",
            f"Voice profile: {profile_summary or 'no profile (writing in a neutral voice)'}",
            "Source of truth: current article only; Brand Voice lends tone & rhythm, never facts.",
        ]
    else:
        lines = auto_lines + [
            "【草稿生成要求摘要（真实发送给后端）】",
            f"输出类型：{s.get('format') or '中文商业短文'}",
            f"草稿语言：中文",
            f"目标读者：{s.get('audience') or '商业读者和创业者'}",
            f"选题角度：{s.get('angle') or '由模型基于事实判断'}",
            f"语气：{s.get('tone') or '专业、直接、克制'}",
            f"长度：{s.get('length') or '未指定，遵循输出类型常见篇幅'}",
            f"输出字段语义补充：{s.get('output_fields') or '使用默认草稿字段'}",
            f"使用品牌声音：{'是' if use_style else '否'}（{style_line}）",
            f"品牌声音：{library or '自动从全部品牌声音检索'}",
            f"声音贴合度：{confidence_pct}",
            f"声音画像：{profile_summary or '暂无画像（按中性笔触写作）'}",
            "事实来源：仅当前文章；品牌声音只学语气节奏，不能新增事实。",
        ]
    return "\n".join(lines)


def _rewrite_with_api(article: dict, messages: list[dict],
                      expected_length: str = "",
                      usage_type: str = "rewrite",
                      parser=None) -> dict:
    """调模型 + 后端硬校验。校验不过就把具体原因回抛给模型重做一次。

    parser 让"文章改写"和"AI 写作"用各自的输出契约：前者必须交出完整改写文章
    （rewritten_text / fact_anchors / strict_self_check），后者沿用写作 schema。
    """
    if not settings.rewrite_api_key:
        raise ServiceError("重写 API 还没配置", 400)

    source_text = article.get("full_text") or article.get("summary") or ""
    if not source_text.strip():
        raise ServiceError("这篇文章没有可重写的正文", 400)

    parse = parser or (lambda raw: _parse_rewrite_json(raw, expected_length))
    # 后端做校验，不只靠模型自觉：失败时附上原因让模型自己重做一次，仍失败再清晰报错。
    last_error = ""
    current_messages = messages
    for attempt in range(2):
        raw_content = llm_call._call_rewrite_api(current_messages, usage_type)
        try:
            parsed = parse(raw_content)
            if last_error and isinstance(parsed, dict):
                parsed["revalidation_note"] = last_error  # 第一次为什么被打回（审核时能看到，评测能统计）
            return parsed
        except RewriteValidationError as e:
            last_error = str(e)
            log.info("rewrite output failed validation; re-asking once", extra={"reason": last_error[:300]})
            current_messages = messages + [
                {"role": "assistant", "content": raw_content[:4000]},
                {"role": "user", "content": (
                    "Your previous output failed validation: "
                    f"{last_error}. Return the FULL corrected JSON object again, "
                    "fixing only this problem. Output valid JSON only, no prose."
                )},
            ]
    raise ServiceError(f"重写结果校验失败（已自动重试一次）：{last_error}", 502)


def _draft_quality(content: str, structured: dict, style_ctx: dict,
                   profile_summary: str) -> dict:
    """重写质量评估第一版：给人工审核一眼可判的信号，不调用任何外部 API。"""
    text = content or ""
    s = structured or {}
    fact_map_present = bool(str(s.get("fact_map") or "").strip())
    self_check_present = bool(str(s.get("self_check") or "").strip())
    fact_guardrail_present = bool(str(s.get("fact_guardrail_notes") or "").strip())
    return {
        "style_confidence": style_ctx.get("confidence", 0.0),
        "style_status": style_ctx.get("status", ""),
        "style_profile_summary": profile_summary,
        "fact_map_present": fact_map_present,
        "self_check_present": self_check_present,
        "fact_guardrail_present": fact_guardrail_present,
        # 事实保真检查是否存在：事实清单 + 事实约束 + 自检三项的综合信号。
        "fact_check_present": fact_map_present and fact_guardrail_present,
        "estimated_word_count": len(text.split()),
        "estimated_char_count": len(re.sub(r"\s", "", text)),
    }


def _perform_single_rewrite(req: RewriteReq, style_ctx: dict | None = None) -> dict:
    """重写核心逻辑：被 /rewrite、/rewrite/batch 和后台任务共用。

    前置条件不满足或 API 失败时抛 ServiceError（带 status_code），由调用方
    决定转成 HTTPException（同步接口）还是 job.error（后台任务）。
    """
    if _article_status(req.article_id) != "saved":
        raise ServiceError("请先确认文章，再进行重写", 400)

    article = state.store.get_article(req.article_id)
    if not article:
        raise ServiceError("文章不存在", 404)
    if _has_rewrite(req.article_id, article):
        raise ServiceError("这篇文章已经有重写稿，不能重复重写", 400)

    structured_brief = req.structured.model_dump() if req.structured else None
    lang_hint = "en" if str((structured_brief or {}).get("output_language", "zh")).lower() == "en" else "zh"
    brand_voice = _resolve_brand_voice(req.use_style, req.style_library, lang_hint)
    # 自动识别 + 语气 + 品牌声音：与 /rewrite/brief 预览共用 _plan_context，保证预览=生成。
    plan_ctx = _plan_context(structured_brief, article, brand_voice)
    effective_brief = plan_ctx["effective"]
    tone_profile = plan_ctx["tone_profile"]
    auto_plan_public = {
        "detected_format": plan_ctx["plan"]["detected_format"],
        "detected_format_id": plan_ctx["plan"]["detected_format_id"],
        "recommended_tone_id": plan_ctx["plan"]["recommended_tone_id"],
        "reason": plan_ctx["plan"]["reason"],
        "confidence": plan_ctx["plan"]["confidence"],
        "format_auto": plan_ctx["format_auto"],
        "tone_auto": plan_ctx["tone_auto"],
        "tone_source": plan_ctx["tone_source"],
        "tone_id": tone_profile.get("id", ""),
    }
    source_text = article.get("full_text") or article.get("summary") or article.get("title") or ""
    if style_ctx is None:  # 编辑部工作流会在前一个节点先检索好再传进来，这里不重复检索
        style_ctx = _resolve_style(
            source_text,
            req.use_style,
            req.style_top_k,
            req.style_library,
            req.style_min_score,
        )
    style_examples = style_ctx["examples"]
    style_status = style_ctx["status"]
    style_diagnostics = style_ctx["diagnostics"]
    style_profile = style_ctx["profile"]
    style_confidence = style_ctx["confidence"]

    output_language = effective_brief.get("output_language", "zh")
    lang = plan_ctx["lang"]
    profile_summary = summarize_profile(style_profile, lang)
    final_instruction = _build_rewrite_instruction(article, req.instruction, style_examples)
    expected_length = effective_brief.get("length", "")
    prompt_messages = _build_rewrite_messages(
        article,
        req.instruction,
        style_examples,
        effective_brief,
        output_language,
        style_status,
        style_profile,
        style_confidence,
        tone_profile,
        brand_voice,
    )
    structured = _rewrite_with_api(
        article, prompt_messages, expected_length,
        parser=lambda raw: _parse_article_rewrite_json(
            raw, source_text, expected_length, reference_extra=published_date_words(article.get("published_at"))))
    content = str(structured.get("rewritten_text") or "").strip()
    quality = _draft_quality(content, structured, style_ctx, profile_summary)
    # 数字取舍如实上报：新增数字已在校验里拦掉，这里剩下的是"因篇幅丢掉的数字"。
    number_check = structured.get("number_check") or {}
    quality["numbers_in_source"] = number_check.get("source_count", 0)
    quality["numbers_in_draft"] = number_check.get("rewritten_count", 0)
    quality["dropped_numbers"] = number_check.get("dropped", [])
    quality["fact_anchor_count"] = len(structured.get("fact_anchors") or [])
    quality["strict_self_check_passed"] = True
    quality["reasked_reason"] = structured.get("revalidation_note", "")
    brand_voice_preview = _brand_voice_preview(
        brand_voice, tone_profile, style_confidence, lang)
    rewrite_result = {
        "content": content,
        "title": structured.get("suggested_title", ""),
        "structured": structured,
        "fact_anchors": structured.get("fact_anchors") or [],
        "omitted_facts": structured.get("omitted_facts") or [],
        "strict_self_check": structured.get("strict_self_check") or {},
        "number_check": number_check,
        "model": settings.rewrite_model,
        "instruction": final_instruction,
        # 记录“补全后”的 brief（实际发给模型的具体值）+ 自动识别/语气库结果，便于审核溯源。
        "structured_brief": effective_brief,
        "auto_plan": auto_plan_public,
        "tone_profile": tone_profile,
        "brand_voice": brand_voice_preview,
        "style_library": req.style_library,
        "style_status": style_status,
        "style_confidence": style_confidence,
        "style_profile_summary": profile_summary,
        "style_diagnostics": style_diagnostics,
        "style_min_score": req.style_min_score,
        "quality": quality,
        "prompt_version": "article-rewrite-v3",
        "prompt_messages": prompt_messages,
        "style_examples": style_examples,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    state.store.set_rewrite(req.article_id, rewrite_result)
    draft = state.draft_store.create(
        article,
        content,
        settings.rewrite_model,
        final_instruction,
        style_examples,
        automation={
            "prompt_version": "article-rewrite-v3",
            "prompt_messages": prompt_messages,
            "structured": structured,
            "structured_brief": effective_brief,
            "auto_plan": auto_plan_public,
            "tone_profile": tone_profile,
            "brand_voice": brand_voice_preview,
            "style_library": req.style_library,
            "style_status": style_status,
            "style_diagnostics": style_diagnostics,
            "quality": quality,
        },
    )
    return {"article_id": req.article_id, "rewrite": rewrite_result, "draft": draft}


def _build_compose_messages(topic: str, notes: str,
                            style_examples: list[dict],
                            structured: dict | None,
                            output_language: str,
                            style_status: str,
                            style_profile: dict | None,
                            style_confidence: float,
                            tone_profile: dict | None,
                            brand_voice: dict | None) -> list[dict]:
    """独立 AI 写作的提示词：与重写共用同一 JSON schema，但事实策略不同。

    素材要点（notes）是事实边界：给了素材，具体数字/引述/时间只能来自素材；
    没给素材时允许公认的常识背景，但全部待核实说法必须集中列进
    editorial_review_notes 交人工复核，不得伪装成有来源。
    """
    style_refs = []
    for idx, example in enumerate(style_examples, 1):
        style_refs.append({
            "rank": idx,
            "source": example.get("source", ""),
            "title": example.get("title", ""),
            "url": example.get("url", ""),
            "similarity_score": example.get("score"),
            "style_excerpt": _short_text(example.get("snippet", ""), 700),
        })

    lang = "en" if str(output_language).lower() == "en" else "zh"
    s = structured or {}
    fmt = (s.get("format") or ("English business brief" if lang == "en" else "中文商业短文")).strip()
    audience = (s.get("audience") or ("business readers and founders" if lang == "en" else "商业读者和创业者")).strip()
    angle = (s.get("angle") or "").strip()
    tone = (s.get("tone") or ("professional, direct, restrained" if lang == "en" else "专业、直接、克制")).strip()
    length = (s.get("length") or "").strip()
    tone_guidance = (tone_profile or {}).get("guidance", "").strip()
    style_note = _style_guidance(style_status, lang)
    profile_directive = _style_profile_directive(style_profile, style_confidence, lang)
    profile_summary = summarize_profile(style_profile, lang)
    has_notes = bool(notes.strip())

    if lang == "en":
        system_prompt = (
            "You are the writer node in a content workbench. The user gives you a topic "
            "and optional source notes; you produce an original draft that goes straight "
            "into a human 'Draft Review' screen, so it must be stable, checkable and editable. "
            f"{style_note} {profile_directive} "
            + ("The user's notes are the ONLY source for concrete figures, quotes and dates. "
               "If the notes do not state something, write 'not stated in notes' instead of guessing. "
               if has_notes else
               "No source notes were given. You may use widely-accepted background knowledge, "
               "but NEVER invent concrete figures, named quotes or precise dates, and you MUST "
               "list every claim that needs human verification in editorial_review_notes. ")
            + "Reason in this order: fact_map -> style_analysis -> writing_plan -> draft -> self_check. "
              "Output ALL field VALUES in English; field NAMES stay in English. "
              "Return ONE valid JSON object only: no Markdown, no code fences, no extra prose."
        )
        rules = [
            "All field values must be in English; keep field names exactly as the schema.",
            f"suggested_title: an English headline matching the output type \"{fmt}\".",
            "ai_summary: exactly three sentences summarising the draft you wrote.",
            ("fact_map: list the concrete facts you used; tag each as [notes] if from the user's notes "
             "or [background-verify] if general knowledge."),
            "style_analysis: which stylistic traits from the samples/profile you borrowed, or why none.",
            "writing_plan: a short paragraph-by-paragraph plan before drafting.",
            f"ai_rewritten_article: a complete original {fmt} for \"{audience}\", tone \"{tone}\".",
        ]
        if length:
            rules.append(
                f"Length is a hard constraint: ai_rewritten_article MUST land within \"{length}\"."
            )
        rules.append(
            f"Center the piece on the angle \"{angle}\"." if angle
            else "Choose a clear angle for the topic; no generic openings."
        )
        rules += [
            "image_prompt: an editorial illustration prompt for this draft.",
            "original_image_use_suggestion: write 'no source image (original composition)'.",
            "related_reference_articles: the style sample titles actually referenced (empty if none).",
            "style_match_notes: which stylistic traits you borrowed, or state none were used and why.",
            "fact_guardrail_notes: key information the notes did NOT provide that you avoided expanding.",
            "editorial_review_notes: EVERY claim a human editor must verify before publishing.",
            "duplicate_check: write 'original composition, no source article'.",
            "self_check: confirm JSON validity, field completeness, length compliance, no fabricated facts.",
        ]
        task_label = ("Write an original, editor-reviewable English draft on the topic. "
                      "Understand the material first, then plan, then draft.")
    else:
        system_prompt = (
            "你是内容工作台里的撰稿节点。用户给出主题和可选的素材要点，"
            "你要产出一篇原创草稿，直接进入“草稿审核”页面，所以必须稳定、可检查、可编辑。"
            f"{style_note} {profile_directive} "
            + ("素材要点是具体数字、引述、时间的唯一来源。素材没说的，写“素材未提供”，不要猜。"
               if has_notes else
               "用户没有提供素材。可以使用公认的常识背景，但绝不能编造具体数字、具名引述和精确日期，"
               "并且必须把所有需要人工核实的说法集中列进 editorial_review_notes。")
            + "推理顺序固定为：fact_map -> style_analysis -> writing_plan -> draft -> self_check。"
              "所有字段值用中文输出，字段名保持英文。"
              "最终只输出一个合法 JSON 对象，不要 Markdown，不要代码块，不要 JSON 之外的解释。"
        )
        rules = [
            "所有字段值用中文，字段名必须与 schema 完全一致。",
            f"suggested_title：符合输出类型「{fmt}」的中文标题。",
            "ai_summary：正好三句话，概述你写出的这篇草稿。",
            "fact_map：列出实际使用的事实；来自素材的标注【素材】，来自常识背景的标注【背景-待核实】。",
            "style_analysis：说明借鉴了哪些风格特征；未使用样本时说明原因。",
            "writing_plan：动笔前的逐段计划。",
            f"ai_rewritten_article：一篇完整的原创{fmt}，目标读者「{audience}」，语气「{tone}」。",
        ]
        if length:
            rules.append(f"长度是硬约束：ai_rewritten_article 必须落在「{length}」。")
        rules.append(
            f"全文围绕选题角度「{angle}」展开。" if angle
            else "自行选定一个清晰的切入角度，不要写通用开场。"
        )
        rules += [
            "image_prompt：为这篇草稿写编辑插画提示词。",
            "original_image_use_suggestion：写“原创稿件，无原文配图”。",
            "related_reference_articles：实际参考到的风格样本标题（未使用则留空）。",
            "style_match_notes：说明借鉴了哪些风格特征；若未使用样本，写明原因。",
            "fact_guardrail_notes：列出素材没有给出、你在正文中避免展开的关键信息。",
            "editorial_review_notes：列出发布前必须人工核实的每一条说法。",
            "duplicate_check：写“独立创作，无源文章”。",
            "self_check：确认 JSON 合法、字段齐全、长度达标、没有编造事实。",
        ]
        task_label = "围绕主题写一篇可供人工编辑审核的原创草稿：先理解素材，再计划，再动笔。"

    if profile_directive:
        rules.append(profile_directive)
    if tone_guidance:
        rules.append(
            f"Tone library guidance — hold this voice across the whole piece: {tone_guidance}"
            if lang == "en" else f"语气库说明——全篇保持这一语气：{tone_guidance}"
        )

    bv = brand_voice or {}
    bv_do = [r for r in (bv.get("do_rules") or []) if str(r).strip()]
    bv_dont = [r for r in (bv.get("dont_rules") or []) if str(r).strip()]
    bv_prefer = [w for w in (bv.get("vocabulary_prefer") or []) if str(w).strip()]
    bv_avoid = [w for w in (bv.get("vocabulary_avoid") or []) if str(w).strip()]
    if bv:
        if lang == "en":
            rules += [f"Brand voice DO: {r}" for r in bv_do]
            rules += [f"Brand voice DON'T: {r}" for r in bv_dont]
            if bv_prefer:
                rules.append("Prefer the brand's vocabulary where natural: " + ", ".join(bv_prefer))
            if bv_avoid:
                rules.append("Avoid these words/phrases: " + ", ".join(bv_avoid))
        else:
            rules += [f"品牌声音 Do：{r}" for r in bv_do]
            rules += [f"品牌声音 Don't：{r}" for r in bv_dont]
            if bv_prefer:
                rules.append("在自然的前提下优先使用品牌高频词：" + "、".join(bv_prefer))
            if bv_avoid:
                rules.append("避免使用这些词/说法：" + "、".join(bv_avoid))

    user_prompt = {
        "pipeline_stage": "topic_to_original_draft_to_editor_review",
        "output_language": lang,
        "style_status": style_status,
        "style_policy": style_note,
        "style_confidence": round(style_confidence, 3),
        "style_profile": style_profile or {},
        "style_profile_summary": profile_summary,
        "structured_brief": {
            "format": fmt,
            "audience": audience,
            "angle": angle or ("decided by the model" if lang == "en" else "由模型自行判断"),
            "tone": tone,
            "length": length or ("follow the output type's usual length" if lang == "en" else "遵循输出类型常见篇幅"),
        },
        "tone_profile": {
            "id": (tone_profile or {}).get("id", ""),
            "name": (tone_profile or {}).get("name", tone),
            "guidance": tone_guidance,
            "good_for": (tone_profile or {}).get("scene", ""),
        },
        "brand_voice": {
            "id": bv.get("id", ""),
            "name": bv.get("name", ""),
            "version": bv.get("version", ""),
            "voice": bv.get("voice", ""),
            "default_audience": bv.get("default_audience", ""),
            "do_rules": bv_do,
            "dont_rules": bv_dont,
            "vocabulary_prefer": bv_prefer,
            "vocabulary_avoid": bv_avoid,
        } if bv else {},
        "writing_material": {
            "topic": topic,
            "notes": _short_text(notes, 5000),
            "notes_provided": has_notes,
        },
        "reasoning_order": ["fact_map", "style_analysis", "writing_plan", "draft", "self_check"],
        "style_references": style_refs,
        "task": task_label,
        "json_schema": {key: "" for key in JSON_SCHEMA_KEYS},
        "rules": rules,
    }

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False, indent=2)},
    ]


def _perform_compose(req: ComposeReq) -> dict:
    """独立 AI 写作核心逻辑：被 /compose 与后台任务共用。

    生成成功后才把“AI 写作”来源的文章入池（失败不留占位），
    草稿随后走与重写完全相同的审核/发布流程。
    """
    topic = (req.topic or "").strip()
    if not topic:
        raise ServiceError("请填写写作主题", 400)
    notes = (req.notes or "").strip()

    structured_brief = req.structured.model_dump() if req.structured else None
    lang_hint = "en" if str((structured_brief or {}).get("output_language", "zh")).lower() == "en" else "zh"
    brand_voice = _resolve_brand_voice(req.use_style, req.style_library, lang_hint)

    material = notes or topic
    article = Article(
        id=stable_id("", f"compose:{topic}:{time.time_ns()}"),
        title=topic,
        url="",
        source="AI 写作",
        published_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        summary=_short_text(material, 300),
        full_text=material,
        chunks=_chunk(material, 800, 100),
    )
    art_dict = article.to_dict()
    plan_ctx = _plan_context(structured_brief, art_dict, brand_voice)
    effective_brief = plan_ctx["effective"]
    tone_profile = plan_ctx["tone_profile"]
    lang = plan_ctx["lang"]
    auto_plan_public = {
        "detected_format": plan_ctx["plan"]["detected_format"],
        "detected_format_id": plan_ctx["plan"]["detected_format_id"],
        "recommended_tone_id": plan_ctx["plan"]["recommended_tone_id"],
        "reason": plan_ctx["plan"]["reason"],
        "confidence": plan_ctx["plan"]["confidence"],
        "format_auto": plan_ctx["format_auto"],
        "tone_auto": plan_ctx["tone_auto"],
        "tone_source": plan_ctx["tone_source"],
        "tone_id": tone_profile.get("id", ""),
    }
    style_ctx = _resolve_style(
        f"{topic}\n{notes}".strip(), req.use_style, req.style_top_k,
        req.style_library, req.style_min_score)
    profile_summary = summarize_profile(style_ctx["profile"], lang)
    expected_length = effective_brief.get("length", "")
    instruction = (f"围绕主题「{topic}」独立创作一篇草稿；"
                   + ("素材要点是事实边界。" if notes else "无素材，背景说法需人工核实。"))
    prompt_messages = _build_compose_messages(
        topic, notes, style_ctx["examples"], effective_brief,
        effective_brief.get("output_language", "zh"), style_ctx["status"],
        style_ctx["profile"], style_ctx["confidence"], tone_profile, brand_voice)
    structured = _rewrite_with_api(art_dict, prompt_messages, expected_length,
                                   usage_type="compose")
    content = str(structured.get("ai_rewritten_article") or "").strip()
    quality = _draft_quality(content, structured, style_ctx, profile_summary)
    brand_voice_preview = _brand_voice_preview(
        brand_voice, tone_profile, style_ctx["confidence"], lang)

    # 生成成功 → 文章入池并标记已确认，让草稿在审核页可溯源。
    state.store.add_candidates([article])
    state.store.save_article(article.id)
    rewrite_result = {
        "content": content,
        "title": structured.get("suggested_title", ""),
        "structured": structured,
        "model": settings.rewrite_model,
        "instruction": instruction,
        "structured_brief": effective_brief,
        "auto_plan": auto_plan_public,
        "tone_profile": tone_profile,
        "brand_voice": brand_voice_preview,
        "style_library": req.style_library,
        "style_status": style_ctx["status"],
        "style_confidence": style_ctx["confidence"],
        "style_profile_summary": profile_summary,
        "style_diagnostics": style_ctx["diagnostics"],
        "style_min_score": req.style_min_score,
        "quality": quality,
        "prompt_version": "compose-json-v1",
        "prompt_messages": prompt_messages,
        "style_examples": style_ctx["examples"],
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    state.store.set_rewrite(article.id, rewrite_result)
    draft = state.draft_store.create(
        art_dict,
        content,
        settings.rewrite_model,
        instruction,
        style_ctx["examples"],
        automation={
            "prompt_version": "compose-json-v1",
            "prompt_messages": prompt_messages,
            "structured": structured,
            "structured_brief": effective_brief,
            "auto_plan": auto_plan_public,
            "tone_profile": tone_profile,
            "brand_voice": brand_voice_preview,
            "style_library": req.style_library,
            "style_status": style_ctx["status"],
            "style_diagnostics": style_ctx["diagnostics"],
            "quality": quality,
        },
    )
    return {"article_id": article.id, "rewrite": rewrite_result, "draft": draft}


def _rewrite_req_from_batch(req: BatchRewriteReq, article_id: str) -> RewriteReq:
    return RewriteReq(
        article_id=article_id,
        instruction=req.instruction,
        use_style=req.use_style,
        style_top_k=req.style_top_k,
        style_min_score=req.style_min_score,
        style_library=req.style_library,
        structured=req.structured,
    )
