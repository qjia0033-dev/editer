"""去 AI 味与润色。"""
from __future__ import annotations
import json
import re

from .. import auto_plan, fact_check, self_detector as detect_engine
from ..api_errors import ServiceError
from ..config import settings
from ..errors import RewriteValidationError
from ..schemas.texttools import HumanizeReq
from ..services import llm_call
from ..services.llm_call import _loads_model_json
from ..services.quality import _fact_anchor_warnings, _findings_for_prompt
from ..services.rewrite_parse import _as_str_list, _strict_check_failures
from ..services.style import _resolve_brand_voice
from ..services.translate import _run_translate
from ..textutil import _short_text


HUMANIZE_SCHEMA_KEYS = [
    "fact_anchors", "rewritten_text", "changes", "editor_notes", "self_check", "strict_self_check",
]


HUMANIZE_STRICT_KEYS = [
    "not_summary",
    "no_new_facts",
    "fact_anchors_preserved",
    "no_forced_length",
    "no_repetitive_wheel_spinning",
    "no_future_guessing",
    "no_template_opening",       # 删除模板开头
    "no_hollow_ending",          # 删除空泛结尾
    "triads_reduced",            # 减少三项排比
    "sentence_length_varied",    # 增加真实句长变化
]


def _build_humanize_messages(text: str, lang: str,
                             tone_profile: dict | None,
                             brand_voice: dict | None,
                             findings: list[dict] | None = None,
                             source_original: str = "") -> list[dict]:
    """人话改写提示词。

    规则来自 research/ai-humanizer-tests 的实测结论，并把自研检测本轮命中的
    句子直接喂进去（findings），让改写有明确靶子，而不是泛泛"写得像人一点"。
    source_original 是事实权威：管线里前面做过翻译时，事实以原始输入为准。
    """
    tone_guidance = (tone_profile or {}).get("guidance", "").strip()
    bv = brand_voice or {}
    if lang == "en":
        system_prompt = (
            "You are a senior line editor. Rewrite the given text so it reads like a "
            "human editor who actually understood the material wrote it — NOT by adding "
            "casual filler. Preserve every fact exactly. "
            "Return ONE valid JSON object only, no Markdown."
        )
        rules = [
            "fact_anchors: FIRST list every number, date, person, company and concrete claim in the original. These are locked — the rewrite must keep them verbatim and add none.",
            "Kill grand openings ('In today's fast-paced world...'). Start with the event, conflict, change or judgement itself.",
            "Kill hollow endings ('overall', 'in conclusion', 'the future is bright'). End on a concrete judgement or an unresolved problem.",
            "At most ONE three-item list in the whole piece. Turn 'not only A but also B' into two sentences.",
            "Vary sentence length for real: at least one sentence under 10 words and one over 25. Never three same-length sentences in a row.",
            "Cut circular repetition: if two sentences make the same point, keep the one carrying a fact and delete the other.",
            "Replace hollow verbs (empower, enhance, optimize, drive, enable) with concrete actions and specific nouns.",
            "Rewrite, do not opine: if the original already makes a judgement, make it clearer; if it does not, do not add one.",
            "Do not add examples, scenes, metaphors, numbers, causal claims, risks or conclusions that are not already in the source.",
            "rewritten_text: the full rewritten piece, roughly the same length as the original (0.6–1.4x).",
            "changes: up to 8 items of {before, after, rule} showing representative edits; before must be verbatim from the input text.",
            "editor_notes: anything a human should double-check after your rewrite.",
            "self_check: confirm every fact_anchor survived verbatim and nothing was invented.",
            "strict_self_check: an object with boolean true for " + ", ".join(HUMANIZE_STRICT_KEYS) +
            ". If any item cannot be true, rewrite again before answering.",
        ]
    else:
        system_prompt = (
            "你是一位资深中文编辑。把给定文本改写成“像真的看懂了材料的编辑写出来的人话”——"
            "不是加口语词，而是删套话、换具体、调节奏。所有事实必须原样保留。"
            "最终只输出一个合法 JSON 对象，不要 Markdown。"
        )
        rules = [
            "fact_anchors：先列出原文里全部数字、日期、人名、公司名和具体说法。这些是锁定项——改写稿必须逐字保留，也不能新增。",
            "【删模板开头】不写“在当今……背景下”“随着…的发展”“近年来”“众所周知”，直接写事件、冲突、变化或判断。",
            "【删空泛结尾】不写“总体而言”“综上所述”“展望未来”“未来已来”“彰显了…的价值”。结尾停在具体判断或没解决的问题上，宁可戛然而止。",
            "【减少三项排比】全文最多一处三项并列，有两项就只写两项；“不仅 A，更 B”拆成两句；“不是 A 而是 B”只留 B。",
            "【真实句长变化】至少有一句不超过 12 个字，也至少有一句超过 35 个字；禁止连续三句长度相近。短句必须来自原文意思，不能硬塞“真的”“就这”等无信息句。",
            "【去车轱辘话】两句说的是同一件事时，留下带事实的那句，删掉换词重说的那句。",
            "【困惑度 perplexity】具体化只允许使用原文已有的具体信息；不能编数字、场景、型号、人名、评价或比喻来制造“人味”。",
            "空动词/黑话换具体：赋能→让谁能做什么，抓手→办法，闭环→跑通一整圈，落地→真做起来，沉淀→攒下来；提升/优化/推动→改了什么就说什么。",
            "同一事物全篇同一叫法，禁止同义词轮换（该产品/这款应用/此工具）——人懒得换词。",
            "标点要有人味：破折号全文最多 1 个；括号只放吐槽私货不放术语解释。",
            "判断必须有原文依据：原文没有判断就不新增判断；禁止“必将”“势必”“可以预见”等未卜先知式表达。",
            "不新增场景描写或情绪细节：原文没有“看完报表/外卖凉了/现场如何”，改写稿也不能出现。",
            "转折藏在句中不放段首：“这方案挺好，问题是没人用。”段首转折词是提纲思维的残留。",
            "删连接词堆砌（与此同时/总体而言/进一步/从而/首先其次综上）；书面词换口语（需要→要，因此→所以，能够→能），但别肉麻。",
            "不要故意制造瑕疵、跑题或口头禅；自然感来自句式节奏和具体表达，不来自乱写。",
            "少总结多改写：不写“这表明……的重要性”；只能把原文本来已有的意思改得更清楚。",
            "元规则：检测器看的是“指纹簇”不是单点——破折号+三项排比+“彰显/标志着”+积极总结段同时出现才是自首。优先拆簇，不必赶尽杀绝，保住可读性。",
            "输出前默读一遍：一口气读不完的句子拆短，连续三句同长的改一句。",
            "rewritten_text：完整改写稿，篇幅与输入相当（0.6–1.4 倍）。",
            "changes：最多 8 条 {before, after, rule}，展示代表性修改；before 必须是输入文本里的逐字片段。",
            "editor_notes：改写后仍需人工复核的点。",
            "self_check：确认每个事实锚点逐字保留、没有编造内容。",
            "strict_self_check：必须是对象，并且 " + "、".join(HUMANIZE_STRICT_KEYS) +
            " 全部为 true。任一项做不到，就先重写，不要把失败结果交出来。",
        ]
    if tone_guidance:
        rules.append(("Hold this tone across the piece: " if lang == "en" else "全篇保持这一语气：") + tone_guidance)
    bv_do = [r for r in (bv.get("do_rules") or []) if str(r).strip()][:4]
    bv_dont = [r for r in (bv.get("dont_rules") or []) if str(r).strip()][:4]
    for r in bv_do:
        rules.append(("Brand voice DO: " if lang == "en" else "品牌声音 Do：") + r)
    for r in bv_dont:
        rules.append(("Brand voice DON'T: " if lang == "en" else "品牌声音 Don't：") + r)
    if findings:
        rules.append(
            "detector_findings 列出的句子是本轮检测确认有问题的句子，必须逐条改掉。"
            if lang == "zh" else
            "Every sentence in detector_findings was flagged this round and must be fixed.")

    user_prompt = {
        "task": "humanize_rewrite",
        "output_language": lang,
        "text": _short_text(text, 6000),
        "detector_findings": findings or [],
        "brand_voice": {"name": bv.get("name", ""), "voice": bv.get("voice", "")} if bv else {},
        "json_schema": {
            **{key: "" for key in HUMANIZE_SCHEMA_KEYS},
            "strict_self_check": {key: True for key in HUMANIZE_STRICT_KEYS},
        },
        "rules": rules,
    }
    if source_original and source_original.strip() != text.strip():
        # 管线里前面做过翻译：事实以最初的原文为准，翻译丢掉的数字要在这一步补回来。
        user_prompt["original_source_of_truth"] = _short_text(source_original, 6000)
        user_prompt["rules"] = rules + ([
            "original_source_of_truth 是事实权威：text 是经过翻译处理的中间稿，"
            "如果翻译过程中丢了数字或人名，必须按 original_source_of_truth 补回来，"
            "但不能引入 original_source_of_truth 里也没有的信息。"
        ] if lang == "zh" else [
            "original_source_of_truth is the fact authority: text is a translated intermediate draft. "
            "Restore any number or name the translation lost, but never introduce anything absent from both."
        ])
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False, indent=2)},
    ]


def _parse_humanize_json(raw: str, original: str) -> dict:
    """人话改写的硬校验：完整改写稿 + 事实锚点 + strict_self_check 全通过 + 数字不变。"""
    try:
        parsed = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise RewriteValidationError(f"模型没有返回合法 JSON：{e}") from e
    if not isinstance(parsed, dict):
        raise RewriteValidationError("模型返回的不是 JSON 对象")
    missing = [key for key in HUMANIZE_SCHEMA_KEYS if key not in parsed]
    if missing:
        raise RewriteValidationError(f"JSON 缺少字段：{', '.join(missing)}")
    rewritten = str(parsed.get("rewritten_text") or "").strip()
    if not rewritten:
        raise RewriteValidationError("rewritten_text 为空")
    parsed["fact_anchors"] = _as_str_list(parsed.get("fact_anchors"))
    if not parsed["fact_anchors"]:
        raise RewriteValidationError("fact_anchors 为空——必须先列出要保住的事实")
    orig_len = max(1, len(re.sub(r"\s", "", original)))
    new_len = len(re.sub(r"\s", "", rewritten))
    if new_len < orig_len * 0.4:
        raise RewriteValidationError(f"改写稿太短（{new_len} vs 原文 {orig_len} 字），信息可能被丢弃")
    if new_len > orig_len * 2.0:
        raise RewriteValidationError(f"改写稿太长（{new_len} vs 原文 {orig_len} 字），可能加入了原文没有的内容")
    numbers = fact_check.compare(original, rewritten)
    if numbers["dropped"]:
        raise RewriteValidationError("原文数字被改丢：" + "、".join(numbers["dropped"][:8]))
    if numbers["new"]:
        raise RewriteValidationError("改写稿新增了原文没有的数字：" + "、".join(numbers["new"][:8]))
    parsed["number_check"] = numbers
    if not isinstance(parsed.get("changes"), list):
        raise RewriteValidationError("changes 必须是数组")
    failed = _strict_check_failures(parsed.get("strict_self_check"), HUMANIZE_STRICT_KEYS)
    if failed:
        raise RewriteValidationError("strict_self_check 未通过：" + "、".join(failed))
    parsed["changes"] = [c for c in parsed["changes"] if isinstance(c, dict)][:8]
    return parsed


def _build_polish_messages(text: str, lang: str) -> list[dict]:
    """顺句提示词：只修时态/语病/翻译腔，严禁重组句式或改事实。"""
    if lang == "en":
        system_prompt = (
            "You are a light copy-editor. Fix ONLY tense errors, grammar mistakes and "
            "translationese so the text reads like fluent, natural writing. "
            "Do NOT restructure sentences, do NOT merge or split them, do NOT swap word choice "
            "for style, do NOT change any fact, number, name or the sentence order. "
            "Keep the existing rhythm and sentence boundaries. Return ONE JSON object: "
            "{\"polished\": \"...\"}."
        )
    else:
        system_prompt = (
            "你是一名轻度校对。只修：时态错误、语病、翻译腔，让文字读起来通顺自然。"
            "严禁重组句子、严禁合并或拆分句子、严禁为了风格换词、严禁改动任何事实/数字/人名/句子顺序。"
            "保留原有的句子边界和节奏（这些节奏是刻意打散的，不要顺回规整）。"
            "只输出一个 JSON 对象：{\"polished\": \"...\"}。"
        )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps({"text": _short_text(text, 6000)}, ensure_ascii=False)},
    ]


def _run_polish(text: str, lang: str) -> str:
    """顺句：只修时态/语病/翻译腔，保留打散后的句式节奏。供 /polish 与人话管线共用。"""
    messages = _build_polish_messages(text, lang)
    for attempt in range(2):
        raw = llm_call._call_rewrite_api(messages, usage_type="polish")
        try:
            data = _loads_model_json(raw)
            polished = str(data.get("polished") or "").strip()
            if polished:
                return polished
        except json.JSONDecodeError:
            pass
        messages = messages + [
            {"role": "assistant", "content": raw[:3000]},
            {"role": "user", "content": "只输出 JSON：{\"polished\": \"...\"}"},
        ]
    raise ServiceError("顺句结果格式校验失败", 502)


def _run_deai(text: str, original: str, lang: str,
              tone_profile: dict | None, brand_voice: dict | None) -> dict:
    """人话改写的核心一步：按自研检测的命中清单改掉 AI 腔，事实一个不动。"""
    findings = _findings_for_prompt(text, lang)
    messages = _build_humanize_messages(text, lang, tone_profile, brand_voice,
                                        findings=findings, source_original=original)
    last_error = ""
    current = messages
    for attempt in range(2):
        raw = llm_call._call_rewrite_api(current, usage_type="humanize")
        try:
            parsed = _parse_humanize_json(raw, original)
            parsed["detector_findings_used"] = findings
            return parsed
        except RewriteValidationError as e:
            last_error = str(e)
            current = messages + [
                {"role": "assistant", "content": raw[:4000]},
                {"role": "user", "content": (
                    f"Your previous output failed validation: {last_error}. "
                    "Return the FULL corrected JSON object again, fixing only this problem. "
                    "Output valid JSON only, no prose.")},
            ]
    raise ServiceError(f"改写结果校验失败（已自动重试一次）：{last_error}", 502)


def _perform_humanize(req: HumanizeReq, on_progress=None) -> dict:
    """人话改写管线。

    大前提保持不变：先把文章翻译成另一种语言再翻译回来，用翻译过程打散 AI 味。
    但翻译只是其中一步，完整管线是：

        逐句翻译（中英往返 / 中→英 / 英→中，英文专有名词保留）
          → 轻度顺句（只修时态、语病、翻译腔，不改事实、不重组句式）
          → 人话改写（删模板开头、删空泛结尾、减少三项排比、制造真实句长变化、
                     去车轱辘话、保留事实锚点）

    mode 决定跑哪几步：full = 全流程；deai = 只做人话改写；translate = 只做翻译+顺句。
    每一步的输入输出都会记进 steps，前端按步骤展示，不做黑箱。
    """
    lang = "en" if str(req.lang).lower() == "en" else "zh"
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 40:
        raise ServiceError(
            "文本太短，请粘贴至少 40 字再改写" if lang == "zh"
            else "Text too short — paste at least 40 characters", 400)
    if not settings.rewrite_api_key:
        raise ServiceError(
            "写作模型还没配置，请先在“设置”里连接模型" if lang == "zh"
            else "The writing model is not configured yet — connect it in Settings first", 400)

    mode = req.mode if req.mode in {"full", "deai", "translate"} else "full"
    direction = req.translate_direction if req.translate_direction in {
        "roundtrip", "zh2en", "en2zh"} else "roundtrip"

    tone_profile = None
    if req.tone_id and req.tone_id in auto_plan.PRESET_BY_ID:
        tone_profile = auto_plan.public_preset(auto_plan.PRESET_BY_ID[req.tone_id], lang)
    brand_voice = _resolve_brand_voice(req.use_style, req.style_library, lang) if req.use_style else None

    def _chars(value: str) -> int:
        return len(re.sub(r"\s", "", value))

    steps: list[dict] = []
    working = text
    translate_out: dict | None = None
    parsed: dict | None = None
    total_steps = (2 if mode in ("full", "translate") and req.polish else 1 if mode == "translate" else 0) \
        + (1 if mode in ("full", "deai") else 0)
    done_steps = 0

    def _tick(message: str) -> None:
        if on_progress:
            on_progress(done_steps, max(1, total_steps), message)

    _tick("开始")
    if True:
        if mode in ("full", "translate"):
            translate_out = _run_translate(working, direction, req.keep_terms)
            steps.append({
                "id": "translate",
                "name": "逐句翻译打散" if lang == "zh" else "Sentence-by-sentence translation",
                "detail": " → ".join(translate_out["steps"]),
                "chars_before": _chars(working),
                "chars_after": _chars(translate_out["result_text"]),
                "note": ("每句独立直译、不看上下文，用翻译打散 AI 的规整节奏；英文专有名词保留原文。"
                         if lang == "zh" else
                         "Each sentence translated in isolation to break the machine rhythm; English proper nouns kept."),
            })
            working = translate_out["result_text"]
            done_steps += 1
            _tick("翻译打散完成")

            if req.polish:
                polished = _run_polish(working, lang)
                steps.append({
                    "id": "polish",
                    "name": "轻度顺句" if lang == "zh" else "Light copy-edit",
                    "detail": "只修时态 / 语病 / 翻译腔" if lang == "zh" else "Tense, grammar, translationese only",
                    "chars_before": _chars(working),
                    "chars_after": _chars(polished),
                    "note": ("只修语病和翻译腔，不重组句式、不改事实——打散后的节奏要保留。"
                             if lang == "zh" else
                             "Grammar and translationese only; sentence structure and facts untouched."),
                })
                working = polished
                done_steps += 1
                _tick("顺句完成")

        if mode in ("full", "deai"):
            parsed = _run_deai(working, text, lang, tone_profile, brand_voice)
            steps.append({
                "id": "deai",
                "name": "人话改写" if lang == "zh" else "Human-voice rewrite",
                "detail": ("删模板开头 / 删空泛结尾 / 减三项排比 / 制造句长变化 / 去车轱辘话"
                           if lang == "zh" else
                           "Cut template openings, hollow endings, triads; vary rhythm; drop repetition"),
                "chars_before": _chars(working),
                "chars_after": _chars(str(parsed["rewritten_text"])),
                "note": ("按本轮自研检测命中的句子逐条改；事实锚点锁定，数字不许增减。"
                         if lang == "zh" else
                         "Driven by this round's detector findings; fact anchors locked, numbers unchanged."),
                "findings_used": len(parsed.get("detector_findings_used") or []),
            })
            working = str(parsed["rewritten_text"]).strip()
            done_steps += 1
            _tick("人话改写完成")

    fact_warnings = _fact_anchor_warnings(text, working, lang)
    # 改写前后各跑一次规则层检测（本地、零 API 成本），给出可复核的前后对比。
    before_scan = detect_engine.scan(text, lang)
    after_scan = detect_engine.scan(working, lang)

    return {
        "model": settings.rewrite_model,
        "lang": lang,
        "mode": mode,
        "steps": steps,
        "rewritten_text": working,
        "fact_anchors": (parsed or {}).get("fact_anchors") or [],
        "changes": (parsed or {}).get("changes") or [],
        "editor_notes": (parsed or {}).get("editor_notes") or "",
        "self_check": (parsed or {}).get("self_check") or "",
        "strict_self_check": (parsed or {}).get("strict_self_check") or {},
        "detector_findings_used": (parsed or {}).get("detector_findings_used") or [],
        "translation": ({"pairs": translate_out["pairs"], "steps": translate_out["steps"]}
                        if translate_out else None),
        "fact_warnings": fact_warnings,
        "self_detect_before": {
            "ai_pattern_score": before_scan["ai_pattern_score"],
            "risk_level": before_scan["risk_level"],
            "rule_hits": before_scan["rule_hits"],
        },
        "self_detect_after": {
            "ai_pattern_score": after_scan["ai_pattern_score"],
            "risk_level": after_scan["risk_level"],
            "rule_hits": after_scan["rule_hits"],
        },
        "char_count_before": _chars(text),
        "char_count_after": _chars(working),
        "tone": tone_profile,
        "brand_voice": {"name": (brand_voice or {}).get("name", "")} if brand_voice else None,
        "disclaimer": (
            "改写不承诺任何“去 AI 率”，也不针对任何第三方检测器优化；"
            "前后对比用的是我们自己的规则层分数，事实请人工核对。"
            if lang == "zh" else
            "No 'AI-detector pass rate' is promised and nothing here targets a third-party detector. "
            "Before/after numbers come from our own rule engine; verify facts by hand."),
    }
