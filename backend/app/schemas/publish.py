"""WordPress 发布渠道和发布操作的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, Field

from .common import OpenOut, Out



class PublishChannelReq(BaseModel):
    creds: dict = Field(default_factory=dict)


class PublishVersionReq(BaseModel):
    title: str = ""
    body: str = ""
    digest: str = ""
    bullets: list[str] = Field(default_factory=list)


class PublishReq(BaseModel):
    platform: str
    mode: str = ""
    version: PublishVersionReq
    draft_id: str | None = None


class PublishChannelOut(OpenOut):
    """WordPress 渠道配置及连接状态。"""
    key: str
    name: str
    supported: bool
    connected: bool | None = None
    account: str | None = None
    tested_at: str | None = None


class ChannelDeleteOut(Out):
    ok: bool
    key: str
    removed: bool


class ChannelTestOut(Out):
    ok: bool
    account: Any = None
    note: str | None = None


class PublishOut(Out):
    ok: bool
    platform: str
    mode: Any = None
    remote_id: Any = None
    url: Any = None
    note: Any = None
    duplicate: bool = False  # True：这篇草稿以前用同样方式发过，这次没有再调平台接口
