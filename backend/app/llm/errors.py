"""模型调用的错误分类。

每类错误带一句给用户看的中文（str(e) 就是它）和 retryable 标记；
detail 是给日志/用量记录看的技术摘要，已脱敏，绝不含密钥。
"""
from __future__ import annotations

import re

# 常见密钥形态：sk-xxx / Bearer xxx。上游错误文本偶尔会回显部分 key，一律打码。
_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-*.]{6,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-.=]+"),
)


def redact(text, secrets=()) -> str:
    """把文本里的密钥打码。secrets 是已知的明文 key，优先整段替换。"""
    out = "" if text is None else str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, "••••")
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("••••", out)
    return out


class LLMError(Exception):
    """模型调用失败的基类。默认不可重试。"""

    retryable = False
    default_message = "模型服务出错，请稍后再试"

    def __init__(self, message: str | None = None, *, detail: str = "",
                 status_code: int | None = None, retry_after: float | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)
        self.detail = detail
        self.status_code = status_code
        self.retry_after = retry_after


class LLMTimeout(LLMError):
    """等不到响应（读超时）。"""

    retryable = True
    default_message = "模型超时，稍后再试或在设置里换个快一点的模型"

    @classmethod
    def after(cls, seconds) -> "LLMTimeout":
        return cls(f"模型超时：等了 {seconds} 秒还没返回，稍后再试或在设置里换个快一点的模型",
                   detail=f"超时 {seconds}s")


class LLMRateLimited(LLMError):
    """429：账号并发或频率到上限。"""

    retryable = True
    default_message = "模型服务正忙（账号同时能处理的请求有限），请稍后再试"


class LLMAuthError(LLMError):
    """401/403 或没配 key。重试没用。"""

    retryable = False
    default_message = "模型密钥无效，请到设置里检查"


class LLMBadResponse(LLMError):
    """HTTP 成功但内容不对：不是 JSON、缺 choices、空内容。"""

    retryable = False
    default_message = "模型返回了无法解析的内容"


class LLMUnavailable(LLMError):
    """连不上或 5xx：服务暂时不可用。"""

    retryable = True
    default_message = "连不上模型服务，请检查网络或设置里的接口地址"
