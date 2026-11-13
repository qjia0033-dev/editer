"""自动发布的公共部分：错误、HTTP 出口、内容转换、地址校验。

- 所有平台请求都走模块级 SESSION.request，测试只要替换它就不会联网。
- 错误信息一律中文、不带 token；日志只记平台名和状态码，不记 URL（URL 里可能有 token）。
"""
from __future__ import annotations

import contextvars
import html
import ipaddress
import logging
import re
import socket
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool

from .. import platforms as platforms_mod

log = logging.getLogger("publishers")

SESSION = requests.Session()
TIMEOUT = 30
MODES = ("draft", "publish")

# 下载用户给的媒体链接时打开：在真正连上的 IP 上再查一次公网（见 _GuardedHTTPSConnection）
_PUBLIC_ONLY = contextvars.ContextVar("publish_public_only", default=False)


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


def field(name, label, *, secret=False, required=True, placeholder="", help="", keep=False):
    """keep=True：自动填的非密钥字段（如授权换到的 open_id），保存时留空 = 沿用旧值。"""
    out = {"name": name, "label": label, "secret": secret, "required": required,
           "placeholder": placeholder, "help": help}
    if keep:
        out["keep"] = True
    return out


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

    def result(self, mode, remote_id, url=None, raw_status="", note="", creds_update=None):
        """creds_update：要写回账号存储的字段（比如自动取到的 URN），路由层负责保存。"""
        out = {"ok": True, "mode": mode, "remote_id": str(remote_id or ""), "url": url,
               "raw_status": raw_status, "note": note}
        if creds_update:
            out["creds_update"] = creds_update
        return out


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

def clean_tags(version: dict, platform_key: str) -> list[str]:
    spec = platforms_mod.PLATFORMS.get(platform_key) or {}
    return platforms_mod._clean_tags(version.get("hashtags") or [], spec.get("tags_style", "hash"))


def clean_bullets(version: dict) -> list[str]:
    return platforms_mod._clean_bullets(version.get("bullets") or [])


def social_text(version: dict, platform_key: str, tags: list[str] | None = None) -> str:
    """社媒纯文本：正文 + 卖点（• 开头）+ 话题标签。"""
    text = (version.get("body") or "").strip()
    bullets = clean_bullets(version)
    if bullets:
        text += "\n\n" + "\n".join("• " + b for b in bullets)
    tags = clean_tags(version, platform_key) if tags is None else tags
    if tags:
        text += "\n\n" + " ".join(tags)
    return text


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


def bullets_html(bullets: list[str]) -> str:
    if not bullets:
        return ""
    return "<ul>" + "".join(f"<li>{_inline(b)}</li>" for b in bullets) + "</ul>"


def article_html(version: dict) -> str:
    """文章类平台正文：Markdown 正文 + 卖点列表。"""
    parts = [md_to_html(version.get("body") or ""), bullets_html(clean_bullets(version))]
    return "\n".join(p for p in parts if p)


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


class _GuardedHTTPSConnection(HTTPSConnection):
    """防 DNS 重绑定：check_public_https 解析一次，真正连接时又解析一次，两次可能不同。
    所以下载媒体时在连上之后、发请求之前，按对端 IP 再查一遍。
    走代理（隧道）时对端是代理本身，查不了：代理环境变量会绕过这层检查。"""

    def _new_conn(self):
        sock = super()._new_conn()
        if _PUBLIC_ONLY.get() and self._tunnel_host is None:
            try:
                ip = ipaddress.ip_address(str(sock.getpeername()[0]).split("%")[0])
            except (OSError, ValueError, IndexError):
                ip = None
            if ip is None or _bad_ip(ip):
                sock.close()
                raise PublishError("媒体链接不能指向本机或内网", 400)
        return sock


class _GuardedPool(HTTPSConnectionPool):
    ConnectionCls = _GuardedHTTPSConnection


class _GuardedAdapter(HTTPAdapter):
    def init_poolmanager(self, *a, **kw):
        super().init_poolmanager(*a, **kw)
        self.poolmanager.pool_classes_by_scheme = {**self.poolmanager.pool_classes_by_scheme, "https": _GuardedPool}


SESSION.mount("https://", _GuardedAdapter())


# ---------------------------------------------------------------- 媒体（视频/图片链接）

MEDIA_TYPES = {"video": "视频", "photos": "图片"}
_EXT_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
              ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_REDIRECTS = (301, 302, 303, 307, 308)


def utf16_len(text: str) -> int:
    """TikTok 按 UTF-16 码元计长度（emoji 算 2）。"""
    return len((text or "").encode("utf-16-le")) // 2


def check_media(version: dict, platform_name: str, *, max_photos: int, required: bool = True) -> dict | None:
    """校验 version["media"]：{"type": video|photos, "urls": [...], "cover_index"?}。返回规范化后的 media。"""
    media = version.get("media") or None
    urls = [str(u or "").strip() for u in ((media or {}).get("urls") or []) if str(u or "").strip()]
    if not media or not urls:
        if required:
            raise PublishError(f"{platform_name}不能发纯文字，请附上视频或图片链接", 400)
        return None
    kind = media.get("type") or ""
    if kind not in MEDIA_TYPES:
        raise PublishError("媒体类型只能是视频（video）或图片（photos）", 400)
    if kind == "video" and len(urls) != 1:
        raise PublishError(f"{platform_name}一条视频只能放 1 个视频链接", 400)
    if kind == "photos" and len(urls) > max_photos:
        raise PublishError(f"{platform_name}图文最多 {max_photos} 张图片（现在 {len(urls)} 张）", 400)
    for u in urls:
        parts = urlsplit(u)
        if parts.scheme != "https" or not parts.hostname or len(u) > 2048:
            raise PublishError(f"{MEDIA_TYPES[kind]}链接必须是 https:// 开头的完整地址：{u[:80]}", 400)
    cover = media.get("cover_index")
    cover = 0 if cover in (None, "") else cover
    if not isinstance(cover, int) or not 0 <= cover < len(urls):
        raise PublishError("封面序号超出图片数量", 400)
    return {"type": kind, "urls": urls, "cover_index": cover}


def download_public(name: str, url: str, max_bytes: int, kind: str) -> tuple[bytes, str]:
    """流式下载公网 https 媒体：每一跳都过 SSRF 检查、不自动跟随跳转、超过上限立刻中断。
    kind: video / photos。返回 (内容, content-type)。"""
    label = MEDIA_TYPES.get(kind, "媒体")
    prefix = "video/" if kind == "video" else "image/"
    cap_mb = max_bytes // (1024 * 1024)
    cur = url
    for _ in range(4):
        check_public_https(cur, f"{label}链接", allow_query=True)
        flag = _PUBLIC_ONLY.set(True)
        try:
            resp = call(name, "GET", cur, stream=True, allow_redirects=False)
        finally:
            _PUBLIC_ONLY.reset(flag)
        try:
            if resp.status_code in _REDIRECTS:
                loc = (resp.headers or {}).get("Location") or ""
                if not loc:
                    raise PublishError(f"{label}链接跳转地址为空", 400)
                cur = urljoin(cur, loc)
                continue
            if resp.status_code != 200:
                raise PublishError(f"{label}链接下载失败（{resp.status_code}），请确认链接能公开打开", 400)
            ctype = str((resp.headers or {}).get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype in ("", "application/octet-stream", "binary/octet-stream"):
                ext = "." + urlsplit(cur).path.rsplit(".", 1)[-1].lower() if "." in urlsplit(cur).path else ""
                ctype = _EXT_TYPES.get(ext, ctype)
            if not ctype.startswith(prefix):
                raise PublishError(f"链接不是{label}文件（类型 {ctype or '未知'}）", 400)
            try:
                size = int((resp.headers or {}).get("Content-Length") or 0)
            except ValueError:
                size = 0
            if size > max_bytes:
                raise PublishError(f"{label}超过 {cap_mb}MB，请压缩后再发", 400)
            buf = bytearray()
            try:
                for chunk in resp.iter_content(64 * 1024):
                    buf += chunk
                    if len(buf) > max_bytes:
                        raise PublishError(f"{label}超过 {cap_mb}MB，请压缩后再发", 400)
            except requests.RequestException:
                raise PublishError(f"{label}下载中断，请稍后再试", 502) from None
            if not buf:
                raise PublishError(f"{label}链接下载到的是空文件", 400)
            return bytes(buf), ctype
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()
    raise PublishError(f"{label}链接跳转次数太多", 400)


def plain_text(version: dict, platform_key: str) -> str:
    """纯文本正文（电商描述用）：去掉 Markdown 标题符和加粗，再接卖点和话题。"""
    body = re.sub(r"^#{1,6}\s*", "", (version.get("body") or "").strip(), flags=re.M)
    body = _BOLD_RE.sub(r"\1", body)
    return social_text({**version, "body": body}, platform_key)
