"""重写、合写相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel

from .common import JSONDict, Number, Out
from .drafts import DraftOut



class StructuredDraftReq(BaseModel):
    # format / tone 默认 "auto"：交给后端确定性自动识别（见 app/auto_plan.py）。
    # 用户在“高级/语气库”里显式选了具体值时，会覆盖自动识别，后端尊重用户选择。
    format: str = "auto"
    audience: str = ""
    angle: str = ""
    tone: str = "auto"
    tone_id: str = ""        # 语气库预设 id；为空/auto 时用自动推荐
    length: str = "600-900 中文字符"
    output_fields: str = ""
    output_language: str = "zh"  # zh | en，决定草稿字段值的语言（字段名仍为英文）


class RewriteReq(BaseModel):
    article_id: str
    instruction: str = "写成一篇中文草稿，保留事实，不新增原文没有的信息。"
    use_style: bool = True
    style_top_k: int = 3
    style_min_score: float = 0.18
    style_library: str | None = None
    structured: StructuredDraftReq | None = None


class BatchRewriteReq(BaseModel):
    article_ids: list[str]
    instruction: str = "写成一篇中文商业短文草稿，保留事实，不新增原文没有的信息。"
    use_style: bool = True
    style_top_k: int = 3
    style_min_score: float = 0.18
    skip_existing: bool = True
    style_library: str | None = None
    structured: StructuredDraftReq | None = None


class ComposeReq(BaseModel):
    """独立 AI 写作：从主题 + 素材要点生成草稿。

    素材要点（notes）是事实边界：给了素材就只用素材里的事实；
    没给素材时允许模型用常识性背景，但必须在 editorial_review_notes
    里列出待人工核实的具体说法，不得伪装成有来源。
    """
    topic: str
    notes: str = ""
    use_style: bool = True
    style_top_k: int = 3
    style_min_score: float = 0.18
    style_library: str | None = None
    structured: StructuredDraftReq | None = None


# ----------------------------- 响应模型 -----------------------------

class RewriteDetail(Out):
    """一次重写 / 合写的完整记录（也会存进文章的 rewrite 字段）。前 6 个以外的键两种流程都有。"""
    content: str
    title: str | None = None
    structured: JSONDict | None = None
    # 只有文章重写（article-rewrite-v3）才有
    fact_anchors: list[Any] | None = None
    omitted_facts: list[Any] | None = None
    strict_self_check: Any = None
    number_check: JSONDict | None = None
    model: str | None = None
    instruction: str | None = None
    structured_brief: Any = None
    auto_plan: Any = None
    tone_profile: Any = None
    brand_voice: Any = None
    style_library: str | None = None
    style_status: str | None = None
    style_confidence: Number | None = None
    style_profile_summary: Any = None
    style_diagnostics: Any = None
    style_min_score: Number | None = None
    quality: JSONDict | None = None
    prompt_version: str | None = None
    prompt_messages: list[JSONDict] | None = None
    style_examples: list[Any] | None = None
    created_at: str | None = None


class RewriteOut(Out):
    """/rewrite 和 /compose 的结果：重写记录 + 生成的草稿。"""
    article_id: str
    rewrite: RewriteDetail
    draft: DraftOut


class RewriteBatchOut(Out):
    rewritten: int
    skipped: int
    drafts: list[DraftOut]
    skipped_ids: list[str]


class RewriteBriefOut(Out):
    summary: Any = None
    structured: Any = None
    auto_plan: JSONDict
    tone_profile: Any = None
    tone_id: Any = None
    tone_source: Any = None
    tone_reason: Any = None
    style_library: str | None = None
    style_top_k: int | None = None
    use_style: bool | None = None
    style_status: str | None = None
    style_confidence: Number | None = None
    style_profile: Any = None
    style_profile_summary: Any = None
    style_diagnostics: Any = None
    brand_voice_preview: Any = None
