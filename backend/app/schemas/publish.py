"""发布渠道、发帖、发到手机相关的请求模型。"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, Field

from .common import JSONDict, Number, OpenOut, Out



class PublishChannelReq(BaseModel):
    creds: dict = Field(default_factory=dict)


class PublishVersionReq(BaseModel):
    title: str = ""
    body: str = ""
    hashtags: list[str] = Field(default_factory=list)
    digest: str = ""
    bullets: list[str] = Field(default_factory=list)
    seo_title: str = ""
    seo_description: str = ""


class PublishMediaReq(BaseModel):
    # 类型和链接的含义在各平台 publisher 里校验，给中文 400
    type: str = Field("", max_length=16)
    urls: list[str] = Field(default_factory=list, max_length=35)
    cover_index: int | None = None


class PublishTargetReq(BaseModel):
    item_id: str = Field("", max_length=32)


class PublishOptionsReq(BaseModel):
    # TikTok 直接发布：用户在发布框里每次自己选（TikTok 内容分享规范要求不给默认值）
    privacy_level: str = Field("", max_length=32)
    allow_comment: bool = False
    allow_duet: bool = False
    allow_stitch: bool = False
    brand_organic: bool = False
    brand_content: bool = False
    music_confirmed: bool = False


class PublishReq(BaseModel):
    platform: str
    mode: str = ""
    version: PublishVersionReq
    draft_id: str | None = None
    media: PublishMediaReq | None = None
    target: PublishTargetReq | None = None
    options: PublishOptionsReq | None = None


class PublishCoverReq(BaseModel):
    filename: str = Field(max_length=200)
    data_b64: str = Field(max_length=14_000_000)


class PublishStatusReq(BaseModel):
    platform: str
    remote_id: str
    draft_id: str | None = None


class PublishPreviewReq(BaseModel):
    platform: str
    target: PublishTargetReq


class HandoffReq(BaseModel):
    platform: str
    version: PublishVersionReq


# ----------------------------- 响应模型 -----------------------------

class PublishChannelOut(OpenOut):
    """一个发布渠道的对外视图（不含密钥原值）。开放：有接口的平台由 publish_accounts.public 组装，
    只能复制粘贴的平台是 key/name/supported/reason，各平台的 fields/modes 也不一样。"""
    key: str
    name: str
    supported: bool
    handoff: bool | None = None  # 只有 GET /publish/channels 带
    reason: str | None = None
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


class WechatCoverOut(Out):
    ok: bool
    thumb_media_id: Any = None
    url: Any = None


class PublishPlatformOut(OpenOut):
    """开放：发布平台各自的回包（状态查询、预览、TikTok 创作者信息）原样展开在 ok 后面。"""
    ok: bool
    platform: str | None = None
    remote_id: Any = None


class PublishOut(Out):
    ok: bool
    platform: str
    mode: Any = None
    remote_id: Any = None
    url: Any = None
    note: Any = None
    duplicate: bool = False  # True：这篇草稿以前用同样方式发过，这次没有再调平台接口


class AuthLinkOut(Out):
    url: str
    expires_in: int


class LanUrlOut(Out):
    url: str
    ip: str
    port: int
    note: str


class HandoffOut(Out):
    token: str
    path: str
    expires_at: Number
