"""HTTP 层的错误分类、统一错误体和请求 ID 中间件。

错误体统一为 {"detail": <中文>, "error": {"type": <代码>, "request_id": ...}}。
detail 和以前完全一样（前端只读它）；error 是新增的，方便排查和前端按类型处理。
请求参数校验失败（422）的 detail 仍是 FastAPI 原来的列表，另在 error.message 给一句中文。
只有请求参数校验失败才算 422；接口 / 业务代码里自己建模型失败是服务端 bug，按 500 处理并记堆栈。
"""
from __future__ import annotations

import logging
import re
import time
from urllib.parse import parse_qsl, urlencode

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .llm.errors import (LLMAuthError, LLMBadResponse, LLMError, LLMRateLimited,
                         LLMTimeout, LLMUnavailable)
from .logging_setup import new_request_id, request_id_var, valid_request_id
from .publishers.base import PublishError

log = logging.getLogger("http")
access_log = logging.getLogger("access")

INTERNAL_MESSAGE = "服务内部出错了，请稍后再试；如果一直这样，把错误编号发给我们排查"
VALIDATION_MESSAGE = "请求参数格式不对，请检查后重试"
REQUEST_ID_HEADER = "X-Request-ID"


class ServiceError(Exception):
    """用户可见的业务错误。HTTP 层转成统一错误体，后台任务转成 job.error。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# 越具体的越靠前：LLMTimeout 是 LLMError 的子类
_LLM_TYPES = (
    (LLMTimeout, "llm_timeout"),
    (LLMRateLimited, "llm_rate_limited"),
    (LLMAuthError, "llm_auth"),
    (LLMBadResponse, "llm_bad_response"),
    (LLMUnavailable, "llm_unavailable"),
    (LLMError, "llm_error"),
)
_HTTP_TYPES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 409: "conflict", 413: "too_large", 429: "rate_limited"}


def _chain(exc: BaseException):
    """沿 __cause__ / __context__ 往下走：接口里常把 ServiceError 转成 HTTPException 再抛。"""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def error_type(exc: BaseException) -> str:
    """异常 → 错误类型代码。看整条异常链，取最根上的已知类型。"""
    chain = list(_chain(exc))
    for item in chain:  # 模型错误最具体，链上任何一层是它就用它
        for cls, code in _LLM_TYPES:
            if isinstance(item, cls):
                return code
    for item in chain:
        if isinstance(item, PublishError):
            return "publish_error"
        if isinstance(item, ServiceError):
            return "service_error"
        if isinstance(item, RequestValidationError):
            return "validation_error"
    if isinstance(exc, StarletteHTTPException):
        return _HTTP_TYPES.get(exc.status_code, "server_error" if exc.status_code >= 500 else "http_error")
    return "internal_error"


def classify(exc: BaseException) -> tuple[int, object, str]:
    """异常 → (HTTP 状态码, detail, 错误类型)。detail 保持各接口原来的写法。"""
    kind = error_type(exc)
    if isinstance(exc, StarletteHTTPException):
        return exc.status_code, exc.detail, kind
    if isinstance(exc, RequestValidationError):
        return 422, exc.errors(), kind
    if isinstance(exc, LLMError):
        return 502, exc.message, kind
    if isinstance(exc, (ServiceError, PublishError)):
        return exc.status_code, str(exc), kind
    return 500, INTERNAL_MESSAGE, "internal_error"


def error_body(detail, kind: str, *, message: str | None = None) -> dict:
    error = {"type": kind, "request_id": request_id_var.get()}
    if message:
        error["message"] = message
    return {"detail": detail, "error": error}


def error_response(status: int, detail, kind: str, *, headers=None, message: str | None = None) -> JSONResponse:
    return JSONResponse(error_body(detail, kind, message=message), status_code=status, headers=headers)


async def handle_known_error(request: Request, exc: Exception) -> JSONResponse:
    status, detail, kind = classify(exc)
    message = VALIDATION_MESSAGE if isinstance(exc, RequestValidationError) else None
    if status >= 500:
        log.warning("请求失败 type=%s status=%d", kind, status,
                    extra={"route": _route(request), "status": status, "error_type": kind})
    headers = getattr(exc, "headers", None)
    try:
        detail = jsonable_encoder(detail)
    except Exception:  # 列表里有不可序列化的东西时退回字符串
        detail = str(detail)
    return error_response(status, detail, kind, headers=headers, message=message)


def install_exception_handlers(app: FastAPI) -> None:
    # pydantic.ValidationError 故意不在这里：接口内部的校验失败交给最外层中间件，回 500 并记堆栈
    for cls in (StarletteHTTPException, RequestValidationError, ServiceError, PublishError, LLMError):
        app.add_exception_handler(cls, handle_known_error)


# ----------------------------------------------------------- 请求 ID + 访问日志
_HANDOFF_PATH = re.compile(r"^/m/[^/]+$")
_SECRET_QUERY = re.compile(r"(?i)key|token|secret|password|sign|code|auth|state|ticket")


def safe_path(path: str, query: str = "") -> str:
    """访问日志里的路径：/m/{token} 打码，查询参数里像密钥的值打码。"""
    if _HANDOFF_PATH.match(path):
        path = "/m/••••"
    if not query:
        return path
    try:
        pairs = parse_qsl(query, keep_blank_values=True)
    except ValueError:
        return path + "?…"
    masked = [(k, "••••" if _SECRET_QUERY.search(k) else v) for k, v in pairs]
    return path + "?" + urlencode(masked, safe="•")


def _route(request_or_scope) -> str | None:
    scope = request_or_scope.scope if hasattr(request_or_scope, "scope") else request_or_scope
    route = scope.get("route")
    return getattr(route, "path", None)


class RequestContextMiddleware:
    """最外层 ASGI 中间件：分配请求 ID、回写响应头、记访问日志、兜底未知异常。

    未知异常在这里转成 500 统一错误体（不外泄内部信息），堆栈带 request_id 进日志。
    放最外层，所以局域网拦截返回的 403 也有请求 ID。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = None
        for name, value in scope.get("headers") or []:
            if name == b"x-request-id":
                incoming = value.decode("latin-1", "replace").strip()
                break
        rid = incoming if valid_request_id(incoming) else new_request_id()
        token = request_id_var.set(rid)
        start = time.monotonic()
        state = {"status": None, "started": False}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                state["status"] = message["status"]
                state["started"] = True
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("未处理的异常", extra={"route": _route(scope),
                                               "path": safe_path(scope.get("path", ""))})
            if state["started"]:  # 响应已经开始发了，只能断开
                raise
            state["status"] = 500
            response = error_response(500, INTERNAL_MESSAGE, "internal_error")
            await response(scope, receive, send_wrapper)
        finally:
            status = state["status"] or 500
            latency = int((time.monotonic() - start) * 1000)
            query = (scope.get("query_string") or b"").decode("latin-1", "replace")
            level = logging.WARNING if status >= 500 else logging.INFO  # 堆栈已在上面单独记
            access_log.log(level, "%s %s %d %dms", scope.get("method"), safe_path(scope.get("path", ""), query),
                           status, latency,
                           extra={"method": scope.get("method"), "path": safe_path(scope.get("path", ""), query),
                                  "route": _route(scope), "status": status, "latency_ms": latency})
            request_id_var.reset(token)
