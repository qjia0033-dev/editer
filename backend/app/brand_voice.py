"""Brand Voice 资产层：把已有的风格样本库蒸馏成一套可读、可注入的"品牌声音"。

设计原则（参考 Writer/Jasper、Glean、Feedly 的产品蒸馏，但不训练模型）：
- 一套 Brand Voice 对应一个现有样本库（library id = 样本的 source 名）。
- 全部字段由"现有样本 + 规则画像 + 语气库"确定性推导，绝不调用 LLM、绝不编造。
- 区分 voice（你是谁，持久）/ tone（这篇怎么说，情境）/ audience（写给谁）。
- readiness 由样本数 + 画像完整度共同决定，给非技术用户中英文标签。

main.py 负责编排：列表/详情/测试接口，以及在重写时把 do/don't、词汇、读者注入提示词，
并让自动语气推荐尽量落在该声音的 allowed_tone_ids 内。
"""
from __future__ import annotations

from . import auto_plan
from .style_store import summarize_profile

# 词汇白名单展示时再过滤掉的功能词/缩写碎片（common_terms 是按词频统计的，
# 会混入 re/my 这类碎片）。只影响"标志词汇"展示，不影响底层画像。
_VOCAB_NOISE = {
    "re", "my", "ll", "ve", "im", "id", "youre", "dont", "thats", "isnt",
    "before", "through", "very", "really", "into", "about", "lot",
}

_ALL_ID = "__all__"


def _localize(lang: str) -> str:
    return "en" if str(lang).lower() == "en" else "zh"


def _clip(value: str | None, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _friendly_name(library_name: str | None, lang: str) -> str:
    if not library_name or library_name == _ALL_ID:
        return "全部样本" if lang == "zh" else "All samples"
    cleaned = library_name.replace("-", " ").replace("_", " ").strip()
    return " ".join(part[:1].upper() + part[1:] for part in cleaned.split()) or library_name


def _pace(language_hint: str, avg_sentence_length: float) -> str:
    """句长档：与 style_store._tone_summary 的阈值保持一致。"""
    if language_hint == "en":
        if avg_sentence_length < 14:
            return "short"
        if avg_sentence_length > 24:
            return "long"
    else:
        if avg_sentence_length and avg_sentence_length < 22:
            return "short"
        if avg_sentence_length > 45:
            return "long"
    return "medium"


def _unit_label(language_hint: str, lang: str) -> str:
    if language_hint == "en":
        return "words" if lang == "en" else "词"
    return "chars" if lang == "en" else "字"


# 标点习惯阈值（每 1000 字符出现率）：超过即认为是这套声音的标志性用法。
_PUNCT_RULES = [
    ("dash", 1.5, "常用破折号补充说明", "use dashes for asides"),
    ("colon", 1.5, "常用冒号引出要点或清单", "use colons to introduce points or lists"),
    ("question", 1.0, "常用设问引导读者", "use rhetorical questions to engage readers"),
    ("semicolon", 0.8, "用分号连接并列从句", "link clauses with semicolons"),
    ("ellipsis", 0.5, "用省略号留出余味", "use ellipses for trailing thoughts"),
    ("exclaim", 0.5, "偶尔用感叹号强调", "use occasional exclamation for emphasis"),
]


def _punct_habits(punctuation_profile: dict, lang: str) -> list[tuple[str, str]]:
    out = []
    for key, threshold, zh, en in _PUNCT_RULES:
        if float((punctuation_profile or {}).get(key, 0) or 0) >= threshold:
            out.append((zh, en))
    return out


def _vocabulary_prefer(profile: dict) -> list[str]:
    raw = (profile or {}).get("common_terms") or (profile or {}).get("common_words") or []
    terms: list[str] = []
    for item in raw:
        term = item.get("term") if isinstance(item, dict) else str(item)
        term = (term or "").strip()
        if not term or term.lower() in _VOCAB_NOISE:
            continue
        terms.append(term)
    return terms[:12]


def _vocabulary_avoid(profile: dict, docs: list[dict]) -> list[str]:
    """避免词初期为空；只在样本里显式带了 metadata.vocab_avoid 时才读，不编造。"""
    avoid: list[str] = []
    for doc in docs:
        meta = doc.get("metadata") if isinstance(doc, dict) else None
        if isinstance(meta, dict):
            for term in meta.get("vocab_avoid") or []:
                term = str(term or "").strip()
                if term and term not in avoid:
                    avoid.append(term)
    return avoid


def _readiness(sample_count: int, profile: dict, lang: str) -> dict:
    """就绪度：样本数定基线，画像不完整则下调。给中英文 label + 0-1 分数。"""
    has_profile = bool(profile) and bool(profile.get("common_terms")) \
        and float(profile.get("avg_sentence_length") or 0) > 0
    if sample_count <= 0:
        level = "empty"
    elif sample_count <= 2:
        level = "needs_samples"
    elif sample_count <= 6:
        level = "usable"
    else:
        level = "strong"
    # 画像不完整：即便样本数够，也不给"可用/稳定"，避免高估。
    if level in ("usable", "strong") and not has_profile:
        level = "needs_samples"

    meta = {
        "empty": ("尚无样本", "No samples yet",
                  "导入几篇代表作即可蒸馏出声音", "Import a few sample articles to distill a voice", 0.0),
        "needs_samples": ("样本偏少", "Needs more samples",
                          "再补几篇代表作，声音会更稳", "Add a few more samples for a steadier voice", 0.3),
        "usable": ("可用", "Usable",
                   "样本已足够支撑日常写作", "Enough samples for everyday drafting", 0.65),
        "strong": ("稳定", "Strong",
                   "样本充足，声音稳定可靠", "Plenty of samples; the voice is stable", 1.0),
    }[level]
    return {
        "level": level,
        "label": meta[0] if lang == "zh" else meta[1],
        "label_zh": meta[0],
        "label_en": meta[1],
        "hint": meta[2] if lang == "zh" else meta[3],
        "score": meta[4],
        "pct": round(meta[4] * 100),
    }


def _do_rules(profile: dict, tone_preset: dict, lang: str) -> list[str]:
    if not profile:
        # 无画像：只给与默认语气一致的安全规则。
        desc = auto_plan.preset_field(tone_preset, "desc", lang)
        name = auto_plan.preset_name(tone_preset, lang)
        if lang == "en":
            return [f"Hold the \"{name}\" tone: {desc}", "Lead with the point in the first sentence."]
        return [f"保持「{name}」的基调：{desc}", "开门见山，第一句就给读者重点。"]

    rules: list[str] = []
    language_hint = profile.get("language_hint", "")
    avg_sent = profile.get("avg_sentence_length") or 0
    avg_para = profile.get("avg_paragraph_length") or 0
    unit = _unit_label(language_hint, lang)
    pace = _pace(language_hint, avg_sent)

    if lang == "en":
        if pace == "short":
            rules.append(f"Keep sentences short and punchy (~{avg_sent} {unit}), one idea each.")
        elif pace == "long":
            rules.append(f"Favour longer, information-dense sentences (~{avg_sent} {unit}).")
        else:
            rules.append(f"Keep sentences around ~{avg_sent} {unit}; vary long and short for rhythm.")
    else:
        if pace == "short":
            rules.append(f"句子短促有力（约 {avg_sent}{unit}），一句一个重点。")
        elif pace == "long":
            rules.append(f"善用信息密度高的长句（约 {avg_sent}{unit}）。")
        else:
            rules.append(f"句长适中（约 {avg_sent}{unit}），长短句交替形成节奏。")

    openings = profile.get("opening_patterns") or []
    if openings:
        sample = _clip(openings[0], 46)
        rules.append(f"Open straight on point, like: \"{sample}\"" if lang == "en"
                     else f"开头直接切入，像样本那样：「{sample}」")
    else:
        rules.append("Lead with the point in the first sentence."
                     if lang == "en" else "开门见山，第一句就给读者重点。")

    for zh, en in _punct_habits(profile.get("punctuation_profile") or {}, lang)[:2]:
        rules.append(en[0].upper() + en[1:] + "." if lang == "en" else zh + "。")

    terms = _vocabulary_prefer(profile)[:5]
    if terms:
        joined = ", ".join(terms) if lang == "en" else "、".join(terms)
        rules.append(f"Weave in the brand's frequent terms naturally: {joined}."
                     if lang == "en" else f"自然融入品牌高频词：{joined}。")

    name = auto_plan.preset_name(tone_preset, lang)
    desc = auto_plan.preset_field(tone_preset, "desc", lang)
    rules.append(f"Hold the \"{name}\" tone: {desc}" if lang == "en"
                 else f"保持「{name}」的基调：{desc}")
    return rules[:6]


def _dont_rules(profile: dict, tone_preset: dict, lang: str) -> list[str]:
    rules: list[str] = []
    rules.append("Don't invent facts, numbers or quotes that aren't in the source."
                 if lang == "en" else "不杜撰原文没有的事实、数字或引述。")

    language_hint = (profile or {}).get("language_hint", "")
    avg_sent = (profile or {}).get("avg_sentence_length") or 0
    pace = _pace(language_hint, avg_sent) if profile else "medium"
    if pace == "short":
        rules.append("Avoid long, clause-heavy sentences that bury the point."
                     if lang == "en" else "避免冗长、从句层叠、把重点埋住的长句。")
    elif pace == "long":
        rules.append("Don't chop complex ideas into choppy fragments that lose the logic."
                     if lang == "en" else "不要把复杂信息切得太碎、丢失逻辑链。")

    tone_id = tone_preset.get("id", "")
    if tone_id in ("pro-direct", "analytical", "neutral", "investor"):
        rules.append("Avoid hype, empty adjectives and slogans."
                     if lang == "en" else "少用浮夸形容词与空洞口号。")
    elif tone_id in ("casual", "energetic"):
        rules.append("Don't turn overly formal or pile up jargon."
                     if lang == "en" else "别写得过度正式或堆砌术语。")

    exclaim = float(((profile or {}).get("punctuation_profile") or {}).get("exclaim", 0) or 0)
    if profile and exclaim < 0.2 and tone_id != "energetic":
        rules.append("Use exclamation marks sparingly."
                     if lang == "en" else "克制使用感叹号。")

    rules.append("Don't copy sample sentences or structure verbatim."
                 if lang == "en" else "不照抄样本的句子或段落结构。")
    return rules[:5]


def _rep_article(docs: list[dict], library_name: str | None) -> dict:
    """把库里的样本拼成一篇"代表作"，用于确定性推断语气白名单与默认读者。"""
    titles = " ".join(str(d.get("title") or "") for d in docs[:20])
    bodies = " ".join(str(d.get("summary") or d.get("full_text") or "") for d in docs[:20])
    return {"title": titles, "summary": bodies[:4000], "source": library_name or ""}


def _voice_sentence(profile: dict, tone_preset: dict, lang: str) -> str:
    name = auto_plan.preset_name(tone_preset, lang)
    desc = auto_plan.preset_field(tone_preset, "desc", lang)
    language_hint = (profile or {}).get("language_hint", "")
    lang_label = {
        "en": {"zh": "英文", "en": "English"},
        "zh": {"zh": "中文", "en": "Chinese"},
    }.get(language_hint, {"zh": "中英混合", "en": "bilingual"})[lang]
    terms = _vocabulary_prefer(profile)[:5]
    if lang == "en":
        base = f"A {lang_label} writing voice anchored in a \"{name}\" tone: {desc}"
        if terms:
            base += f" It tends to write about {', '.join(terms)}."
        return base
    base = f"一套{lang_label}写作声音，以「{name}」为基调：{desc}"
    if terms:
        base += f" 常聚焦{'、'.join(terms)}等主题。"
    return base


def _style_sentence(profile: dict, lang: str) -> str:
    if not profile:
        return "Neutral editorial structure." if lang == "en" else "中性主编式结构。"
    language_hint = profile.get("language_hint", "")
    avg_sent = profile.get("avg_sentence_length") or 0
    avg_para = profile.get("avg_paragraph_length") or 0
    unit = _unit_label(language_hint, lang)
    habits = _punct_habits(profile.get("punctuation_profile") or {}, lang)
    if lang == "en":
        s = f"Sentences ~{avg_sent} {unit}, paragraphs ~{avg_para} {unit}."
        if habits:
            s += " Signature punctuation: " + ", ".join(h[1] for h in habits) + "."
        return s
    s = f"句长约 {avg_sent}{unit}，段落约 {avg_para}{unit}。"
    if habits:
        s += " 标志标点：" + "、".join(h[0] for h in habits) + "。"
    return s


def _tone_sentence(tone_preset: dict, lang: str) -> str:
    name = auto_plan.preset_name(tone_preset, lang)
    desc = auto_plan.preset_field(tone_preset, "desc", lang)
    return f"{name} — {desc}" if lang == "en" else f"{name} —— {desc}"


def voice_fit_label(score: float, lang: str) -> str:
    lang = _localize(lang)
    if score >= 0.6:
        return "Strong fit" if lang == "en" else "高度贴合"
    if score >= 0.3:
        return "Moderate fit" if lang == "en" else "中等贴合"
    if score > 0:
        return "Low fit" if lang == "en" else "贴合较低"
    return "No match" if lang == "en" else "暂无匹配"


def build_voice(store, library_name: str | None, lang: str = "zh") -> dict:
    """从样本库蒸馏出一套完整的 Brand Voice 资产（已按 lang 本地化）。

    library_name=None 时跨全部样本聚合（id=__all__），用于"自动匹配全部样本"。
    """
    lang = _localize(lang)
    is_all = not library_name or library_name == _ALL_ID
    if is_all:
        docs = store.list_documents()
        profile = store.get_style_profile(None)
        voice_id = _ALL_ID
    else:
        docs = store.list_library_documents(library_name)
        profile = store.get_style_profile(library_name)
        voice_id = library_name

    sample_count = len(docs)
    updated_at = max((float(d.get("created_at") or 0) for d in docs), default=0.0)

    rep = _rep_article(docs, None if is_all else library_name)
    default_tone_id, allowed_tone_ids = auto_plan.rank_voice_tones(rep)
    tone_preset = auto_plan.PRESET_BY_ID.get(default_tone_id, auto_plan.PRESET_BY_ID["pro-direct"])
    plan = auto_plan.infer_plan(rep, lang)
    default_audience = plan.get("recommended_audience", "")

    readiness = _readiness(sample_count, profile, lang)
    vocab_prefer = _vocabulary_prefer(profile)
    vocab_avoid = _vocabulary_avoid(profile, docs)

    examples = [{
        "id": d.get("id", ""),
        "title": d.get("title", ""),
        "url": d.get("url", ""),
        "source": d.get("source", ""),
        "snippet": _clip(d.get("summary") or d.get("title"), 160),
    } for d in docs[:6]]

    return {
        "id": voice_id,
        "library": voice_id,
        "name": _friendly_name(library_name, lang),
        "purpose": "用于生成品牌一致的内容草稿" if lang == "zh" else "For drafting on-brand, consistent content",
        "version": "v1",
        "status": "active",
        "sample_count": sample_count,
        "readiness": readiness,
        "default_tone_id": default_tone_id,
        "allowed_tone_ids": allowed_tone_ids,
        "default_tone": auto_plan.public_preset(tone_preset, lang),
        "allowed_tones": [auto_plan.public_preset(auto_plan.PRESET_BY_ID[t], lang)
                          for t in allowed_tone_ids if t in auto_plan.PRESET_BY_ID],
        "default_audience": default_audience,
        "voice": _voice_sentence(profile, tone_preset, lang),
        "tone": _tone_sentence(tone_preset, lang),
        "style": _style_sentence(profile, lang),
        "vocabulary_prefer": vocab_prefer,
        "vocabulary_avoid": vocab_avoid,
        "do_rules": _do_rules(profile, tone_preset, lang),
        "dont_rules": _dont_rules(profile, tone_preset, lang),
        "examples": examples,
        "voice_profile": profile or {},
        "voice_profile_summary": summarize_profile(profile, lang),
        "updated_at": updated_at,
    }


def list_voices(store, lang: str = "zh") -> list[dict]:
    """每个现有样本库 = 一套 Brand Voice。按更新时间倒序。"""
    lang = _localize(lang)
    voices = [build_voice(store, lib.get("name"), lang) for lib in store.list_libraries()]
    return sorted(voices, key=lambda v: v.get("updated_at") or 0, reverse=True)
