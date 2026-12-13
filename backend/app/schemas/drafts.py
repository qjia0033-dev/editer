"""草稿审核相关的请求模型。"""
from __future__ import annotations
from pydantic import BaseModel, Field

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
