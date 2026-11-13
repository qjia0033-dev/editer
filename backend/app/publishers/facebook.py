"""Facebook 主页发帖：Graph API POST /{page-id}/feed。

需要主页访问口令（Page access token），权限 pages_manage_posts + pages_read_engagement。
"""
from __future__ import annotations

import re

from . import meta
from .base import BasePublisher, PublishError, call, field, social_text

GRAPH = "https://graph.facebook.com"
DEFAULT_VERSION = "v24.0"
_LONG_HINT = "请换成长期 Page 口令（先 fb_exchange_token 换长期用户口令，再从 /me/accounts 取）"


class FacebookPublisher(BasePublisher):
    key = "facebook"
    name = "Facebook"
    modes = ["publish"]
    default_mode = "publish"
    fields = [
        field("page_id", "主页 ID", placeholder="1234567890", help="主页的数字 ID，在主页「关于」或 Graph API Explorer 里能看到"),
        field("access_token", "主页访问口令", secret=True, placeholder="EAAG…",
              help="用长期 Page 口令：先把用户口令换成长期口令（fb_exchange_token），再用 /me/accounts 取主页的 access_token；"
                   "Explorer 直接给的几小时就过期。权限要 pages_manage_posts 和 pages_read_engagement"),
        field("api_version", "Graph API 版本", required=False, placeholder=DEFAULT_VERSION, help="留空用 " + DEFAULT_VERSION),
    ]

    def _base(self, creds):
        return f"{GRAPH}/{creds.get('api_version') or DEFAULT_VERSION}"

    def normalize(self, creds):
        out = super().normalize(creds)
        if not out["page_id"].isdigit():
            raise PublishError("Facebook 主页 ID 应该是一串数字", 400)
        ver = out["api_version"]
        if ver:
            if re.fullmatch(r"\d+\.\d+", ver):
                ver = "v" + ver
            if not re.fullmatch(r"v\d+\.\d+", ver):
                raise PublishError("Graph API 版本要写成 v24.0 这种格式", 400)
            out["api_version"] = ver
        return out

    def test(self, creds):
        # Page 口令的 /me 就是主页本身；个人口令的 /me 是人，能读主页名但发不了帖
        resp = call(self.name, "GET", f"{self._base(creds)}/me",
                    params={"fields": "id,name", "access_token": creds["access_token"]})
        data = meta.check(self.name, resp, self.secret_values(creds), _LONG_HINT)
        if str(data.get("id") or "") != creds["page_id"]:
            raise PublishError("填的是个人口令，不是这个主页的 Page access token", 400)
        return {"ok": True, "account": data.get("name") or creds["page_id"]}

    def publish(self, version, creds, mode):
        text = social_text(version, self.key)
        resp = call(self.name, "POST", f"{self._base(creds)}/{creds['page_id']}/feed",
                    data={"message": text, "access_token": creds["access_token"]})
        data = meta.check(self.name, resp, self.secret_values(creds), _LONG_HINT)
        post_id = data.get("id") or ""
        return self.result("publish", post_id, f"https://www.facebook.com/{post_id}" if post_id else None,
                           raw_status=str(resp.status_code))
