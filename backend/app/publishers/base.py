"""自动发布的公共部分：错误、HTTP 出口、内容转换、地址校验。

- 所有平台请求都走模块级 SESSION.request，测试只要替换它就不会联网。
- 错误信息一律中文、不带 token；日志只记平台名和状态码，不记 URL（URL 里可能有 token）。
"""
from __future__ import annotations

import html
import ipaddress
import logging
import re
import socket
from typing import Protocol
from urllib.parse import urlsplit

import requests


log = logging.getLogger("publishers")

SESSION = requests.Session()
TIMEOUT = 30
MODES = ("draft", "publish")



class PublishError(Exception):
    """用户可见的发布错误（中文、不含密钥）。status_code：本地校验 400，平台出错 502。"""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class Publisher(Protocol):
    key: str
    name: str
    fields: list[dict]
    modes: list[str]
    default_mode: str

    def normalize(self, creds: dict) -> dict: ...
    def test(self, creds: dict) -> dict: ...
    def publish(self, version: dict, creds: dict, mode: str) -> dict: ...


def field(name, label, *, secret=False, required=True, placeholder="", help=""):
    return {"name": name, "label": label, "secret": secret, "required": required,
            "placeholder": placeholder, "help": help}


MODE_LABELS = {"draft": "存草稿", "publish": "直接发布"}


class BasePublisher:
    key = ""
    name = ""
    fields: list[dict] = []
    modes: list[str] = ["publish"]
    default_mode = "publish"
    mode_labels: dict = MODE_LABELS

    def secret_values(self, creds: dict) -> list[str]:
        return [str(creds.get(f["name"]) or "") for f in self.fields if f["secret"]]

    def normalize(self, creds: dict) -> dict:
        """保存前校验/规范化。默认只去空白、检查必填。"""
        out = {f["name"]: str(creds.get(f["name"]) or "").strip() for f in self.fields}
        missing = [f["label"] for f in self.fields if f["required"] and not out[f["name"]]]
        if missing:
            raise PublishError(f"{self.name}还缺：" + "、".join(missing), 400)
        return out

    def result(self, mode, remote_id, url=None, raw_status="", note=""):
        return {"ok": True, "mode": mode, "remote_id": str(remote_id or ""), "url": url,
                "raw_status": raw_status, "note": note}


# ---------------------------------------------------------------- HTTP

def scrub(text: str, secrets) -> str:
    """把错误文本里出现的密钥换成 ••••。"""
    text = str(text or "")
    for s in secrets or []:
        if s and len(s) >= 4:
            text = text.replace(s, "••••")
    return text


def call(name: str, method: str, url: str, **kw) -> requests.Response:
    """统一出口：30 秒超时；网络错误不把异常原文（含 URL/token）抛给用户。"""
    kw.setdefault("timeout", TIMEOUT)
    try:
        return SESSION.request(method, url, **kw)
    except requests.Timeout:
        log.warning("publish %s timeout", name)
        t = kw["timeout"]
        secs = max(t) if isinstance(t, tuple) else t
        raise PublishError(f"{name}超过 {secs} 秒没响应，请稍后再试", 502) from None
    except requests.RequestException as e:
        log.warning("publish %s network error: %s", name, type(e).__name__)
        raise PublishError(f"连不上{name}，请检查网络后再试", 502) from None
    except UnicodeError:
        # Basic 认证按 latin-1 编码，中文用户名会在这里炸
        raise PublishError(f"{name}的账号或口令里有不支持的字符（用户名请填登录名，不要填中文显示名）", 400) from None


def body_json(resp) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def http_error(name: str, status: int, detail: str = "", secrets=()) -> PublishError:
    """按 HTTP 状态码给中文提示。detail 是平台原话（已去密钥、截短）。"""
    detail = scrub(detail, secrets).strip()[:200]
    tail = f"（平台说：{detail}）" if detail else ""
    if status in (401, 403):
        msg = f"{name}授权失效或权限不够，请重新授权或检查权限范围{tail}"
    elif status == 402:
        msg = f"{name}账户额度不足或需要付费套餐{tail}"
    elif status == 404:
        msg = f"{name}找不到这个账号或页面，请检查填的 ID{tail}"
    elif status == 429:
        msg = f"{name}平台限流，请过一会儿再发"
    elif status >= 500:
        msg = f"{name}服务暂时出错（{status}），请稍后再试"
    else:
        msg = f"{name}拒绝了这次请求（{status}）{tail}"
    log.warning("publish %s http %s", name, status)
    return PublishError(msg, 502)


# ---------------------------------------------------------------- 内容转换

_H_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_LI_RE = re.compile(r"^\s*(?:[-*•·]|\d+[.、)])\s+(.*)$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def _inline(text: str) -> str:
    return _BOLD_RE.sub(r"<strong>\1</strong>", html.escape(text, quote=False))


def md_to_html(text: str) -> str:
    """极简 Markdown → HTML：#/## → h2，### 以下 → h3，- / 1. 列表 → ul，空行分段，段内换行 → br。"""
    out, para, items = [], [], []

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
            para.clear()

    def flush_list():
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
            items.clear()

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
            continue
        m = _H_RE.match(line)
        if m:
            flush_para()
            flush_list()
            tag = "h2" if len(m.group(1)) <= 2 else "h3"
            out.append(f"<{tag}>{_inline(m.group(2).strip())}</{tag}>")
            continue
        m = _LI_RE.match(line)
        if m:
            flush_para()
            items.append(m.group(1).strip())
            continue
        flush_list()
        para.append(line)
    flush_para()
    flush_list()
    return "\n".join(out)


def article_html(version: dict) -> str:
    body = md_to_html(version.get("body") or "")
    bullets = [re.sub(r"^[\s•·\-\*–—]+", "", item).strip() for item in version.get("bullets") or []]
    items = "".join(f"<li>{_inline(item)}</li>" for item in bullets if item)
    return "\n".join(part for part in (body, f"<ul>{items}</ul>" if items else "") if part)


def plain_digest(version: dict, limit: int = 120) -> str:
    digest = (version.get("digest") or "").strip()
    if digest:
        return digest
    body = re.sub(r"^#+\s*", "", (version.get("body") or "").strip(), flags=re.M)
    return re.sub(r"\s+", " ", body)[:limit]


# ---------------------------------------------------------------- 地址校验（防 SSRF）

def _getaddrinfo(host, port):
    return socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)


def _bad_ip(ip) -> bool:
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified or not ip.is_global)


def check_public_https(url: str, name: str = "网址", allow_query: bool = False) -> str:
    """只放行 https 且解析到公网 IP 的地址；返回去掉末尾 / 的地址。
    allow_query=True：媒体文件链接常带签名参数，允许 ?query（仍不许账号密码和 #）。"""
    url = (url or "").strip()
    if not allow_query:
        url = url.rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise PublishError(f"{name}必须是 https:// 开头的完整地址", 400)
    if parts.username or parts.password or parts.fragment or (parts.query and not allow_query):
        raise PublishError(f"{name}里不要带账号密码、? 或 #" if not allow_query else f"{name}里不要带账号密码或 #", 400)
    host = parts.hostname
    try:
        ip = ipaddress.ip_address(host)
        addrs = [ip]
    except ValueError:
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            raise PublishError(f"{name}不能指向本机或内网", 400) from None
        try:
            infos = _getaddrinfo(host, parts.port or 443)
        except OSError:
            raise PublishError(f"{name}的域名解析不了，请检查拼写", 400) from None
        addrs = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    if not addrs or any(_bad_ip(a) for a in addrs):
        raise PublishError(f"{name}不能指向本机或内网", 400)
    return url
