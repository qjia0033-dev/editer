"""结构化日志 + 请求 ID。

- 每行一条 JSON，打到 stdout：ts / level / request_id / logger / msg，再加 extra 里的字段
  （route、status、latency_ms、provider、model、usage_type 等）。级别看 LOG_LEVEL。
- request_id 放在 contextvar 里：HTTP 中间件按请求设置，后台任务沿用创建它的请求的 ID。
  LogRecord 工厂把它挂到每条日志上，所以 caplog / 任何 handler 都能拿到。
- 输出前统一脱敏：sk-… / Bearer … / key=… 这类形态，以及环境变量里的密钥原文。
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
import time
import uuid

from .llm.errors import redact as _redact_known

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
# 编辑部工作流的运行 id：工作流线程里设上，模型用量和日志都能按运行归账
run_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("run_id", default=None)

# 进来的 X-Request-ID 只收这种形态，免得日志被注入换行或超长串
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{7,127}$")

# key=value / "token": "xxx" 形态：保留字段名，值打码
_SECRET_KV = re.compile(
    r"(?i)([\"']?\b(?:[\w\-]*(?:api[_\-]?key|apikey|app[_\-]?key|secret|token|password|passwd|signature|"
    r"access[_\-]?key|private[_\-]?key)|key|authorization)\b[\"']?\s*[:=]\s*[\"']?)"
    r"(?!••••)([^\s\"'&,;}]{4,})")
_SECRET_ENV_HINTS = ("KEY", "SECRET", "TOKEN", "PASSWORD", "PASSWD")

# LogRecord 自带的属性，不当成 extra 输出
_STD_ATTRS = (set(vars(logging.LogRecord("", 0, "", 0, "", (), None)))
              | {"message", "asctime", "request_id", "color_message"})  # color_message：uvicorn 带色版重复


def new_request_id() -> str:
    return uuid.uuid4().hex


def valid_request_id(value) -> bool:
    return isinstance(value, str) and bool(_REQUEST_ID_RE.match(value))


def current_request_id() -> str | None:
    return request_id_var.get()


def _env_secrets() -> list[str]:
    """环境变量里看起来是密钥的值（每次现取：设置页改了 key 也能跟上）。"""
    out = []
    for name, value in os.environ.items():
        if value and len(value) >= 8 and any(h in name.upper() for h in _SECRET_ENV_HINTS):
            out.append(value)
    return out


def redact(text) -> str:
    """日志脱敏：已知密钥原文 + 常见密钥形态 + key=value 里的值。"""
    out = _redact_known(text, _env_secrets())
    return _SECRET_KV.sub(lambda m: m.group(1) + "••••", out)


def _redact_value(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _redact_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(v) for v in value]
    return redact(str(value))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z"
        entry = {
            "ts": ts,
            "level": record.levelname,
            "request_id": getattr(record, "request_id", None),
            "logger": record.name,
            "msg": redact(record.getMessage()),
        }
        for key, value in vars(record).items():
            if key not in _STD_ATTRS and not key.startswith("_") and key not in entry:
                entry[key] = _redact_value(value)
        if "run_id" not in entry and run_id_var.get():
            entry["run_id"] = run_id_var.get()  # 工作流线程里的日志自动带上运行 id
        if record.exc_info:
            entry["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False, default=str)


_installed = False


def _install_record_factory() -> None:
    """让每条 LogRecord 都带上当前 request_id（后台线程里是任务创建时的 ID）。"""
    global _installed
    if _installed:
        return
    base_factory = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        record = base_factory(*args, **kwargs)
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return record

    logging.setLogRecordFactory(factory)
    _installed = True


def setup_logging(level: str | None = None) -> None:
    """根 logger 换成 stdout JSON 行。可重复调用（uvicorn --reload 会重复导入）。"""
    _install_record_factory()
    level_name = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_newsroom_json", False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler._newsroom_json = True
    root.addHandler(handler)
    root.setLevel(getattr(logging, level_name, logging.INFO))
    # uvicorn 自己的 handler 去掉、交给根 logger 统一出 JSON；访问日志由中间件记，关掉自带的
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    # 这两个在 DEBUG/INFO 会打出完整 URL（可能带 token 查询参数），只留警告
    for name in ("urllib3", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True
