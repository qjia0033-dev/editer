"""「发到手机」：把一版文案临时存 24 小时，手机扫码打开 /m/{token} 一键复制。

- 存在 data/handoff.json，只有文案，没有任何密钥；token 是 16 字节随机数（32 位十六进制）。
- 过期的写入时顺手清掉；最多留 300 条，超了丢最旧的。
"""
from __future__ import annotations

import html
import re
import secrets
import threading
import time
from urllib.parse import quote

from .storage import atomic_write_json, read_json

TTL_SECONDS = 24 * 3600
MAX_RECORDS = 300
TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_now = time.time  # 测试里替换掉

# 打开 App 的按钮（尽力而为：这些 scheme 都没有官方文档，打不开就让用户自己切到 App）。
# iOS 用 scheme；安卓用 intent:// 指定包名，打不开就退到官网（官网链接在装了 App 的手机上通常会跳进 App）。
# TikTok 安卓：东南亚/东亚是 com.ss.android.ugc.trill（aid 1180），其他地区是 com.zhiliaoapp.musically（1233）；
# 本工具主要面向马来西亚，安卓先试 trill，不是就退到 tiktok.com。
APP_LINKS = {
    "xiaohongshu": {"label": "打开小红书", "ios": "xhsdiscover://", "android": ("xhsdiscover", "com.xingin.xhs"),
                    "web": "https://www.xiaohongshu.com/"},
    "douyin": {"label": "打开抖音", "ios": "snssdk1128://", "android": ("snssdk1128", "com.ss.android.ugc.aweme"),
               "web": "https://www.douyin.com/"},
    "tiktok": {"label": "打开 TikTok", "ios": "snssdk1233://", "android": ("snssdk1180", "com.ss.android.ugc.trill"),
               "web": "https://www.tiktok.com/"},
}


def app_href(platform: str, user_agent: str = "") -> str:
    """按手机系统给打开 App 的链接；没有的平台返回空。"""
    link = APP_LINKS.get(platform or "")
    if not link:
        return ""
    if "android" in (user_agent or "").lower():
        scheme, pkg = link["android"]
        return (f"intent://#Intent;scheme={scheme};package={pkg};"
                f"S.browser_fallback_url={quote(link['web'], safe='')};end")
    return link["ios"]


class HandoffStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()

    def _load(self) -> dict:
        data = read_json(self.path, default=None) or {}
        items = data.get("items") if isinstance(data, dict) else None
        return items if isinstance(items, dict) else {}

    def create(self, platform: str, name: str, title: str, body: str, hashtags: list[str]) -> dict:
        now = _now()
        token = secrets.token_hex(16)
        rec = {"platform": platform, "name": name, "title": title, "body": body,
               "hashtags": list(hashtags or []), "created_at": now, "expires_at": now + TTL_SECONDS}
        with self._lock:
            items = {k: v for k, v in self._load().items() if v.get("expires_at", 0) > now}
            items[token] = rec
            if len(items) > MAX_RECORDS:
                for k in sorted(items, key=lambda k: items[k].get("created_at", 0))[:len(items) - MAX_RECORDS]:
                    del items[k]
            atomic_write_json(self.path, {"items": items})
        return {"token": token, **rec}

    def get(self, token: str) -> dict | None:
        if not TOKEN_RE.match(token or ""):
            return None
        rec = self._load().get(token)
        if not rec or rec.get("expires_at", 0) <= _now():
            return None
        return rec


_CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC",sans-serif;
background:#f4f7fb;color:#0e2236;padding:16px 16px 40px}
h1{font-size:18px;margin:4px 0 14px}.card{background:#fff;border-radius:16px;padding:14px;margin-bottom:14px;
box-shadow:0 1px 3px rgba(14,34,54,.08)}.lab{font-size:13px;color:#5b6b7b;margin-bottom:6px;display:flex;align-items:center}
.lab span{flex:1}textarea{width:100%;border:1px solid #dbe3ec;border-radius:10px;padding:10px;font:inherit;
resize:vertical;background:#fafcfe;color:inherit}button,a.app{display:block;width:100%;margin-top:10px;padding:14px;border:0;
border-radius:12px;background:#0b4a7a;color:#fff;font-size:17px;font-weight:600;text-align:center;text-decoration:none}
button.done{background:#1f8a4c}a.app{background:#ff2442}.tip{font-size:13px;color:#5b6b7b}
"""

_JS = """
function cp(id,btn){var t=document.getElementById(id);var ok=false;
try{t.removeAttribute('readonly');t.focus();t.select();t.setSelectionRange(0,t.value.length);ok=document.execCommand('copy');}catch(e){}
t.setAttribute('readonly','');t.blur();
if(!ok&&navigator.clipboard){navigator.clipboard.writeText(t.value).then(function(){mark(btn)});return}
if(ok){mark(btn)}else{btn.textContent='请长按上面的文字手动复制'}}
function mark(b){var o=b.getAttribute('data-l');b.textContent='已复制';b.className='done';
setTimeout(function(){b.textContent=o;b.className=''},1600)}
"""


def _block(idx: int, label: str, text: str, rows: int) -> str:
    tid = f"t{idx}"
    btn = f"复制{label}"
    return (f'<div class="card"><div class="lab"><span>{html.escape(label)}</span></div>'
            f'<textarea id="{tid}" rows="{rows}" readonly>{html.escape(text)}</textarea>'
            f'<button type="button" data-l="{html.escape(btn)}" onclick="cp(\'{tid}\',this)">{html.escape(btn)}</button></div>')


def render_page(rec: dict, user_agent: str = "") -> str:
    """手机页：标题 / 正文 / 话题各一个大的复制按钮，最后一个打开 App 的按钮。所有文案都转义。"""
    tags = " ".join(h if h.startswith("#") else "#" + h for h in (rec.get("hashtags") or []) if h)
    blocks, i = [], 0
    for label, text, rows in (("标题", rec.get("title") or "", 2), ("正文", rec.get("body") or "", 10),
                              ("话题", tags, 2)):
        if text.strip():
            i += 1
            blocks.append(_block(i, label, text, rows))
    whole = "\n\n".join(x for x in (rec.get("title") or "", rec.get("body") or "", tags) if x.strip())
    if i > 1:
        blocks.append(_block(9, "全部", whole, 4))
    href = app_href(rec.get("platform") or "", user_agent)
    app_html = ""
    if href:
        label = APP_LINKS[rec["platform"]]["label"]
        app_html = (f'<a class="app" href="{html.escape(href)}">{html.escape(label)}</a>'
                    '<p class="tip">按钮打不开的话，自己切到 App 里粘贴就行。</p>')
    left = max(0, int((rec.get("expires_at", 0) - _now()) // 3600))
    name = html.escape(rec.get("name") or "文案")
    return ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"robots\" content=\"noindex\"><meta name=\"referrer\" content=\"no-referrer\">"
            f"<title>{name} · 复制文案</title><style>{_CSS}</style></head><body>"
            f"<h1>{name}</h1>{''.join(blocks)}{app_html}"
            f"<p class=\"tip\">先复制，再打开 App 粘贴。这个页面约 {left} 小时后失效。</p>"
            f"<script>{_JS}</script></body></html>")


def render_missing() -> str:
    return ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>链接已失效</title>"
            f"<style>{_CSS}</style></head><body><h1>链接已失效</h1>"
            "<div class=\"card\">这个文案链接不存在或已超过 24 小时。请回到电脑上重新点「发到手机」。</div></body></html>")
