"""轻量、确定性的“自动识别”与“语气库”。

设计原则：
- 不调用任何 LLM / 外部 API：纯关键词打分，输入相同则输出相同，可重复、可测试。
- 两件事：
  1. infer_plan：根据文章标题/正文/来源，推断输出类型(format)、读者、角度、篇幅、推荐语气。
  2. 语气库 TONE_PRESETS：8 个可见预设，带说明、适合场景、提示词指令片段，可被自动推荐
     也可被用户手动选择；最终都会把“语气库说明”注入重写提示词。

main.py 负责编排：把 structured 里为空/auto 的字段用推断结果补全，并保证
/rewrite/brief 预览与真正 /rewrite 生成走同一套结果。
"""
from __future__ import annotations

import re


# ---------------------------------------------------------------------------
# 语气库（Tone library）：8 个预设。每个含 id、中英文名、说明、适合场景、提示词片段。
# ---------------------------------------------------------------------------
TONE_PRESETS: list[dict] = [
    {
        "id": "pro-direct",
        "zh": "专业、直接、克制", "en": "Professional, direct, restrained",
        "desc_zh": "用词精确，结论先行，不堆形容词。",
        "desc_en": "Precise wording, conclusion first, no filler adjectives.",
        "scene_zh": "商业资讯、企业动态、面向专业读者的稿件。",
        "scene_en": "Business news, company updates, copy for professional readers.",
        "prompt_zh": "语气专业、直接、克制：结论先行，句子干净有力，避免夸张修辞与空泛形容词，用具体事实支撑判断。",
        "prompt_en": "Professional, direct, restrained: lead with the conclusion, keep sentences clean and firm, avoid hype and empty adjectives, back every judgement with concrete facts.",
    },
    {
        "id": "neutral",
        "zh": "中立、客观", "en": "Neutral, objective",
        "desc_zh": "只陈述事实，不带立场，平衡呈现各方。",
        "desc_en": "State facts only, take no side, balance all parties.",
        "scene_zh": "突发新闻、政策报道、需要中立口径的内容。",
        "scene_en": "Breaking news, policy coverage, content that needs a neutral voice.",
        "prompt_zh": "语气中立客观：以事实为主，不站队、不评判，必要时平衡呈现不同方观点，避免情绪化措辞。",
        "prompt_en": "Neutral and objective: stick to facts, take no side, balance differing views where relevant, avoid emotive wording.",
    },
    {
        "id": "casual",
        "zh": "轻松、口语", "en": "Relaxed, conversational",
        "desc_zh": "像和朋友聊天，短句、口语、有节奏。",
        "desc_en": "Like chatting with a friend: short, spoken, rhythmic sentences.",
        "scene_zh": "生活方式、社媒帖文、轻量话题。",
        "scene_en": "Lifestyle, social posts, light topics.",
        "prompt_zh": "语气轻松口语：像和朋友聊天，多用短句和日常词，可以带一点幽默，但不牺牲信息准确。",
        "prompt_en": "Relaxed and conversational: write like talking to a friend, use short everyday sentences, a touch of humour is fine, but never at the cost of accuracy.",
    },
    {
        "id": "energetic",
        "zh": "热情、有感染力", "en": "Energetic, persuasive",
        "desc_zh": "有温度有能量，调动读者情绪。",
        "desc_en": "Warm and energetic, moves the reader.",
        "scene_zh": "产品发布、里程碑、活动与品牌故事。",
        "scene_en": "Product launches, milestones, events and brand stories.",
        "prompt_zh": "语气热情、有感染力：传递能量与画面感，用有力的动词带动节奏，但情绪必须落在真实事实上，不空喊口号。",
        "prompt_en": "Energetic and persuasive: convey energy and vivid imagery, drive the rhythm with strong verbs, but anchor every emotion in real facts — no empty slogans.",
    },
    {
        "id": "analytical",
        "zh": "分析型、数据驱动", "en": "Analytical, data-driven",
        "desc_zh": "用数据和逻辑说话，强调因果与量级。",
        "desc_en": "Argues with data and logic, stresses causality and magnitude.",
        "scene_zh": "财经市场、行业分析、数据型报道。",
        "scene_en": "Finance and markets, industry analysis, data-heavy reporting.",
        "prompt_zh": "语气分析、数据驱动：以数字和因果链条展开，量化影响与规模，先给关键数据再给解读，避免无依据的断言。",
        "prompt_en": "Analytical and data-driven: build on numbers and causal chains, quantify impact and scale, give key data before interpretation, avoid unfounded claims.",
    },
    {
        "id": "founder",
        "zh": "创业者视角、行动导向", "en": "Founder view, action-oriented",
        "desc_zh": "站在创业者角度，强调可执行的启示。",
        "desc_en": "Takes the founder's seat, stresses actionable takeaways.",
        "scene_zh": "创业、产品、增长、小企业话题。",
        "scene_en": "Startups, product, growth, small-business topics.",
        "prompt_zh": "语气创业者视角、行动导向：从“这对创业者意味着什么、能怎么做”切入，提炼可执行的启示与取舍，务实不打鸡血。",
        "prompt_en": "Founder view, action-oriented: frame around \"what this means for founders and what to do\", distil actionable takeaways and trade-offs, stay pragmatic, no cheerleading.",
    },
    {
        "id": "investor",
        "zh": "投资人视角、风险收益", "en": "Investor view, risk-reward",
        "desc_zh": "关注风险与回报、护城河与下行。",
        "desc_en": "Focuses on risk vs reward, moats and downside.",
        "scene_zh": "投融资、并购、估值、资本市场。",
        "scene_en": "Funding, M&A, valuation, capital markets.",
        "prompt_zh": "语气投资人视角：用风险—回报框架分析，关注护城河、下行风险与回报量级，给出审慎而非情绪化的判断。",
        "prompt_en": "Investor view: analyse with a risk-reward frame, weigh the moat, downside risk and magnitude of return, give a measured rather than emotional judgement.",
    },
    {
        "id": "explainer",
        "zh": "科普解释型、清楚耐心", "en": "Explainer, clear and patient",
        "desc_zh": "把复杂概念讲清楚，循序渐进。",
        "desc_en": "Makes complex ideas clear, step by step.",
        "scene_zh": "科技、AI、科研、需要解释门槛的主题。",
        "scene_en": "Tech, AI, research, topics with a knowledge barrier.",
        "prompt_zh": "语气科普解释：把专业概念拆成普通读者能懂的语言，先给直觉再给细节，必要时用类比，耐心清楚不卖弄术语。",
        "prompt_en": "Explainer voice: break expert concepts into plain language, give intuition before detail, use analogies when helpful, stay patient and clear without showing off jargon.",
    },
]

PRESET_BY_ID: dict[str, dict] = {p["id"]: p for p in TONE_PRESETS}

# tone / format 的“自动”哨兵值：命中即表示“交给自动识别”。
_AUTO_TOKENS = {
    "", "auto", "自动", "自动识别", "自动检测", "自动匹配", "自动推荐",
    "auto detect", "auto-detect", "autodetect", "recommended", "推荐", "default",
}


def is_auto(value: str | None) -> bool:
    return (value or "").strip().lower() in _AUTO_TOKENS


def preset_name(preset: dict, lang: str) -> str:
    return preset.get("en" if lang == "en" else "zh", "")


def preset_field(preset: dict, key: str, lang: str) -> str:
    return preset.get(f"{key}_{'en' if lang == 'en' else 'zh'}", "")


def public_preset(preset: dict, lang: str) -> dict:
    """对外暴露给前端/提示词的精简语气画像。"""
    return {
        "id": preset.get("id", ""),
        "name": preset_name(preset, lang),
        "name_zh": preset.get("zh", ""),
        "name_en": preset.get("en", ""),
        "desc": preset_field(preset, "desc", lang),
        "scene": preset_field(preset, "scene", lang),
        "guidance": preset_field(preset, "prompt", lang),
    }


def tone_presets_public(lang: str) -> list[dict]:
    return [public_preset(p, lang) for p in TONE_PRESETS]


def _synthetic_preset(tone_str: str, lang: str) -> dict:
    """用户填了自定义语气字符串（不在预设里）时，包一层，保证提示词仍有明确指令。"""
    tone_str = tone_str.strip()
    if lang == "en":
        guidance = f"Hold the tone \"{tone_str}\" consistently across the whole piece while keeping facts accurate."
        desc = "Custom tone provided by you."
        scene = "Manual override."
    else:
        guidance = f"全篇保持语气「{tone_str}」，在准确传达事实的前提下贯彻这一语气。"
        desc = "你手动填写的自定义语气。"
        scene = "手动指定。"
    return {
        "id": "custom", "zh": tone_str, "en": tone_str,
        "desc_zh": desc, "desc_en": desc, "scene_zh": scene, "scene_en": scene,
        "prompt_zh": guidance, "prompt_en": guidance,
    }


def resolve_tone(tone_id: str | None, tone_str: str | None,
                 recommended_id: str, lang: str) -> tuple[dict, str]:
    """决定本次语气。返回 (preset, source)。

    source: "chosen"=用户手动选的预设；"custom"=用户填的自定义字符串；"auto"=用推荐。
    优先级：明确 tone_id > 明确 tone 字符串 > 推荐。
    """
    tid = (tone_id or "").strip().lower()
    if tid and not is_auto(tid) and tid in PRESET_BY_ID:
        return PRESET_BY_ID[tid], "chosen"
    ts = (tone_str or "").strip()
    if ts and not is_auto(ts):
        matched = _match_preset_by_name(ts)
        if matched:
            return matched, "chosen"
        return _synthetic_preset(ts, lang), "custom"
    return PRESET_BY_ID.get(recommended_id, PRESET_BY_ID["pro-direct"]), "auto"


def _match_preset_by_name(value: str) -> dict | None:
    norm = value.strip().lower()
    for p in TONE_PRESETS:
        if norm in (p["id"].lower(), p["zh"].lower(), p["en"].lower()):
            return p
    return None


# ---------------------------------------------------------------------------
# 输出类型（archetype）推断：每个 archetype 决定 format / 推荐语气 / 读者 / 角度 / 篇幅档。
# ---------------------------------------------------------------------------
ARCHETYPES: dict[str, dict] = {
    "markets": {
        "fmt_zh": "市场快讯", "fmt_en": "Market briefing", "tone": "analytical", "size": "short",
        "aud_zh": "关注市场的投资者与商业读者", "aud_en": "market-watching investors and business readers",
        "angle_zh": "数字背后的市场信号与影响", "angle_en": "the market signal behind the numbers",
        "label_zh": "市场/财经信号", "label_en": "market & finance signals",
    },
    "news": {
        "fmt_zh": "新闻简报", "fmt_en": "News briefing", "tone": "neutral", "size": "short",
        "aud_zh": "关注时事的普通读者", "aud_en": "general news readers",
        "angle_zh": "事件本身与对读者的直接影响", "angle_en": "what happened and why it matters",
        "label_zh": "时事/报道信号", "label_en": "news & reporting signals",
    },
    "deepdive": {
        "fmt_zh": "深度分析", "fmt_en": "Deep-dive analysis", "tone": "analytical", "size": "long",
        "aud_zh": "行业从业者与决策者", "aud_en": "industry insiders and decision-makers",
        "angle_zh": "拆解趋势的成因与走向", "angle_en": "what's driving the trend and where it goes",
        "label_zh": "分析/趋势信号", "label_en": "analysis & trend signals",
    },
    "founder": {
        "fmt_zh": "创业者商业短文", "fmt_en": "Founder brief", "tone": "founder", "size": "medium",
        "aud_zh": "创业者与产品团队", "aud_en": "founders and product teams",
        "angle_zh": "对创业者的可执行启示", "angle_en": "the actionable takeaway for founders",
        "label_zh": "创业/产品信号", "label_en": "startup & product signals",
    },
    "investor": {
        "fmt_zh": "投资视角分析", "fmt_en": "Investor analysis", "tone": "investor", "size": "medium",
        "aud_zh": "投资人与分析师", "aud_en": "investors and analysts",
        "angle_zh": "风险与回报的权衡", "angle_en": "the risk-reward trade-off",
        "label_zh": "投融资/资本信号", "label_en": "funding & capital signals",
    },
    "science": {
        "fmt_zh": "科普解读", "fmt_en": "Explainer", "tone": "explainer", "size": "long",
        "aud_zh": "对科技好奇的大众读者", "aud_en": "curious general readers",
        "angle_zh": "把复杂概念讲清楚", "angle_en": "making the complex idea clear",
        "label_zh": "科技/科研信号", "label_en": "tech & research signals",
    },
    "social": {
        "fmt_zh": "社媒帖文", "fmt_en": "Social post", "tone": "casual", "size": "short",
        "aud_zh": "社媒上的轻量读者", "aud_en": "casual social readers",
        "angle_zh": "一句话抓住读者的点", "angle_en": "the hook that grabs readers",
        "label_zh": "生活/社媒信号", "label_en": "lifestyle & social signals",
    },
    "announce": {
        "fmt_zh": "动态速递", "fmt_en": "Announcement post", "tone": "energetic", "size": "short",
        "aud_zh": "关注品牌与行业动态的读者", "aud_en": "brand and industry followers",
        "angle_zh": "这件事为什么值得关注", "angle_en": "why this milestone matters",
        "label_zh": "发布/里程碑信号", "label_en": "launch & milestone signals",
    },
    "general": {
        "fmt_zh": "中文商业短文", "fmt_en": "Business brief", "tone": "pro-direct", "size": "medium",
        "aud_zh": "商业读者和创业者", "aud_en": "business readers and founders",
        "angle_zh": "事件对行业与读者的实际影响", "angle_en": "the real-world impact",
        "label_zh": "通用商业信号", "label_en": "general business",
    },
}

# 篇幅档 → 具体长度区间（值要能被 main._parse_length_range 解析；en 用 words，zh 用字符）。
LENGTH_BY_SIZE = {
    "short": {"zh": "300-500 中文字符", "en": "250-450 words"},
    "medium": {"zh": "600-900 中文字符", "en": "500-750 words"},
    "long": {"zh": "1100-1500 中文字符", "en": "900-1300 words"},
}

# 关键词表：英文用词边界匹配（避免 ai/fed 误命中 said/federal），中文用子串匹配。
KEYWORDS: dict[str, list[str]] = {
    "markets": [
        "stock", "stocks", "shares", "share price", "market", "markets", "s&p", "nasdaq",
        "dow", "fed", "federal reserve", "earnings", "rate", "rates", "inflation", "yield",
        "yields", "index", "points", "gdp", "dollar", "treasury", "bond", "bonds",
        "wall street", "rally", "selloff", "sell-off", "dividend", "etf", "tariff",
        "interest rate", "rebalancing", "ftse", "russell", "futures", "commodal", "股市",
        "市场", "美联储", "通胀", "财报", "指数",
    ],
    "news": [
        "announced", "announces", "reports", "according to", "reuters", "breaking",
        "government", "policy", "court", "lawsuit", "election", "president", "senate",
        "ban", "bans", "ruling", "regulator", "investigation", "新闻", "政策", "监管",
    ],
    "deepdive": [
        "why", "how", "analysis", "strategy", "future", "outlook", "trend", "trends",
        "the rise of", "lessons", "lesson", "playbook", "framework", "what it means",
        "behind", "inside", "the truth", "case study", "deep dive", "rethinking",
        "深度", "趋势", "为什么", "如何", "复盘",
    ],
    "founder": [
        "startup", "startups", "founder", "founders", "entrepreneur", "entrepreneurs",
        "launch", "launches", "launching", "building", "bootstrapped", "scale",
        "scaling", "small business", "side hustle", "solopreneur", "hustle", "ceo",
        "grow your", "your business", "leaders", "leadership", "创业", "创始人", "增长",
    ],
    "investor": [
        "vc", "venture", "venture capital", "investor", "investors", "valuation", "fund",
        "funds", "funding", "portfolio", "bet", "bets", "acquire", "acquires",
        "acquisition", "merger", "stake", "deal", "deals", "billion", "private equity",
        "buyout", "invests", "investment", "ipo", "raised", "raises", "seed round",
        "series a", "投资", "估值", "融资", "并购",
    ],
    "science": [
        "ai", "artificial intelligence", "machine learning", "model", "models",
        "research", "study", "studies", "scientists", "breakthrough", "quantum", "chip",
        "chips", "climate", "explained", "how it works", "algorithm", "robot", "space",
        "nasa", "biotech", "vaccine", "semiconductor", "人工智能", "研究", "科普",
    ],
    "social": [
        "wordle", "puzzle", "hints", "answer", "quiz", "game", "tips", "tricks",
        "top 10", "viral", "tiktok", "instagram", "meme", "horoscope", "recipe",
        "weekend", "gift guide", "things you", "watch", "streaming",
        "netflix", "season", "episode", "episodes", "rotten tomatoes", "show",
        "series", "movie", "film", "wwe", "champions", "results",
    ],
    "announce": [
        "wins", "award", "awards", "celebrates", "joins", "record", "milestone",
        "unveils", "reveals", "debut", "first-ever", "record-breaking", "honored",
        "named", "partnership", "festival", "concert", "boost", "delivers",
    ],
}


def _compile(kw: str) -> tuple[str, re.Pattern | None]:
    if any(ord(ch) > 0x2E7F for ch in kw):  # 含 CJK → 子串匹配
        return kw, None
    return kw, re.compile(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])")


_COMPILED: dict[str, list[tuple[str, re.Pattern | None]]] = {
    arch: [_compile(kw) for kw in kws] for arch, kws in KEYWORDS.items()
}

# 来源域名 → archetype 权重加成。来源只能做弱参考，不能压过标题/正文内容。
SOURCE_BOOSTS: dict[str, dict[str, float]] = {
    "marketwatch": {"markets": 3.0},
    "cnbc": {"markets": 1.5, "news": 1.0},
    "entrepreneur": {"founder": 3.5},
    "forbes": {"investor": 0.2, "deepdive": 0.3},
    "techcrunch": {"founder": 1.5, "science": 1.0},
    "bloomberg": {"markets": 1.5, "investor": 1.0},
}


def _hit(pattern: re.Pattern | None, kw: str, text: str) -> bool:
    if not text:
        return False
    if pattern is None:
        return kw in text
    return bool(pattern.search(text))


def _score_archetypes(article: dict) -> tuple[dict[str, float], dict[str, list[str]]]:
    """对一篇文章/一组文本做 archetype 关键词打分。infer_plan 与品牌声音共用。

    标题命中权重 2，正文命中权重 1，来源域名按 SOURCE_BOOSTS 加权。
    纯确定性：相同输入 → 相同输出。
    """
    title = str((article or {}).get("title", "") or "")
    summary = str((article or {}).get("summary", "") or (article or {}).get("full_text", "") or "")
    source = str((article or {}).get("source", "") or "")
    title_l = title.lower()
    body_l = summary[:1500].lower()
    source_l = source.lower()

    scores: dict[str, float] = {arch: 0.0 for arch in ARCHETYPES}
    matched: dict[str, list[str]] = {arch: [] for arch in ARCHETYPES}
    for arch, compiled in _COMPILED.items():
        for kw, pattern in compiled:
            if _hit(pattern, kw, title_l):
                scores[arch] += 2.0
                matched[arch].append(kw)
            elif _hit(pattern, kw, body_l):
                scores[arch] += 1.0
                matched[arch].append(kw)
    for frag, boosts in SOURCE_BOOSTS.items():
        if frag in source_l:
            for arch, weight in boosts.items():
                scores[arch] += weight
                if frag not in matched[arch]:
                    matched[arch].append(f"source:{frag}")
    return scores, matched


def rank_voice_tones(article: dict) -> tuple[str, list[str]]:
    """给一套品牌声音（用其代表样本拼成的伪文章）推断默认语气 + 允许语气白名单。

    用 archetype 打分把内容信号映射到语气：得分为正的 archetype 依次取其语气，
    去重后第一个作为 default，前若干个作为 allowed_tone_ids。完全确定性，不调用 LLM。
    无任何信号时回退到一组稳妥的中性/专业语气，保证白名单永不为空。
    """
    scores, _ = _score_archetypes(article or {})
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    tones: list[str] = []
    for arch, score in ranked:
        if score <= 0:
            continue
        tid = ARCHETYPES[arch]["tone"]
        if tid not in tones:
            tones.append(tid)
    if not tones:
        return "pro-direct", ["pro-direct", "neutral", "analytical"]
    default = tones[0]
    allowed = tones[:4]
    # 默认语气一定在白名单里（理论上已满足，保险起见）。
    if default not in allowed:
        allowed.insert(0, default)
    return default, allowed


def infer_plan(article: dict, lang: str) -> dict:
    """纯关键词打分推断输出类型与推荐语气。输入相同 → 输出相同。"""
    scores, matched = _score_archetypes(article or {})

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_arch, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    if best_score <= 0:
        best_arch, best_score = "general", 0.0

    if best_score <= 0:
        confidence = 0.35
    else:
        confidence = min(0.92, 0.5 + 0.07 * best_score + 0.05 * max(0.0, best_score - second_score))
    confidence = round(confidence, 2)

    arch = ARCHETYPES[best_arch]
    tone_id = arch["tone"]
    tone_preset = PRESET_BY_ID[tone_id]
    signals = [s for s in matched[best_arch] if not s.startswith("source:")][:3]
    source_hit = next((s for s in matched[best_arch] if s.startswith("source:")), "")

    fmt = arch["fmt_en"] if lang == "en" else arch["fmt_zh"]
    label = arch["label_en"] if lang == "en" else arch["label_zh"]
    reason = _reason(lang, label, signals, source_hit, fmt,
                     preset_name(tone_preset, lang), best_score)

    return {
        "detected_format": fmt,
        "detected_format_id": best_arch,
        "recommended_tone": preset_name(tone_preset, lang),
        "recommended_tone_id": tone_id,
        "recommended_length": LENGTH_BY_SIZE[arch["size"]]["en" if lang == "en" else "zh"],
        "recommended_audience": arch["aud_en"] if lang == "en" else arch["aud_zh"],
        "recommended_angle": arch["angle_en"] if lang == "en" else arch["angle_zh"],
        "reason": reason,
        "confidence": confidence,
        "signals": signals,
    }


def _reason(lang: str, label: str, signals: list[str], source_hit: str,
            fmt: str, tone_name: str, best_score: float) -> str:
    src_frag = source_hit.split(":", 1)[1] if source_hit else ""
    if lang == "en":
        if best_score <= 0:
            return f"No strong signal found — defaulting to \"{fmt}\" with a \"{tone_name}\" tone."
        sig = ", ".join(signals) if signals else "topic context"
        src = f" plus the source ({src_frag})" if src_frag else ""
        return (f"Detected {label} ({sig}){src}, so the output type is \"{fmt}\" "
                f"and the recommended tone is \"{tone_name}\".")
    if best_score <= 0:
        return f"未发现强信号，按通用「{fmt}」处理，推荐语气「{tone_name}」。"
    sig = "、".join(signals) if signals else "主题语境"
    src = f"，并结合来源（{src_frag}）" if src_frag else ""
    return (f"检测到{label}（{sig}）{src}，推断输出类型为「{fmt}」，"
            f"推荐语气「{tone_name}」。")
