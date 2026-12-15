"""草稿审核相关的请求模型。"""
from __future__ import annotations
from typing import Literal, Self

from pydantic import BaseModel, Field, NonNegativeInt, model_validator

from .common import JSONDict, OpenOut, Out


class DraftUpdateReq(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0, strict=True)
    title: str
    content: str


class DraftApproveReq(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0, strict=True)
    score: int | None = None
    note: str = ""


class DraftRejectReq(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0, strict=True)
    reason: str = ""
    score: int | None = None


class DraftReviewReq(BaseModel):
    score: int | None = None
    note: str = ""


# ----------------------------- 响应模型 -----------------------------

class FigureGroup(Out):
    """每个坐标对指向相应原始文本的 UTF-16 半开区间 [start, end)。"""

    label: str
    kind: Literal["num", "pct", "month", "quarter", "publication"]
    headline: list[tuple[NonNegativeInt, NonNegativeInt]]
    body: list[tuple[NonNegativeInt, NonNegativeInt]]
    source: list[tuple[NonNegativeInt, NonNegativeInt]]
    published: str | None = None


class FigureEvidence(Out):
    source_text: str
    groups: list[FigureGroup]


class MissingSource(Out):
    available: Literal[False]
    revision: NonNegativeInt


class CurrentCheck(Out):
    available: Literal[True]
    revision: NonNegativeInt
    source_count: NonNegativeInt
    rewritten_count: NonNegativeInt
    new: list[str]
    title_new: list[str]
    body_new: list[str]
    dropped: list[str]
    evidence: FigureEvidence


class DraftOut(OpenOut):
    """草稿。开放：字段由 draft_store 决定（创建、编辑、审核、发布各环节都会往里加键），
    详情里还带 automation 的 prompt_messages / structured 等大字段。"""
    id: str
    article_id: str | None = None
    title: str | None = None
    content: str | None = None
    status: str | None = None
    model: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    submitted: bool | None = None  # 只有列表接口带
    current_check: CurrentCheck | MissingSource | None = None

    @model_validator(mode="after")
    def check_positions(self) -> Self:
        check = self.current_check
        if not check:
            return self
        if check.revision != (getattr(self, "edit_count", 0) or 0):
            raise ValueError("数字核对与草稿版本不一致")
        if check.available:
            texts = {"source": check.evidence.source_text, "headline": self.title or "", "body": self.content or ""}
            for name, text in texts.items():
                size = len(text.encode("utf-16-le")) // 2
                for group in check.evidence.groups:
                    for start, end in getattr(group, name):
                        if not start < end <= size:
                            raise ValueError("数字位置超出本版文本范围")
        return self


class DraftListOut(OpenOut):
    """草稿列表 + draft_store.stats 展开的计数。开放：计数项由 draft_store 决定。"""
    drafts: list[DraftOut]
    count: int
    draft: int | None = None
    approved: int | None = None
    rejected: int | None = None
    published: int | None = None
    unsubmitted: int | None = None
    pending_review: int | None = None


class ExportsOut(Out):
    count: int
    files: list[JSONDict]
