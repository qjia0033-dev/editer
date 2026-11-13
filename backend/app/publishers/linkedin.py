"""LinkedIn 发帖：Posts API POST /rest/posts。帖子 id 在响应头 x-restli-id。

个人号要 w_member_social（发帖身份可留空，用 openid+profile 从 userinfo 自动取），
公司主页要 w_organization_social，且账号在主页有发帖角色。
"""
from __future__ import annotations

import re

from .. import platforms as platforms_mod
from .base import (BasePublisher, PublishError, body_json, call, clean_bullets, clean_tags,
                   field, http_error)

API = "https://api.linkedin.com/rest"
USERINFO = "https://api.linkedin.com/v2/userinfo"
DEFAULT_VERSION = "202604"
LIMIT = 3000
# 能以主页名义发帖的角色
_POSTER_ROLES = {"ADMINISTRATOR", "DIRECT_SPONSORED_CONTENT_POSTER", "CONTENT_ADMIN"}


def commentary(version: dict) -> str:
    return platforms_mod.linkedin_commentary(version.get("body") or "", clean_bullets(version),
                                             clean_tags(version, "linkedin"))


class LinkedInPublisher(BasePublisher):
    key = "linkedin"
    name = "LinkedIn"
    modes = ["publish"]
    default_mode = "publish"
    fields = [
        field("author_urn", "发帖身份 URN", required=False,
              placeholder="留空 = 口令本人；公司主页填 urn:li:organization:123",
              help="个人号留空，测试连接时自动从口令取（口令要带 openid、profile）；公司主页填 urn:li:organization:…"),
        field("access_token", "访问口令", secret=True, placeholder="AQV…",
              help="OAuth 2.0 口令；个人号要 w_member_social（+ openid profile），公司主页要 w_organization_social"),
        field("api_version", "API 版本（YYYYMM）", required=False, placeholder=DEFAULT_VERSION,
              help="LinkedIn-Version 请求头，留空用 " + DEFAULT_VERSION),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        if out["author_urn"] and not re.fullmatch(r"urn:li:(person|organization):[A-Za-z0-9_-]+", out["author_urn"]):
            raise PublishError("LinkedIn 发帖身份要写成 urn:li:person:… 或 urn:li:organization:…", 400)
        if out["api_version"] and not re.fullmatch(r"20\d{4}", out["api_version"]):
            raise PublishError("LinkedIn API 版本要写成 6 位年月，比如 " + DEFAULT_VERSION, 400)
        return out

    def _headers(self, creds):
        return {"Authorization": f"Bearer {creds['access_token']}",
                "LinkedIn-Version": creds.get("api_version") or DEFAULT_VERSION,
                "X-Restli-Protocol-Version": "2.0.0", "Content-Type": "application/json"}

    def _check(self, resp, creds):
        if 200 <= resp.status_code < 300:
            return
        data = body_json(resp)
        raise http_error(self.name, resp.status_code, data.get("message") or "", self.secret_values(creds))

    def _userinfo(self, creds) -> dict | None:
        """口令本人的 sub 和名字；口令没带 openid/profile（403）时返回 None。"""
        resp = call(self.name, "GET", USERINFO, headers={"Authorization": f"Bearer {creds['access_token']}"})
        if resp.status_code == 403:
            return None
        self._check(resp, creds)
        return body_json(resp)

    def _person_urn(self, creds) -> tuple[str, str]:
        """返回（口令本人的 URN, 名字）；对不上填的 URN 就报错。"""
        info = self._userinfo(creds)
        urn = creds.get("author_urn") or ""
        if info is None or not info.get("sub"):
            if not urn:
                raise PublishError("口令里取不到你的个人 ID：授权时加上 openid 和 profile，或手动填 urn:li:person:…", 400)
            return urn, ""
        own = "urn:li:person:" + str(info["sub"])
        if urn and urn != own:
            raise PublishError(f"发帖身份和口令不是同一个人，应为 {own}", 400)
        return own, info.get("name") or ""

    def _test_org(self, creds, urn):
        # 查角色要 r_organization_admin；没这个权限就测不出能不能发帖
        resp = call(self.name, "GET", f"{API}/organizationAcls", headers=self._headers(creds),
                    params={"q": "roleAssignee", "state": "APPROVED"})
        if resp.status_code == 403:
            return {"ok": True, "account": urn,
                    "note": "口令有效，但没有 r_organization_admin 权限，测不出能不能以主页发帖，以实际发帖为准"}
        self._check(resp, creds)
        roles = {str(e.get("role") or "") for e in (body_json(resp).get("elements") or [])
                 if isinstance(e, dict) and e.get("organization") == urn}
        if not roles & _POSTER_ROLES:
            raise PublishError("这个账号在该公司主页没有发帖角色（要管理员或内容管理员）", 400)
        name = ""
        resp = call(self.name, "GET", f"{API}/organizations/{urn.rsplit(':', 1)[1]}", headers=self._headers(creds))
        if resp.status_code == 200:
            name = body_json(resp).get("localizedName") or ""
        return {"ok": True, "account": name or urn}

    def test(self, creds):
        urn = creds.get("author_urn") or ""
        if urn.startswith("urn:li:organization:"):
            return self._test_org(creds, urn)
        own, name = self._person_urn(creds)
        out = {"ok": True, "account": name or own}
        if own != urn:
            out["creds_update"] = {"author_urn": own}
        return out

    def publish(self, version, creds, mode):
        text = commentary(version)
        if len(text) > LIMIT:
            raise PublishError(f"LinkedIn 正文加话题标签超过 {LIMIT} 字（现在 {len(text)}），请删减", 400)
        urn = creds.get("author_urn") or ""
        update = None
        if not urn:
            urn, _ = self._person_urn(creds)
            update = {"author_urn": urn}
        payload = {
            "author": urn,
            "commentary": text,
            "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                             "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        resp = call(self.name, "POST", f"{API}/posts", headers=self._headers(creds), json=payload)
        self._check(resp, creds)
        post = resp.headers.get("x-restli-id") or ""
        return self.result("publish", post, f"https://www.linkedin.com/feed/update/{post}/" if post else None,
                           raw_status=str(resp.status_code), creds_update=update)
