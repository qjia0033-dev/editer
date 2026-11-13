"""官网（WordPress）：REST API POST {site}/wp-json/wp/v2/posts，Basic 认证（用户名 + 应用密码）。

固定链接是「朴素」的站点没有 /wp-json/，自动改走 {site}/?rest_route=/wp/v2/…，并记住哪种能用。
地址只放行 https 且解析到公网 IP，发请求前再查一次，不跟随跳转。
"""
from __future__ import annotations

import threading

from .base import (BasePublisher, PublishError, article_html, body_json, call, check_public_https,
                   field, http_error, plain_digest)

_NOT_WP = "网站没返回 WordPress 的数据，可能不是 WordPress REST 接口（检查网站地址和固定链接设置）"
# 站点 → 能用的接口形式（"pretty" = /wp-json/，"query" = ?rest_route=）
_ROUTE_FORM: dict[str, str] = {}
_ROUTE_LOCK = threading.Lock()


def _json_or_none(resp):
    try:
        return resp.json()
    except ValueError:
        return None


class WebsitePublisher(BasePublisher):
    key = "website"
    name = "官网（WordPress）"
    modes = ["draft", "publish"]
    default_mode = "draft"
    fields = [
        field("site_url", "网站地址", placeholder="https://blog.example.com", help="WordPress 站点首页地址，必须 https"),
        field("username", "用户名", placeholder="editor", help="登录用户名或邮箱（不是显示名），账号要能写文章"),
        field("app_password", "应用密码", secret=True, placeholder="xxxx xxxx xxxx xxxx xxxx xxxx",
              help="后台「用户 → 个人资料 → 应用密码」生成；不是登录密码"),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        out["site_url"] = check_public_https(out["site_url"], "网站地址")
        try:
            out["username"].encode("latin-1")
        except UnicodeEncodeError:
            raise PublishError("请填登录用户名或邮箱（不是显示名）", 400) from None
        return out

    def _send(self, creds, site, form, method, path, params=None, **kw):
        if form == "query":
            url, params = f"{site}/", {"rest_route": f"/wp/v2/{path}", **(params or {})}
        else:
            url = f"{site}/wp-json/wp/v2/{path}"
        return call(self.name, method, url, params=params, auth=(creds["username"], creds["app_password"]),
                    allow_redirects=False, **kw)

    def _call(self, creds, method, path, params=None, **kw):
        site = check_public_https(creds["site_url"], "网站地址")
        with _ROUTE_LOCK:
            form = _ROUTE_FORM.get(site, "pretty")
        resp = self._send(creds, site, form, method, path, params, **kw)
        data = _json_or_none(resp)
        # /wp-json/ 404 或回的不是 JSON：换 ?rest_route= 再试一次
        if form == "pretty" and (resp.status_code == 404 or (resp.status_code < 300 and not isinstance(data, dict))):
            alt = self._send(creds, site, "query", method, path, params, **kw)
            alt_data = _json_or_none(alt)
            if isinstance(alt_data, dict) and alt.status_code < 300:
                with _ROUTE_LOCK:
                    _ROUTE_FORM[site] = "query"
                resp, data = alt, alt_data
            elif alt.status_code not in (404,) and isinstance(alt_data, dict):
                resp, data = alt, alt_data
        if 300 <= resp.status_code < 400:
            raise PublishError("网站地址发生了跳转，请填最终地址（注意 www 和 https）", 400)
        data = data if isinstance(data, dict) else {}
        if not 200 <= resp.status_code < 300:
            raise http_error(self.name, resp.status_code, data.get("message") or "", self.secret_values(creds))
        if not data.get("id"):
            raise PublishError(_NOT_WP, 502)
        return resp, data

    def test(self, creds):
        _, data = self._call(creds, "GET", "users/me", params={"context": "edit"})
        out = {"ok": True, "account": data.get("name") or creds["username"]}
        caps = data.get("capabilities")
        if isinstance(caps, dict):
            if not caps.get("edit_posts"):
                raise PublishError("这个账号没有写文章权限（要作者或以上角色）", 400)
            if not caps.get("publish_posts"):
                out["note"] = "只能存草稿，不能直接发布"
        return out

    def publish(self, version, creds, mode):
        title = (version.get("title") or "").strip()
        if not title:
            raise PublishError("官网文章要有标题", 400)
        status = "publish" if mode == "publish" else "draft"
        resp, data = self._call(creds, "POST", "posts", json={
            "title": title, "content": article_html(version),
            "excerpt": plain_digest(version), "status": status})
        return self.result(status, data.get("id"), data.get("link"), raw_status=data.get("status") or "")
