"""X（推特）发帖：API v2 POST /2/tweets，OAuth 1.0a 用户签名（HMAC-SHA1）。

用开发者后台「Keys and tokens」里的 API Key/Secret + Access Token/Secret，这四个不过期；
OAuth 2.0 用户口令 2 小时就过期，后台的 Bearer Token 是应用口令、不能发帖，所以都不用。
多数应用要付费档才有写权限。超 280 加权字符直接拒绝，不偷偷截断。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets as _secrets
import time
from urllib.parse import quote

from .. import platforms as platforms_mod
from .base import BasePublisher, PublishError, body_json, call, field, http_error, social_text

API = "https://api.x.com/2"
LIMIT = 280


def tweet_text(version: dict) -> str:
    text = social_text(version, "x")
    n = platforms_mod.measure("x_weighted", text)
    if n > LIMIT:
        raise PublishError(f"X 帖子超出 {LIMIT} 加权字符（现在 {n}，中文和 • → … 等符号按 2 算、链接按 23 算），请先缩短再发", 400)
    return text


def _enc(s) -> str:
    return quote(str(s), safe="~-._")


def oauth1_header(method: str, url: str, creds: dict, params: dict | None = None,
                  nonce: str | None = None, timestamp: str | None = None) -> str:
    """RFC 5849 签名。JSON 请求体不进签名，只签查询参数和 oauth_*。"""
    oauth = {
        "oauth_consumer_key": creds["api_key"],
        "oauth_nonce": nonce or _secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": timestamp or str(int(time.time())),
        "oauth_token": creds["access_token"],
        "oauth_version": "1.0",
    }
    pairs = sorted((_enc(k), _enc(v)) for k, v in {**(params or {}), **oauth}.items())
    base = "&".join([method.upper(), _enc(url), _enc("&".join(f"{k}={v}" for k, v in pairs))])
    key = f"{_enc(creds['api_secret'])}&{_enc(creds['access_token_secret'])}"
    sig = base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    oauth["oauth_signature"] = sig
    return "OAuth " + ", ".join(f'{_enc(k)}="{_enc(v)}"' for k, v in sorted(oauth.items()))


class XPublisher(BasePublisher):
    key = "x"
    name = "X"
    modes = ["publish"]
    default_mode = "publish"
    fields = [
        field("api_key", "API Key", placeholder="Consumer Key",
              help="开发者后台 → 应用 → Keys and tokens → Consumer Keys"),
        field("api_secret", "API Key Secret", secret=True),
        field("access_token", "Access Token", secret=True, placeholder="数字-开头",
              help="同一页 Authentication Tokens → Access Token and Secret；应用权限要先设成 Read and write 再生成"),
        field("access_token_secret", "Access Token Secret", secret=True),
    ]

    def _check(self, resp, creds):
        if 200 <= resp.status_code < 300:
            return body_json(resp)
        data = body_json(resp)
        detail = str(data.get("detail") or data.get("title") or "")
        kind = str(data.get("type") or "")
        both = (kind + " " + detail).lower()
        if resp.status_code in (402, 403) and "credit" in both:
            raise PublishError("X 账户额度用完了，到开发者后台充值后再发", 502)
        if resp.status_code == 403:
            if "client-not-enrolled" in both:
                raise PublishError("X 应用没有写权限：发帖要开通付费的 API 档位", 502)
            if "duplicate" in both:
                raise PublishError("内容和最近一条重复，X 不让发", 502)
            if "unsupported-authentication" in both or "application-only" in both:
                raise PublishError("填的是应用口令，不是用户口令：要用 Access Token 和 Secret", 502)
            if "oauth1-permissions" in both or "read-only" in both:
                raise PublishError("X 应用是只读权限：后台改成 Read and write，再重新生成 Access Token", 502)
        raise http_error(self.name, resp.status_code, detail, self.secret_values(creds))

    def _headers(self, method, url, creds, params=None):
        missing = [f["label"] for f in self.fields if not creds.get(f["name"])]
        if missing:
            raise PublishError("X 账号信息不全，请在发布设置里补上：" + "、".join(missing), 400)
        return {"Authorization": oauth1_header(method, url, creds, params)}

    def test(self, creds):
        url = f"{API}/users/me"
        resp = call(self.name, "GET", url, headers=self._headers("GET", url, creds))
        data = (self._check(resp, creds).get("data") or {})
        return {"ok": True, "account": "@" + data["username"] if data.get("username") else "X 账号"}

    def publish(self, version, creds, mode):
        text = tweet_text(version)
        url = f"{API}/tweets"
        resp = call(self.name, "POST", url, headers=self._headers("POST", url, creds), json={"text": text})
        data = (self._check(resp, creds).get("data") or {})
        tid = data.get("id") or ""
        return self.result("publish", tid, f"https://x.com/i/web/status/{tid}" if tid else None,
                           raw_status=str(resp.status_code))
