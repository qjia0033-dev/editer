"""设置页相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel

from .common import JSONDict, Number, OpenOut, Out



class RewriteSettingsReq(BaseModel):
    """设置页保存重写配置。所有字段可选：只更新明确给出的字段。

    api_key 为空字符串/None 表示“保持旧值”；只有明确传非空字符串才替换。
    """
    enabled: bool | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    temperature: float | None = None
    timeout_seconds: int | None = None
    max_tokens: int | None = None


class SearchSettingsReq(BaseModel):
    """设置页保存外部搜索配置。provider 可置空（停用）；key 为空表示保持旧值。"""
    provider: str | None = None
    tavily_api_key: str | None = None
    brave_api_key: str | None = None


# ----------------------------- 响应模型 -----------------------------

class RewriteSettingsOut(Out):
    """写作模型设置（密钥只给末 4 位）。PUT 成功后多 saved、api_key_changed 两个键。"""
    enabled: bool
    configured: bool
    provider: str
    base_url: str
    api_key_masked: str
    model: str
    temperature: Number
    timeout_seconds: Number
    max_tokens: int
    env_file: str
    saved: bool | None = None
    api_key_changed: bool | None = None


class SearchSettingsOut(Out):
    """外部搜索设置（密钥只给末 4 位）。PUT 成功后多 saved。"""
    provider: str
    configured: bool
    tavily_configured: bool
    brave_configured: bool
    tavily_api_key_masked: str
    brave_api_key_masked: str
    topics: list[str]
    time_ranges: list[str]
    env_file: str
    saved: bool | None = None


class RewriteStatusOut(Out):
    configured: bool
    enabled: bool
    provider: str
    model: str
    base_url: str
    api_key_masked: str
    timeout_seconds: Number
    temperature: Number
    max_tokens: int


class PineconeStatusOut(Out):
    configured: bool
    host_configured: bool
    api_key_masked: str


class UsageBriefOut(Out):
    total_calls: int
    success: int
    failed: int
    success_rate: Number | None = None
    avg_latency_ms: Number | None = None
    tokens: Any = None
    last_call_at: Any = None


class PublishChannelBriefOut(Out):
    id: str
    name: str
    name_en: str
    status: str


class SettingsStatusOut(Out):
    rewrite: RewriteStatusOut
    vector_backend: str
    pinecone: PineconeStatusOut
    search: SearchSettingsOut
    usage: UsageBriefOut
    sources: JSONDict  # source_health.summary
    drafts: JSONDict  # draft_store.stats
    publish_channels: list[PublishChannelBriefOut]


class UsageSummaryOut(OpenOut):
    """模型调用用量。开放：按模型 / 按类型的分组和最近记录由 usage_store.summary 决定。"""
    total_calls: int
    success: int
    failed: int
    success_rate: Number | None = None
    avg_latency_ms: Number | None = None


class TrainingStatsOut(OpenOut):
    """训练数据统计。开放：计数项由 edit_log.stats 决定，这里另加 note。"""
    edits: int | None = None
    approvals: int | None = None
    rejections: int | None = None
    edited_chars: int | None = None
    last_at: Any = None
    retrain_target: int | None = None
    ready_pct: Number | None = None
    note: str
