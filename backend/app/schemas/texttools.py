"""检测、去 AI 味、翻译、润色相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel

from .common import JSONDict, Number, Out
from .drafts import DraftOut



class HumanCheckReq(BaseModel):
    """独立人话检测：用已配置的写作模型评估一段文本。

    结果是模型的编辑评估（自然度、AI 腔风险、改写建议），
    不是第三方 AI 检测器分数——响应里带 disclaimer 讲清楚。
    """
    text: str
    lang: str = "zh"
    voice_id: str | None = None


class SelfDetectReq(BaseModel):
    """自研检测请求。

    use_model=False 时只跑本地规则引擎（零外部调用、秒级返回），
    用于前端改写过程中的即时复检；默认 True 会额外让编辑模型写替换句。
    """
    text: str
    # auto = 按文本自身判语言（默认）。检测该看文本本身，不该让用户选错——
    # 曾经前端写死 "zh"，英文文本被用中文规则表和中文权重跑，分数差了 3 倍。
    lang: str = "auto"
    voice_id: str | None = None
    use_model: bool = True


class HumanizeReq(BaseModel):
    """人话改写（核心功能）：把 AI 腔文本改写成自然人话。

    规则来自 research/ai-humanizer-tests 的实测结论：
    事实锁定 → 自然化改写 → 可选品牌声音/语气修正。
    红线：不承诺“保证去 AI 率”；数字/人名/日期等事实锚点不能丢、不能改。
    """
    text: str
    lang: str = "zh"
    use_style: bool = False
    style_library: str | None = None
    tone_id: str = ""
    # mode：full = 翻译打散 → 顺句 → 人话改写（默认）；deai = 只做人话改写；
    # translate = 只做翻译打散 + 顺句。
    mode: str = "full"
    translate_direction: str = "roundtrip"   # roundtrip | zh2en | en2zh
    keep_terms: bool = True                  # 保留英文专有名词不翻译
    polish: bool = True                      # 翻译后是否做轻度顺句


class HumanizeSaveReq(BaseModel):
    """把工作台里的稿子存成草稿。

    submit=False → 存进草稿箱，不进审核队列（"保存草稿"）；
    submit=True  → 直接送审（"送审"）。两者都会把原文入池，保证可溯源。
    article_id 给出时不再新建来源文章，直接挂到已有文章上。
    """
    original: str
    rewritten: str
    title: str = ""
    submit: bool = False
    article_id: str | None = None
    note: str = ""


class PolishReq(BaseModel):
    """顺句：只修时态、语病、翻译腔，不重组句式、不换词、不改事实。

    用在逐句翻译之后——翻译打散了 AI 的规整节奏，polish 把生硬的翻译腔
    顺成通顺人话，但刻意保留打散后的句子结构（否则又顺回 AI 腔）。
    """
    text: str
    lang: str = "zh"


class TranslateReq(BaseModel):
    """逐句翻译器（去 AI 腔的可选增强档）。

    核心：一句一句独立直译，故意不顾上下文与时态——这样会打散 AI 生成
    文本特有的流畅句式与规整节奏（研究结论：回译/翻译派生文本对中文检测
    尤其有效）。英文专有名词按 keep_terms 保留原文不翻。

    direction:
      zh2en  中文逐句 → 英文
      en2zh  英文逐句 → 中文
      roundtrip  中文 → 英文 → 中文（一次往返，最能打散原句式）
    """
    text: str
    direction: str = "roundtrip"
    keep_terms: bool = True


# ----------------------------- 响应模型 -----------------------------

class NaturalnessOut(Out):
    """本地启发式自然度信号。/naturalness 额外带 lang 和 disclaimer。"""
    local_score: Number
    burstiness: Number
    cliche_density: Number
    cliche_hits: Any = None
    connector_density: Number
    ttr: Number
    sentence_count: int
    char_count: int
    lang: str | None = None
    disclaimer: str | None = None


class HumanCheckOut(Out):
    model: str
    lang: str
    naturalness: JSONDict
    ai_risk: JSONDict
    issues: Any = None
    suggestions: Any = None
    overall_comment: Any = None
    voice: JSONDict | None = None
    char_count: int
    local_signals: NaturalnessOut
    disclaimer: str


class TranslateOut(Out):
    model: str
    direction: str
    steps: list[str]
    sentence_count: int
    pairs: list[Any]
    result_text: str
    fact_warnings: list[Any]
    char_count_before: int
    char_count_after: int
    disclaimer: str


class SelfDetectOut(Out):
    provider: str
    engine: Any = None
    model: str
    lang: str
    overall: JSONDict
    signals: JSONDict
    dimensions: Any = None
    rule_hits: JSONDict
    hits: list[Any]
    model_layer: JSONDict
    voice: JSONDict | None = None
    char_count: int
    disclaimer: str


class DetectorStatusOut(Out):
    ready: bool


class DetectorScanOut(Out):
    """本地检测模型。不可用时只有 available=false、reason、disclaimer（照常 200，不算错误）。"""
    available: bool
    reason: str | None = None
    disclaimer: str
    sampling_discrepancy: Number | None = None
    ai_likelihood_pct: Number | None = None
    perplexity: Number | None = None
    token_count: int | None = None
    model: str | None = None
    device: str | None = None
    lang: str | None = None
    reliable: bool | None = None


class PolishOut(Out):
    model: str
    lang: str
    polished_text: str
    fact_warnings: list[Any]
    char_count_before: int
    char_count_after: int
    disclaimer: str


class HumanizeOut(Out):
    model: str
    lang: str
    mode: str
    steps: list[Any]
    rewritten_text: str
    fact_anchors: list[Any]
    changes: list[Any]
    editor_notes: Any = None
    self_check: Any = None
    strict_self_check: Any = None
    detector_findings_used: list[Any]
    translation: JSONDict | None = None
    fact_warnings: list[Any]
    self_detect_before: JSONDict
    self_detect_after: JSONDict
    char_count_before: int
    char_count_after: int
    tone: Any = None
    brand_voice: JSONDict | None = None
    disclaimer: str


class HumanizeSaveOut(Out):
    article_id: str
    draft: DraftOut
    submitted: bool
