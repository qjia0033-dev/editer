"""逐句翻译。"""
from __future__ import annotations
import json
import re

from .. import self_detector as detect_engine
from ..api_errors import ServiceError
from ..services import llm_call
from ..services.llm_call import _loads_model_json


_SENT_BOUNDARY = "\x00"


# 中文句末标点一律断句；英文 . ! ? 只有后面跟空白/引号/结尾才断，
# 避免切坏 GPT-5.5 / U.S. / 3.14 这类小数点、版本号、缩写。
_CJK_END_RE = re.compile(r"([。！？；])")


_EN_END_RE = re.compile(r"([.!?])(?=[\s\"'”’)]|$)")


def _split_sentences(text: str) -> list[str]:
    """按句末标点切句。统一复用自研检测引擎的断句，避免两套逻辑分叉。"""
    return detect_engine.split_sentences(text)


def _translate_sentences(sentences: list[str], src: str, dst: str,
                         keep_terms: bool) -> list[str]:
    """把一批句子逐句直译。故意不给跨句上下文——每句是独立翻译单元。

    一次 API 调用返回等长数组（比逐句 N 次调用省钱、且能稳定对齐）；
    但在提示词里明确要求“逐句直译、不要跨句润色/合并/重排、保留直译的
    生硬感”，从而复现单句翻译打散句式的效果。
    """
    src_name = {"zh": "中文", "en": "英文"}[src]
    dst_name = {"zh": "中文", "en": "英文"}[dst]
    term_rule = (
        "只有真正的专有名词保留英文原文：具体的人名、公司名、产品名、品牌名，以及大写缩写"
        "（如 AI、API、GPU、CEO、GDP、OpenAI、iPhone）。这些不翻译、不音译。"
        "但通用概念词要正常翻译成目标语言——例如 artificial intelligence→人工智能、"
        "machine learning→机器学习、cloud computing→云计算，不要因为它们是术语就保留英文。"
        if keep_terms else
        "所有内容都翻译到目标语言，包括专有名词。"
    )
    system_prompt = (
        f"你是一台机械的逐句翻译器：把 {src_name} 逐句直译成 {dst_name}。"
        "严格逐句翻译——输入是一个句子数组，输出必须是等长的翻译数组，一一对应。"
        "关键规则：每一句都独立翻译，不看前后句；不要为了通顺而合并句子、拆分句子、"
        "调整语序或补充上下文；保留直译产生的生硬感和原句的时态原样，不要润色。"
        f"{term_rule}"
        "只输出一个 JSON 对象：{\"translations\": [...]}，数组长度必须与输入句子数完全相同。"
    )
    payload = {"sentences": sentences, "source": src, "target": dst}
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    for attempt in range(2):
        raw = llm_call._call_rewrite_api(messages, usage_type="translate")
        try:
            data = _loads_model_json(raw)
            arr = data.get("translations") if isinstance(data, dict) else None
            if not isinstance(arr, list):
                raise ValueError("translations 不是数组")
            arr = [str(x) for x in arr]
            # 长度对不齐时补/截，保证与原句一一对应，不静默丢句。
            if len(arr) < len(sentences):
                arr += [""] * (len(sentences) - len(arr))
            return arr[:len(sentences)]
        except (json.JSONDecodeError, ValueError):
            messages = messages + [
                {"role": "assistant", "content": raw[:3000]},
                {"role": "user", "content": (
                    f"必须返回 JSON：{{\"translations\": [...]}}，数组恰好 {len(sentences)} 个元素，"
                    "与输入句子一一对应。只输出 JSON。")},
            ]
    raise ServiceError("翻译结果格式校验失败（已自动重试一次）", 502)


def _text_lang_code(text: str) -> str:
    """判断文本主语言。往返翻译要按真实语言走，中文稿走 zh→en→zh，英文稿走 en→zh→en。"""
    return "zh" if detect_engine.is_cjk_text(text) else "en"


def _translate_plan(direction: str, text: str) -> list[tuple[str, str]]:
    """把 direction 解析成实际的翻译步骤序列。"""
    if direction == "zh2en":
        return [("zh", "en")]
    if direction == "en2zh":
        return [("en", "zh")]
    src = _text_lang_code(text)          # roundtrip：按原文语言决定往返方向
    other = "en" if src == "zh" else "zh"
    return [(src, other), (other, src)]


def _run_translate(text: str, direction: str, keep_terms: bool) -> dict:
    """逐句翻译（可往返）。返回逐句对照 + 合并结果，供 /translate 与人话管线共用。"""
    sentences = _split_sentences(text)
    if len(sentences) > 120:
        raise ServiceError("文本太长，请分段翻译（一次最多约 120 句）", 400)
    plan = _translate_plan(direction, text)
    stages: list[list[str]] = []
    current = sentences
    for src, dst in plan:
        current = _translate_sentences(current, src, dst, keep_terms)
        stages.append(current)
    final_lang = plan[-1][1]
    joiner = "" if final_lang == "zh" else " "
    result_text = joiner.join(x for x in current if x)
    pairs = []
    for idx, source in enumerate(sentences):
        item = {"source": source, "result": stages[-1][idx] if idx < len(stages[-1]) else ""}
        if len(stages) > 1 and idx < len(stages[0]):
            item["mid"] = stages[0][idx]
        pairs.append(item)
    return {
        "direction": direction,
        "steps": [plan[0][0]] + [dst for _, dst in plan],
        "sentence_count": len(sentences),
        "pairs": pairs,
        "result_text": result_text,
    }
