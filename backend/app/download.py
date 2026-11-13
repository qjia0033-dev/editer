"""出站下载（RSS、网页全文）：总时长和大小都有上限。

requests 的 timeout 只管单次读写，慢慢滴数据的服务器能一直拖下去；不开 stream 又会先把
整个响应读进内存再检查大小。这里边读边数：超过字节上限或总时限就停。
"""
from __future__ import annotations

import time

import requests

_CHUNK = 64 * 1024


class DownloadError(Exception):
    pass


def bounded_get(url: str, *, headers: dict, timeout: float, max_bytes: int, allow_redirects: bool = True):
    """GET 一个地址，返回 (response, 正文 bytes)。状态码 >= 400 时不读正文（返回 b""）。

    超过 max_bytes 或总耗时超过 timeout 抛 DownloadError；网络错误照常抛 requests 的异常。
    allow_redirects=False 时 3xx 原样返回（正文是 b""），由调用方自己决定跟不跟。
    """
    deadline = time.monotonic() + float(timeout)
    extra = {} if allow_redirects else {"allow_redirects": False}
    resp = requests.get(url, headers=headers, timeout=(min(10, timeout), timeout), stream=True, **extra)
    if not allow_redirects and resp.is_redirect:
        resp.close()
        return resp, b""
    try:
        if resp.status_code >= 400:
            return resp, b""
        declared = (getattr(resp, "headers", None) or {}).get("Content-Length")
        if declared and str(declared).isdigit() and int(declared) > max_bytes:
            raise DownloadError(f"内容太大（{int(declared) // 1024 // 1024} MB）")
        parts, size = [], 0
        for chunk in resp.iter_content(_CHUNK):
            size += len(chunk)
            if size > max_bytes:
                raise DownloadError(f"内容超过 {max_bytes // 1024 // 1024} MB")
            if time.monotonic() > deadline:
                raise DownloadError(f"下载超过 {timeout:g} 秒")
            parts.append(chunk)
        return resp, b"".join(parts)
    finally:
        resp.close()
