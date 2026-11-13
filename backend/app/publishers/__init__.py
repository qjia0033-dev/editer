"""官方接口自动发布。PUBLISHERS 里没有的平台只能复制后手动发。"""
from __future__ import annotations

from .base import PublishError, SESSION  # noqa: F401
from .douyin import DouyinPublisher
from .facebook import FacebookPublisher
from .linkedin import LinkedInPublisher
from .shopee import ShopeePublisher
from .shopify import ShopifyPublisher
from .threads import ThreadsPublisher
from .tiktok import TikTokPublisher
from .website import WebsitePublisher
from .wechat import WechatPublisher
from .x import XPublisher

PUBLISHERS = {p.key: p for p in (WechatPublisher(), WebsitePublisher(), LinkedInPublisher(),
                                 FacebookPublisher(), XPublisher(), ThreadsPublisher(), ShopifyPublisher(),
                                 TikTokPublisher(), DouyinPublisher(), ShopeePublisher())}

# 没有接口（或没连接账号）时可以「发到手机」：手机扫码打开文案页，一键复制后去 App 里发
HANDOFF_PLATFORMS = ("xiaohongshu", "douyin", "tiktok")

COPY_REASON = "这个平台没有开放发帖接口，复制后到平台里发"


def support(key: str) -> str:
    """api = 能自动发；copy = 只能复制。"""
    return "api" if key in PUBLISHERS else "copy"
