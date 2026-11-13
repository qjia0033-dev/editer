"""Facebook / Threads 共用：Meta Graph 错误码转中文。"""
from __future__ import annotations

from .base import PublishError, body_json, http_error, scrub

# Graph 错误码：190 token 失效；10、200–299 权限；4/17/32/613/80001 等限流
_RATE_CODES = {4, 17, 32, 613, 80001, 80002, 80006}


def check(name: str, resp, secrets=(), expired_hint: str = "请重新生成") -> dict:
    """2xx 返回 JSON；否则按 Graph 错误码/HTTP 状态码抛 PublishError。"""
    data = body_json(resp)
    if 200 <= resp.status_code < 300 and "error" not in data:
        return data
    err = data.get("error") if isinstance(data.get("error"), dict) else {}
    code = err.get("code")
    detail = scrub(err.get("error_user_msg") or err.get("message") or "", secrets)[:200]
    tail = f"（平台说：{detail}）" if detail else ""
    if code == 190:
        return _raise(f"{name}授权失效或权限不够：token 过期或被撤销，{expired_hint}{tail}")
    if code == 10 or (isinstance(code, int) and 200 <= code <= 299):
        return _raise(f"{name}授权失效或权限不够：token 缺少发帖权限{tail}")
    if code in _RATE_CODES:
        return _raise(f"{name}平台限流，请过一会儿再发")
    raise http_error(name, resp.status_code, detail)


def _raise(msg):
    raise PublishError(msg, 502)
