"""文案矩阵、平台规则相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, Field

from .common import JSONDict, Out



# ----------------------------- 文案矩阵 -----------------------------
# 一份素材 → 多个平台各写一版。每个平台独立调用模型，一个失败不连累其他。
class MatrixReq(BaseModel):
    text: str
    title: str = ""
    platforms: list[str]
    voice_id: str | None = None
    tone_id: str | None = None
    output_language: dict[str, str] | None = None
    requirements: str = ""


class PlatformCheckReq(BaseModel):
    platform: str
    title: str = ""
    body: str = ""
    hashtags: list[str] = Field(default_factory=list)
    digest: str | None = None
    bullets: list[str] | None = None
    seo_title: str | None = None
    seo_description: str | None = None


class MatrixVersionReq(BaseModel):
    platform: str
    title: str = ""
    body: str
    hashtags: list[str] = Field(default_factory=list)
    digest: str = ""
    bullets: list[str] = Field(default_factory=list)
    seo_title: str = ""
    seo_description: str = ""


class MatrixSaveReq(BaseModel):
    source_text: str
    source_title: str = ""
    versions: list[MatrixVersionReq]
    submit: bool = False


# ----------------------------- 响应模型 -----------------------------

class PlatformsOut(Out):
    platforms: list[JSONDict]  # 每个平台的公开规格，字段见 platforms.public_specs


class PlatformCheckOut(Out):
    ok: bool
    limits: Any = None
    issues: list[Any]


class MatrixSaveOut(Out):
    article_id: str
    drafts: list[str]  # 新草稿 id
    submitted: bool
