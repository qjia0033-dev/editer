"""风格库、品牌声音相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, HttpUrl

from .common import JSONDict, Number, OpenOut, Out



class BrandVoiceTestReq(BaseModel):
    """测试一段文字与某套品牌声音的贴合度。voice_id 为空表示跨全部样本。"""
    text: str
    voice_id: str | None = None
    lang: str = "zh"
    top_k: int = 5


# ----------------------------- 响应模型 -----------------------------

class BmiSourceOut(Out):
    title: str
    url: HttpUrl
    issue: str
    pages: str
    published_at: str
    byline: str
    style_note: str
    style_note_en: str


class BmiSourcesOut(Out):
    items: list[BmiSourceOut]


class StyleStatsOut(OpenOut):
    """风格库总量。开放：由 style_store.stats 决定，/style/documents、/style/libraries 也把它展开进来。"""
    documents: int
    chunks: int
    sources: Any = None


class StyleDocumentsOut(StyleStatsOut):
    items: list[JSONDict]


class StyleLibrariesOut(StyleStatsOut):
    libraries: list[JSONDict]
    library_count: int


class StyleLibraryOut(Out):
    name: str
    documents: int
    chunks: int
    profile: Any = None
    profile_summary: Any = None
    items: list[JSONDict]


class StyleDocumentOut(OpenOut):
    """单篇风格样本。开放：字段由 style_store 落盘格式决定。"""


class StyleIngestOut(Out):
    mode: str
    source: JSONDict
    imported: Any = None
    style: StyleStatsOut


class TonePresetsOut(Out):
    lang: str
    presets: list[JSONDict]


class BrandVoicesOut(Out):
    lang: str
    voices: list[JSONDict]
    count: int


class BrandVoiceDetailOut(OpenOut):
    """品牌声音详情。开放：由 brand_voice.build_voice 组装，字段随品牌声音功能演进。"""
    id: str | None = None
    name: str | None = None
    version: str | None = None
    status: str | None = None
    sample_count: int | None = None


class BrandVoiceTestOut(Out):
    voice_id: str
    lang: str
    voice_fit: Number
    voice_fit_pct: int
    voice_fit_label: str
    matched_examples: list[JSONDict]
    diagnostics: JSONDict
