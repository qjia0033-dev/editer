"""OpenAI 兼容的 /chat/completions Provider（DeepSeek / Moonshot / OpenRouter 等）。

- 一次 chat() 有一个总时限（默认 REWRITE_TIMEOUT_SECONDS）：排队、每次尝试、退避都从里面扣，
  用完就不再重试。连接超时最多 10 秒，读超时 = 剩下的时间。
- 只重试「请求肯定没被处理」的情况：429、连不上（建连失败 / 连接超时）、带 Retry-After 的 503。
  请求可能已经到了服务端的（5xx、408、读一半断开）默认不重试，免得同一段内容生成、计费好几遍；
  LLM_RETRY_SERVER_ERRORS=true 才重试。读超时另看 LLM_RETRY_TIMEOUTS。
- 全局信号量限制同时在途的请求数（MODEL_CONCURRENCY，第一次用时才读，.env 已加载），
  退避等待时不占名额；排队也算进总时限。
- 一次 chat() 记一条用量：attempts 是尝试次数，latency_ms 只算真正在请求上的时间（不含退避），
  各次尝试的 token 合计。日志和异常里绝不出现 key。
"""
from __future__ import annotations

import logging
import os
import random
import re
import threading
import time

import requests
from urllib3.exceptions import ConnectTimeoutError

from .base import ChatResult, Usage
from .errors import (LLMAuthError, LLMBadResponse, LLMError, LLMRateLimited,
                     LLMTimeout, LLMUnavailable, redact)

log = logging.getLogger("llm")


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, "") or default))
    except ValueError:
        return default


def _env_bool(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() == "true"


# 账号并发上限：Kimi 免费档同时只能 1 个请求，DeepSeek 建议 4。所有 Provider 共用。
# 第一次调用时才建：导入本模块时 .env 可能还没加载
_slots = None
_slots_lock = threading.Lock()


def model_slots() -> threading.BoundedSemaphore:
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(_env_int("MODEL_CONCURRENCY", 1, minimum=1))
        return _slots


_RETRY_AFTER_TEXT = re.compile(r"after (\d+(?:\.\d+)?) seconds?", re.IGNORECASE)
_STATUS_MESSAGES = {
    401: "模型密钥无效，请到设置里检查",
    403: "模型账号没有权限调用这个模型",
}
_MIN_ATTEMPT_SECONDS = 1.0  # 剩余时间不到这么多就不再重试


def _retry_after(response, *, header_only: bool = False) -> float | None:
    """读服务端建议的等待秒数：Retry-After 头（秒）优先，其次正文里的 after N seconds。"""
    header = (getattr(response, "headers", None) or {}).get("Retry-After")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass  # HTTP 日期格式不解析，走退避
    if header_only:
        return None
    match = _RETRY_AFTER_TEXT.search(getattr(response, "text", "") or "")
    return float(match.group(1)) + 1 if match else None


def _never_sent(exc: BaseException) -> bool:
    """连接都没建起来（拒绝连接、DNS 失败、建连超时）：请求肯定没到服务端，重发安全。"""
    seen, todo = set(), [exc]
    while todo:
        item = todo.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, (ConnectTimeoutError, requests.ConnectTimeout)):
            return True  # urllib3 2.x 的 NewConnectionError / NameResolutionError 都是它的子类
        todo.append(getattr(item, "reason", None))
        todo.append(item.__cause__)
        todo.append(item.__context__)
        todo.extend(a for a in getattr(item, "args", ()) if isinstance(a, BaseException))
    return False


def _add_usage(total: dict | None, usage) -> dict | None:
    """把一次尝试的 token 用量加进合计。"""
    if not isinstance(usage, dict):
        return total
    out = dict(total or {})
    for key, value in usage.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = out.get(key, 0) + value
    return out


class OpenAICompatProvider:
    def __init__(self, *, base_url: str, api_key: str, model: str, name: str = "openai_compat",
                 temperature: float = 0.3, max_tokens: int = 0, timeout: float = 600,
                 max_retries: int | None = None, retry_timeouts: bool | None = None,
                 retry_server_errors: bool | None = None,
                 backoff_base: float = 1.0, backoff_cap: float = 30.0,
                 session=None, slots=None, recorder=None, sleep=time.sleep, clock=time.monotonic):
        self.name = name
        self.base_url = (base_url or "").rstrip("/")
        self._api_key = api_key or ""
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.max_retries = _env_int("LLM_MAX_RETRIES", 3) if max_retries is None else max_retries
        self.retry_timeouts = _env_bool("LLM_RETRY_TIMEOUTS") if retry_timeouts is None else retry_timeouts
        self.retry_server_errors = (_env_bool("LLM_RETRY_SERVER_ERRORS") if retry_server_errors is None
                                    else retry_server_errors)
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.session = session or requests.Session()
        self._slots = slots
        self.recorder = recorder
        self._sleep = sleep
        self._clock = clock

    @property
    def slots(self):
        return self._slots or model_slots()

    def __repr__(self) -> str:  # 不把 key 带进 repr
        return f"<OpenAICompatProvider {self.name} {self.model} @ {self.base_url}>"

    # ------------------------------------------------------------ 公共接口
    def chat(self, messages: list[dict], *, temperature: float | None = None,
             max_tokens: int | None = None, timeout: float | None = None,
             usage_type: str = "chat") -> ChatResult:
        timeout = self.timeout if timeout is None else timeout
        max_tokens = self.max_tokens if max_tokens is None else max_tokens
        payload = {
            "model": self.model,
            "temperature": self.temperature if temperature is None else temperature,
            "messages": messages,
        }
        if max_tokens and max_tokens > 0:
            payload["max_tokens"] = int(max_tokens)

        start = self._clock()
        deadline = start + float(timeout)
        acc = {"spent": 0.0, "usage": None, "attempts": 0}
        while True:
            # 第一次给满 timeout；之后只给剩下的时间
            budget = float(timeout) if acc["attempts"] == 0 else deadline - self._clock()
            acc["attempts"] += 1
            began = self._clock()
            try:
                data = self._attempt(payload, budget, total=timeout)
                acc["spent"] += self._clock() - began
                acc["usage"] = _add_usage(acc["usage"], data.get("usage"))
                return self._finish(data, acc, usage_type)
            except LLMError as err:
                acc["spent"] += self._clock() - began
                acc["usage"] = _add_usage(acc["usage"], getattr(err, "usage", None))
                delay = self._backoff(acc["attempts"] - 1, err.retry_after)
                remaining = deadline - self._clock()
                can_retry = (self._retryable(err) and acc["attempts"] <= self.max_retries
                             and remaining - delay >= _MIN_ATTEMPT_SECONDS)
                if not can_retry:
                    self._record(usage_type, acc, ok=False, error=err.detail or err.message,
                                 status_code=err.status_code)
                    log.warning("模型调用失败 provider=%s model=%s type=%s err=%s status=%s attempts=%d",
                                self.name, self.model, usage_type, type(err).__name__,
                                err.status_code, acc["attempts"],
                                extra=self._log_extra(usage_type, acc, status=err.status_code,
                                                      error_type=type(err).__name__))
                    raise
                log.warning("模型调用重试 %d/%d provider=%s err=%s status=%s，%.1f 秒后再试",
                            acc["attempts"], self.max_retries, self.name, type(err).__name__,
                            err.status_code, delay,
                            extra=self._log_extra(usage_type, acc, status=err.status_code,
                                                  error_type=type(err).__name__))
                self._sleep(delay)

    # ------------------------------------------------------------ 内部
    def _retryable(self, err: LLMError) -> bool:
        if isinstance(err, LLMTimeout):
            return err.retryable and self.retry_timeouts
        if getattr(err, "server_side", False):  # 请求可能已被处理：默认不重发
            return self.retry_server_errors
        return err.retryable

    def _log_extra(self, usage_type: str, acc: dict, **fields) -> dict:
        """结构化日志字段（见 app/logging_setup）。不含 key。"""
        return {"provider": self.name, "model": self.model, "usage_type": usage_type,
                "latency_ms": int(acc["spent"] * 1000), "attempts": acc["attempts"], **fields}

    def _backoff(self, attempt: int, hint: float | None) -> float:
        if hint is not None:
            return min(self.backoff_cap, hint)
        base = self.backoff_base * (2 ** attempt)
        return min(self.backoff_cap, base + random.uniform(0, self.backoff_base))

    def _attempt(self, payload: dict, budget: float, *, total: float) -> dict:
        """发一次请求，返回解析好的响应 JSON；失败抛对应 LLMError。"""
        if not self._api_key:
            raise LLMAuthError("模型密钥还没配置，请到设置里填写", detail="未配置 key")
        if not self.base_url:
            err = LLMUnavailable("模型接口地址还没配置，请到设置里填写", detail="未配置 base_url")
            err.retryable = False  # 配置问题，重试没用
            raise err
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        # 排队也算进总时限：等不到名额就按超时处理，不无限排
        queued = self._clock()
        slots = self.slots
        if not slots.acquire(timeout=max(0.0, budget)):
            err = LLMTimeout(f"模型排队超时：等了 {total} 秒还没轮到，稍后再试",
                             detail=f"排队超时 {total}s")
            err.retryable = False
            raise err
        # 异常在 except 外面再抛：原始异常不挂进 __context__，免得带出请求细节
        failure = None
        try:
            read = max(0.1, round(budget - (self._clock() - queued), 1))
            response = self.session.post(url, headers=headers, json=payload, timeout=(min(10, read), read))
        except requests.ConnectTimeout as e:  # 连不上（它同时也是 Timeout，先判）
            failure = LLMUnavailable(detail=redact(f"连接超时：{e}", [self._api_key]))
        except requests.Timeout:
            failure = LLMTimeout.after(total)
        except requests.RequestException as e:
            failure = LLMUnavailable(detail=redact(f"连接失败：{e}", [self._api_key]))
            # 建连就失败的可以重发；连上以后断开 / 读一半出错的，服务端可能已经在生成
            failure.server_side = not _never_sent(e)
        finally:
            slots.release()
        if failure is not None:
            raise failure

        status = response.status_code
        if status >= 400:
            body = redact((getattr(response, "text", "") or "")[:200], [self._api_key])
            if status == 429:
                raise LLMRateLimited(detail=body, status_code=status, retry_after=_retry_after(response))
            if status in (401, 403):
                raise LLMAuthError(_STATUS_MESSAGES[status], detail=body, status_code=status)
            message = f"模型服务出错（{status}），请稍后再试"
            if status >= 500 or status == 408:
                hint = _retry_after(response, header_only=True) if status == 503 else None
                err = LLMUnavailable(message, detail=body, status_code=status, retry_after=hint)
                # 503 + Retry-After = 服务端明说没处理、过会儿再来；其余可能已经处理过
                err.server_side = hint is None
                raise err
            raise LLMError(message, detail=body, status_code=status)

        try:
            data = response.json()
            if not isinstance(data, dict):
                raise TypeError("响应不是 JSON 对象")
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            failure = LLMBadResponse(detail=f"响应解析失败：{type(e).__name__} {e}"[:200], status_code=status)
        if failure is not None:
            raise failure
        data["_text"] = (text or "").strip() if isinstance(text, str) else ""
        data["_status"] = status
        if not data["_text"]:
            err = LLMBadResponse("模型返回了空内容", detail="空内容", status_code=status)
            err.usage = data.get("usage")  # 空内容也耗了 token，照记
            raise err
        return data

    def _finish(self, data: dict, acc: dict, usage_type: str) -> ChatResult:
        latency = self._record(usage_type, acc, ok=True, status_code=data["_status"])
        result_usage = Usage.from_openai(acc["usage"])
        log.info("模型调用完成 provider=%s model=%s type=%s %dms tokens=%s",
                 self.name, self.model, usage_type, latency, result_usage.total,
                 extra={**self._log_extra(usage_type, acc, status=data["_status"]),
                        "tokens": result_usage.total})
        return ChatResult(text=data["_text"], model=str(data.get("model") or self.model),
                          provider=self.name, usage=result_usage, latency_ms=latency)

    def _record(self, usage_type: str, acc: dict, *, ok: bool, error: str | None = None,
                status_code: int | None = None) -> int:
        latency = int(acc["spent"] * 1000)
        if self.recorder is not None:
            try:
                self.recorder.record(type=usage_type, model=self.model, ok=ok, latency_ms=latency,
                                     error=redact(error, [self._api_key]) if error else None,
                                     usage=acc["usage"], status_code=status_code, attempts=acc["attempts"])
            except Exception:  # 记账失败不能拖垮主流程
                log.exception("用量记录失败")
        return latency
