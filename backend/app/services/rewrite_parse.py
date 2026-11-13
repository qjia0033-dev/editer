"""改写结果的解析与硬校验（字数、结构、总结腔）。"""
from __future__ import annotations
import json
import re

from .. import fact_check, self_detector as detect_engine
from ..errors import RewriteValidationError
from ..services.llm_call import _loads_model_json


JSON_SCHEMA_KEYS = [
    "suggested_title",
    "ai_summary",
    "ai_rewritten_article",
    "image_prompt",
    "original_image_use_suggestion",
    "editorial_review_notes",
    "related_reference_articles",
    "duplicate_check",
    "style_match_notes",
    "fact_guardrail_notes",
    "fact_map",
    "style_analysis",
    "writing_plan",
    "self_check",
]


_LENGTH_RANGE_RE = re.compile(r"(\d+)\s*[-–~〜到至]\s*(\d+)")


def _parse_length_range(length: str) -> tuple[int, int, str] | None:
    """解析 '600-900 中文字符' / '500-700 words' / '500-700 characters'。解析不出返回 None。"""
    match = _LENGTH_RANGE_RE.search(length or "")
    if not match:
        return None
    low, high = int(match.group(1)), int(match.group(2))
    if low > high:
        low, high = high, low
    unit = "word" if re.search(r"word|词", length, re.I) else "char"
    return low, high, unit


def _source_capacity(source_text: str, target_is_cjk: bool) -> int:
    """原文最多能支撑多长的改写稿（按目标语言的计量单位）。

    「篇幅接近用户选的长度，但不能为了凑字数编内容」——这两条会打架：素材本身
    只有两句话时，任何达标长度都只能靠编。所以长度下限要先跟原文信息量取小值，
    素材撑不住就允许写短，并如实提示编辑，而不是逼模型灌水。
    """
    src = re.sub(r"\s", "", source_text or "")
    if not src:
        return 0
    src_is_cjk = detect_engine.is_cjk_text(source_text or "")
    if target_is_cjk and not src_is_cjk:
        # 英文原文 → 中文稿：约 0.55 个中文字符/英文字符（含展开余量）
        return int(len(src) * 0.55)
    if not target_is_cjk and src_is_cjk:
        return int(len(source_text.split()) or len(src) * 0.9)
    if not target_is_cjk:
        # 英文 → 英文：英文稿按词数量，原文也要按词数算（以前按字符数算，上限被放大约 6 倍）
        return int(len(source_text.split()) * 1.2)
    return int(len(src) * 1.2)


def _length_violation(text: str, length: str, source_text: str = "") -> str | None:
    """长度校验。返回错误说明；不违规返回 None。

    source_text 给出时，下限会跟原文信息量取小值——避免"必须写够字数"逼出编造。
    """
    parsed = _parse_length_range(length)
    if not parsed:
        return None  # 解析不出长度就跳过长度校验
    low, high, unit = parsed
    if unit == "word":
        count = len(text.split())
        label = "words"
    else:
        count = len(re.sub(r"\s", "", text))  # 中文字符按非空白字符数计
        label = "characters"
    # 给模型 30% 容差，避免本地校验过严导致每次都失败、功能不可用。
    floor = low * 0.7
    if source_text:
        capacity = _source_capacity(source_text, detect_engine.is_cjk_text(text))
        floor = min(floor, capacity * 0.8)
    if count < floor:
        return f"draft too short: {count} {label}, expected {low}-{high}"
    if count > high * 1.3:
        return f"draft too long: {count} {label}, expected {low}-{high}"
    return None


def _parse_rewrite_json(raw: str, expected_length: str = "") -> dict:
    try:
        parsed = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise RewriteValidationError(f"模型没有返回合法 JSON：{e}") from e
    if not isinstance(parsed, dict):
        raise RewriteValidationError("模型返回的不是 JSON 对象")
    missing = [key for key in JSON_SCHEMA_KEYS if key not in parsed]
    if missing:
        raise RewriteValidationError(f"JSON 缺少字段：{', '.join(missing)}")
    if not str(parsed.get("ai_summary") or "").strip():
        raise RewriteValidationError("ai_summary 为空")
    article_text = str(parsed.get("ai_rewritten_article") or "").strip()
    if not article_text:
        raise RewriteValidationError("ai_rewritten_article 为空")
    violation = _length_violation(article_text, expected_length)
    if violation:
        raise RewriteValidationError(violation)
    return parsed


# 文章改写的输出契约。与 compose（AI 写作）分开：改写只关心"把这篇文章重写一遍"。
ARTICLE_REWRITE_KEYS = [
    "suggested_title",
    "fact_anchors",
    "rewritten_text",
    "omitted_facts",
    "editorial_review_notes",
    "strict_self_check",
]


ARTICLE_STRICT_KEYS = [
    "is_full_article_not_summary",   # 是完整文章，不是摘要
    "no_new_facts",                  # 没有新增原文没有的事实
    "no_new_numbers",                # 没有新增原文没有的数字
    "no_added_analysis",             # 没有自行加上商业/趋势分析
    "no_hollow_conclusions",         # 没有"这说明/这意味着"式空泛总结
    "length_not_padded",             # 篇幅不是靠灌水凑出来的
]


# 一眼可判的"写成摘要/点评了"的痕迹。命中即打回重写。
_SUMMARY_TELLS_ZH = ["本文", "文章指出", "文章认为", "作者指出", "作者认为", "该文",
                     "原文提到", "综上所述", "本报告", "评估显示", "总结如下", "摘要："]


_SUMMARY_TELLS_EN = ["this article", "the piece argues", "the author notes", "the author argues",
                     "in summary", "this report", "key takeaways", "tl;dr"]


def _strict_check_failures(strict: object, keys: list[str]) -> list[str]:
    """strict_self_check 必须是对象且每项为真。返回未通过的项（空 = 通过）。"""
    if not isinstance(strict, dict):
        raise RewriteValidationError("strict_self_check 必须是对象")
    missing = [k for k in keys if k not in strict]
    if missing:
        raise RewriteValidationError("strict_self_check 缺少字段：" + ", ".join(missing))
    failed = []
    for key in keys:
        value = strict.get(key)
        if value is False or value is None:
            failed.append(key)
        elif isinstance(value, str) and value.strip().lower() in (
                "false", "no", "fail", "failed", "不通过", "否"):
            failed.append(key)
    return sorted(set(failed))


def _as_str_list(value: object) -> list[str]:
    """fact_anchors / omitted_facts 允许字符串或对象数组，统一成字符串列表。"""
    if value is None:
        return []
    if isinstance(value, str):
        return [line.strip(" -•\t") for line in value.split("\n") if line.strip(" -•\t")]
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            text = " ".join(str(v) for v in item.values() if isinstance(v, (str, int, float)))
            if text.strip():
                out.append(text.strip())
    return out


def _length_note(text: str, expected_length: str, source_text: str) -> str:
    """素材撑不到目标篇幅时，如实告诉编辑为什么稿子偏短——不是模型偷懒。"""
    parsed = _parse_length_range(expected_length)
    if not parsed or not source_text:
        return ""
    low, high, unit = parsed
    count = len(text.split()) if unit == "word" else len(re.sub(r"\s", "", text))
    if count >= low * 0.7:
        return ""
    return (f"原文可支撑的信息量有限，改写稿 {count} 字未达到目标篇幅 {low}-{high}。"
            "这是刻意的：继续拉长只能靠编造原文没有的内容。")


def published_date_words(published_at: str | None) -> str:
    """发布日期写成文字（"12 November 2026 Nov 12"），给数字核对当参照。

    提示词里带了文章的发布日期，模型写新闻电头（"KUALA LUMPUR, Nov 12 —"）时会用上它。
    这个日期有出处，不算编造；但它不在正文里，只拿正文比对会被当成「原文没有的数字」。
    2026-11-13 真实模型跑 30 篇，5 次打回全是这个原因。
    """
    import datetime as _dt
    if not published_at:
        return ""
    try:
        d = _dt.datetime.fromisoformat(str(published_at).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return f"{d.day} {d:%B} {d.year} {d:%b} {d.day} {d.year}年{d.month}月{d.day}日"


def _parse_article_rewrite_json(raw: str, source_text: str, expected_length: str = "",
                                reference_extra: str = "") -> dict:
    """文章改写的硬校验。任何一条不过就抛错，由上层触发一次重写重试。

    校验清单（对应产品要求）：
      1. 模型必须返回合法 JSON 对象；
      2. 必须有非空 rewritten_text，且必须是文章而不是摘要；
      3. 必须有非空 fact_anchors；
      4. 必须有 strict_self_check，且六项全部通过；
      5. 数字不能新增（编造数据）；数字丢失作为提示交给编辑，不阻断。
    """
    try:
        parsed = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise RewriteValidationError(f"模型没有返回合法 JSON：{e}") from e
    if not isinstance(parsed, dict):
        raise RewriteValidationError("模型返回的不是 JSON 对象")

    missing = [key for key in ARTICLE_REWRITE_KEYS if key not in parsed]
    if missing:
        raise RewriteValidationError(f"JSON 缺少字段：{', '.join(missing)}")

    text = str(parsed.get("rewritten_text") or "").strip()
    if not text:
        raise RewriteValidationError("rewritten_text 为空——必须输出完整改写文章")

    anchors = _as_str_list(parsed.get("fact_anchors"))
    if not anchors:
        raise RewriteValidationError("fact_anchors 为空——必须先列出原文里要保住的事实")
    parsed["fact_anchors"] = anchors
    parsed["omitted_facts"] = _as_str_list(parsed.get("omitted_facts"))

    failed = _strict_check_failures(parsed.get("strict_self_check"), ARTICLE_STRICT_KEYS)
    if failed:
        raise RewriteValidationError("strict_self_check 未通过：" + ", ".join(failed))

    # 写成摘要/点评的典型痕迹
    zh = detect_engine.is_cjk_text(text)
    tells = _SUMMARY_TELLS_ZH if zh else _SUMMARY_TELLS_EN
    target = text if zh else text.lower()
    hit_tell = next((w for w in tells if w in target), None)
    if hit_tell:
        raise RewriteValidationError(
            f"改写稿里出现了转述/总结口吻「{hit_tell}」——要求写成文章本身，不是对文章的转述或总结")

    violation = _length_violation(text, expected_length, source_text)
    if violation:
        raise RewriteValidationError(violation)
    parsed["length_note"] = _length_note(text, expected_length, source_text)

    numbers = fact_check.compare(source_text, text)
    if numbers["new"] and reference_extra:
        # reference_extra：正文以外、模型也拿到了的事实（目前是发布日期）。只用来判断「有没有编造」，
        # 不参与「原文数字有没有漏写」——不然稿子没写电头时，日期里的年、日都会被算成漏写。
        numbers["new"] = fact_check.compare(source_text + "\n" + reference_extra, text)["new"]
    if numbers["new"]:
        raise RewriteValidationError(
            "改写稿出现了原文没有的数字（疑似编造数据）：" + "、".join(numbers["new"][:8]))
    parsed["number_check"] = numbers

    # 兼容旧字段：草稿库/审核页仍按这些键读取，保持不破坏历史数据结构。
    parsed.setdefault("ai_summary", "")
    parsed["ai_rewritten_article"] = text
    parsed["fact_map"] = "\n".join(anchors)
    parsed["fact_guardrail_notes"] = "\n".join(parsed["omitted_facts"])
    parsed["self_check"] = "; ".join(f"{k}=true" for k in ARTICLE_STRICT_KEYS)
    return parsed
