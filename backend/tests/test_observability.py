"""请求 ID、统一错误体、结构化日志、出站超时的测试（pytest）。不联网。

    cd backend && .venv/bin/python -m pytest tests/test_observability.py -q
"""
import json
import logging
import os
import sys
import tempfile
import time

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 落盘路径先指到临时目录再导入 app，绝不碰真实 data/
_TMP = tempfile.mkdtemp(prefix="obs-test-")
_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _name in ("LOCAL_STORE_PATH", "STYLE_STORE_PATH", "DRAFT_STORE_PATH", "JOB_STORE_PATH",
              "SOURCE_HEALTH_PATH", "USAGE_STORE_PATH", "PUBLISH_ACCOUNTS_PATH", "HANDOFF_PATH"):
    os.environ.setdefault(_name, os.path.join(_TMP, _name.lower() + ".json"))
os.environ.setdefault("EDIT_LOG_PATH", os.path.join(_TMP, "edit_log.jsonl"))
os.environ.setdefault("PUBLISH_LOG_PATH", os.path.join(_TMP, "publish_log.jsonl"))
os.environ.setdefault("ENV_FILE", os.path.join(_TMP, ".env"))
os.environ.setdefault("CONFIG_PATH", os.path.join(_BACKEND, "config", "clients.yaml"))

from app import api_errors  # noqa: E402
from app import download as download_mod  # noqa: E402
from app import fetch as fetch_mod  # noqa: E402
from app import ingest as ingest_mod  # noqa: E402
from app import main  # noqa: E402
from app.api_errors import ServiceError  # noqa: E402
from app.job_store import JobManager  # noqa: E402
from app.llm import (LLMAuthError, LLMBadResponse, LLMError, LLMRateLimited, LLMTimeout,  # noqa: E402
                     LLMUnavailable)
from app.logging_setup import JsonFormatter, redact, request_id_var  # noqa: E402
from app.publishers import PublishError  # noqa: E402

SECRET = "sk-obs-NOT-A-REAL-KEY-9876543210abcdef"


# ------------------------------------------------------------------ 测试用小应用
class Body(BaseModel):
    n: int


def _service_from_llm():
    try:
        raise LLMTimeout.after(5)
    except LLMError as e:
        raise ServiceError(e.message, 502) from e


def _http_from_service():
    # 业务里常见写法：接住 ServiceError 再抛 HTTPException
    try:
        raise ServiceError("这篇文章没有可重写的正文", 400)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


RAISERS = {
    "service": lambda: (_ for _ in ()).throw(ServiceError("重写 API 还没配置", 400)),
    "service_llm": _service_from_llm,
    "http_service": _http_from_service,
    "publish": lambda: (_ for _ in ()).throw(PublishError("Facebook 发帖失败（500）", 502)),
    "llm": lambda: (_ for _ in ()).throw(LLMError("模型服务出错（418），请稍后再试")),
    "llm_timeout": lambda: (_ for _ in ()).throw(LLMTimeout.after(30)),
    "llm_rate": lambda: (_ for _ in ()).throw(LLMRateLimited()),
    "llm_auth": lambda: (_ for _ in ()).throw(LLMAuthError()),
    "llm_bad": lambda: (_ for _ in ()).throw(LLMBadResponse()),
    "llm_down": lambda: (_ for _ in ()).throw(LLMUnavailable()),
    "pydantic": lambda: Body(n="不是数字"),
    "http404": lambda: (_ for _ in ()).throw(HTTPException(404, "草稿不存在")),
    "boom": lambda: (_ for _ in ()).throw(RuntimeError(f"内部细节 /etc/passwd key={SECRET}")),
}


def make_app() -> FastAPI:
    """用真实的 create_app()（同样的中间件顺序：请求 ID / 局域网拦截 / CORS），再挂几个测试路由。"""
    app = main.create_app()

    @app.get("/raise/{kind}")
    def raise_it(kind: str):
        RAISERS[kind]()
        return {"ok": True}

    @app.post("/body")
    def body(b: Body):
        return {"n": b.n}

    @app.get("/log")
    def log_it():
        logging.getLogger("demo").info("处理中 token=%s", SECRET, extra={"route": "/log", "usage_type": "demo"})
        return {"rid": request_id_var.get()}

    return app


@pytest.fixture(scope="module")
def client():
    return TestClient(make_app())


# ------------------------------------------------------------------ 请求 ID
def test_request_id_generated(client):
    r = client.get("/log")
    rid = r.headers.get("x-request-id")
    assert rid and len(rid) == 32 and all(c in "0123456789abcdef" for c in rid)
    assert r.json()["rid"] == rid  # 处理过程中 contextvar 就是这个 ID
    assert request_id_var.get() is None  # 请求结束后复位


def test_request_id_round_trip(client):
    r = client.get("/log", headers={"X-Request-ID": "trace-abc-12345678"})
    assert r.headers["x-request-id"] == "trace-abc-12345678"
    assert r.json()["rid"] == "trace-abc-12345678"


@pytest.mark.parametrize("bad", ["short", "has space 123456789", "x" * 200, "注入\n换行12345678"])
def test_invalid_request_id_replaced(client, bad):
    try:
        r = client.get("/log", headers={"X-Request-ID": bad})
    except Exception:  # 有的值 httpx 本身就不让发
        pytest.skip("header 无法发送")
    assert r.headers["x-request-id"] != bad
    assert len(r.headers["x-request-id"]) == 32


def test_request_id_on_errors(client):
    r = client.get("/raise/service", headers={"X-Request-ID": "err-req-00000001"})
    assert r.headers["x-request-id"] == "err-req-00000001"
    assert r.json()["error"]["request_id"] == "err-req-00000001"


# ------------------------------------------------------------------ 错误体
@pytest.mark.parametrize("kind,status,etype,detail", [
    ("service", 400, "service_error", "重写 API 还没配置"),
    ("service_llm", 502, "llm_timeout", "模型超时：等了 5 秒还没返回，稍后再试或在设置里换个快一点的模型"),
    ("http_service", 400, "service_error", "这篇文章没有可重写的正文"),
    ("publish", 502, "publish_error", "Facebook 发帖失败（500）"),
    ("llm", 502, "llm_error", "模型服务出错（418），请稍后再试"),
    ("llm_timeout", 502, "llm_timeout", "模型超时：等了 30 秒还没返回，稍后再试或在设置里换个快一点的模型"),
    ("llm_rate", 502, "llm_rate_limited", LLMRateLimited.default_message),
    ("llm_auth", 502, "llm_auth", LLMAuthError.default_message),
    ("llm_bad", 502, "llm_bad_response", LLMBadResponse.default_message),
    ("llm_down", 502, "llm_unavailable", LLMUnavailable.default_message),
    ("pydantic", 500, "internal_error", api_errors.INTERNAL_MESSAGE),
    ("http404", 404, "not_found", "草稿不存在"),
])
def test_error_body_shape(client, kind, status, etype, detail):
    r = client.get(f"/raise/{kind}")
    assert r.status_code == status, r.text
    body = r.json()
    assert body["detail"] == detail
    assert body["error"]["type"] == etype
    assert body["error"]["request_id"] == r.headers["x-request-id"]


def test_request_validation_keeps_fastapi_detail(client):
    r = client.post("/body", json={"n": "abc"})
    assert r.status_code == 422
    body = r.json()
    assert isinstance(body["detail"], list) and body["detail"][0]["loc"] == ["body", "n"]  # 和 FastAPI 原样一致
    assert body["error"]["type"] == "validation_error"
    assert body["error"]["message"] == api_errors.VALIDATION_MESSAGE


def test_unknown_exception_500_no_leak(client, caplog):
    caplog.set_level(logging.INFO)
    r = client.get("/raise/boom", headers={"X-Request-ID": "boom-req-0000001"})
    assert r.status_code == 500
    assert r.json() == {"detail": api_errors.INTERNAL_MESSAGE,
                        "error": {"type": "internal_error", "request_id": "boom-req-0000001"}}
    assert "RuntimeError" not in r.text and "passwd" not in r.text and SECRET not in r.text
    assert r.headers["x-request-id"] == "boom-req-0000001"
    # 堆栈进了日志，且带 request_id；JSON 行里密钥已打码
    crashes = [rec for rec in caplog.records if rec.exc_info and rec.name == "http"]
    assert crashes and crashes[0].request_id == "boom-req-0000001"
    line = JsonFormatter().format(crashes[0])
    entry = json.loads(line)
    assert entry["request_id"] == "boom-req-0000001"
    assert "RuntimeError" in entry["exc"] and SECRET not in line


def test_internal_pydantic_error_is_500_with_stack(client, caplog):
    """接口代码里自己建模型失败是服务端 bug：不能伪装成 422「参数不对」，要 500 并记堆栈。"""
    caplog.set_level(logging.INFO)
    r = client.get("/raise/pydantic", headers={"X-Request-ID": "pyd-req-0000001"})
    assert r.status_code == 500 and r.json()["error"]["type"] == "internal_error"
    crashes = [rec for rec in caplog.records if rec.exc_info and rec.name == "http"]
    assert crashes and crashes[-1].request_id == "pyd-req-0000001"
    assert "ValidationError" in JsonFormatter().format(crashes[-1])


def test_real_stack_lan_guard_and_cors(client):
    """真实中间件顺序下：局域网拦截的 403 也带请求 ID；CORS 暴露 X-Request-ID。"""
    r = client.get("/raise/http404", headers={"Origin": "http://127.0.0.1:8000"})
    assert r.headers.get("access-control-expose-headers", "").lower().find("x-request-id") >= 0
    real = main.create_app()

    async def from_lan(scope, receive, send):  # 模拟同一 Wi-Fi 下手机的请求
        if scope["type"] == "http":
            scope = {**scope, "client": ("192.168.1.50", 50000)}
        await real(scope, receive, send)

    lan = TestClient(from_lan)
    r = lan.get("/health", headers={"X-Request-ID": "lan-req-00000001"})
    assert r.status_code == 403 and r.headers["x-request-id"] == "lan-req-00000001"


# ------------------------------------------------------------------ 日志
def test_log_line_has_request_id_and_no_secret(client, caplog):
    caplog.set_level(logging.INFO)
    client.get("/log", headers={"X-Request-ID": "log-req-00000001"})
    demo = [rec for rec in caplog.records if rec.name == "demo"]
    assert demo and demo[0].request_id == "log-req-00000001"
    entry = json.loads(JsonFormatter().format(demo[0]))
    assert entry["request_id"] == "log-req-00000001"
    assert entry["logger"] == "demo" and entry["level"] == "INFO"
    assert entry["route"] == "/log" and entry["usage_type"] == "demo"
    assert SECRET not in json.dumps(entry) and "token=••••" in entry["msg"]
    assert set(entry) >= {"ts", "level", "request_id", "logger", "msg"}
    # 访问日志：方法、路径、状态、耗时
    access = [rec for rec in caplog.records if rec.name == "access" and rec.request_id == "log-req-00000001"]
    assert access and access[0].status == 200 and access[0].method == "GET"
    assert access[0].route == "/log" and isinstance(access[0].latency_ms, int)


def test_access_log_masks_query_and_handoff_path():
    assert api_errors.safe_path("/m/abcdef123") == "/m/••••"
    out = api_errors.safe_path("/publish/oauth", "code=XYZ123&shop=demo&access_token=tok")
    assert "XYZ123" not in out and "tok" not in out.split("access_token=")[1] and "shop=demo" in out


def test_redact_patterns(monkeypatch):
    monkeypatch.setenv("SOME_SERVICE_API_KEY", "plain-secret-value-42")
    text = redact(f"Authorization: Bearer abc.def.ghi key={SECRET} api_key: zzzz9999 use plain-secret-value-42")
    assert SECRET not in text and "abc.def.ghi" not in text and "zzzz9999" not in text
    assert "plain-secret-value-42" not in text


def test_main_app_wiring():
    """真实应用：响应带 X-Request-ID；ServiceError 转出来的 400 带统一错误体；参数校验 422 不变。"""
    c = TestClient(main.app)
    r = c.post("/jobs/matrix", json={"text": "太短了", "platforms": ["wechat"]},
               headers={"X-Request-ID": "main-req-0000001"})
    assert r.status_code == 400 and "太短" in r.json()["detail"]
    assert r.json()["error"] == {"type": "service_error", "request_id": "main-req-0000001"}
    assert r.headers["x-request-id"] == "main-req-0000001"
    r = c.post("/jobs/matrix", json={"platforms": "nope"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert r.json()["error"]["type"] == "validation_error"
    r = c.get("/no-such-path")
    assert r.status_code == 404 and r.json()["detail"] == "Not Found" and r.json()["error"]["type"] == "not_found"


# ------------------------------------------------------------------ 后台任务
def test_job_records_request_id(caplog):
    caplog.set_level(logging.INFO)
    jm = JobManager(os.path.join(_TMP, "jobs-obs.json"), max_workers=1)
    seen = {}

    def worker(payload, ctx):
        seen["rid"] = request_id_var.get()
        logging.getLogger("worker").info("任务里打日志")
        raise RuntimeError("故意失败")

    jm.register("demo", worker)
    token = request_id_var.set("job-req-00000001")
    try:
        job = jm.submit("demo", {"x": 1})
    finally:
        request_id_var.reset(token)
    assert job["request_id"] == "job-req-00000001"
    for _ in range(100):
        if jm.get(job["id"])["status"] == "failed":
            break
        time.sleep(0.02)
    assert jm.get(job["id"])["status"] == "failed"
    assert seen["rid"] == "job-req-00000001"
    rows = [rec for rec in caplog.records if rec.name in ("worker", "job_store")]
    assert rows and all(rec.request_id == "job-req-00000001" for rec in rows)


# ------------------------------------------------------------------ 模型日志字段
class _LLMResp:
    status_code = 200
    headers = {}
    text = ""

    def json(self):
        return {"model": "deepseek-chat", "choices": [{"message": {"content": "你好"}}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}


class _LLMSession:
    def post(self, url, headers=None, json=None, timeout=None):
        return _LLMResp()


def test_provider_log_extras(caplog):
    from app.llm.openai_compat import OpenAICompatProvider
    caplog.set_level(logging.INFO)
    provider = OpenAICompatProvider(base_url="https://api.deepseek.com/v1", api_key=SECRET, model="deepseek-chat",
                                    name="deepseek", session=_LLMSession(), max_retries=0)
    provider.chat([{"role": "user", "content": "hi"}], usage_type="rewrite")
    rec = [r for r in caplog.records if r.name == "llm" and "完成" in r.getMessage()][0]
    assert (rec.provider, rec.model, rec.usage_type, rec.status) == ("deepseek", "deepseek-chat", "rewrite", 200)
    assert isinstance(rec.latency_ms, int) and rec.tokens == 10
    assert SECRET not in JsonFormatter().format(rec)


# ------------------------------------------------------------------ 出站超时 / 大小上限
class _Resp:
    def __init__(self, status=200, content=b"", url="https://example.test/feed", chunks=None, headers=None):
        self.status_code = status
        self.url = url
        self.headers = {"Content-Type": "application/rss+xml", **(headers or {})}
        self._chunks = chunks if chunks is not None else [content]
        self.closed = False

    def iter_content(self, size):
        yield from self._chunks

    def close(self):
        self.closed = True


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Hello</title><link>/a/1</link><description>d</description></item></channel></rss>"""


def test_ingest_uses_timeout_and_resolves_links(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=None, stream=False):
        calls.append((timeout, stream))
        return _Resp(content=RSS)

    monkeypatch.setattr(download_mod.requests, "get", fake_get)
    arts, err = ingest_mod.fetch_source_detailed({"name": "demo", "url": "https://example.test/feed"})
    assert err is None and len(arts) == 1 and arts[0].url == "https://example.test/a/1"
    assert calls and calls[0][1] is True and all(t is not None for t in calls[0][0])


def test_ingest_http_error_reported(monkeypatch):
    monkeypatch.setattr(download_mod.requests, "get", lambda *a, **k: _Resp(status=404))
    arts, err = ingest_mod.fetch_source_detailed({"name": "demo", "url": "https://example.test/feed"})
    assert arts == [] and "404" in err


def test_fetch_full_text_uses_timeout(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=None, stream=False):
        calls.append(timeout)
        return _Resp(status=500)

    monkeypatch.setattr(download_mod.requests, "get", fake_get)
    assert fetch_mod.fetch_full_text("https://example.test/a", 7) is None
    assert calls == [(7, 7)]


def test_download_stops_at_size_cap(monkeypatch):
    """边下边数：超过上限立刻停，不会先把整个响应读进内存。"""
    pulled = []

    def chunks():
        for _ in range(100):
            pulled.append(1)
            yield b"x" * 1024

    resp = _Resp(chunks=chunks())
    monkeypatch.setattr(download_mod.requests, "get", lambda *a, **k: resp)
    with pytest.raises(download_mod.DownloadError):
        download_mod.bounded_get("https://example.test/big", headers={}, timeout=5, max_bytes=4 * 1024)
    assert len(pulled) == 5 and resp.closed


def test_download_rejects_declared_oversize(monkeypatch):
    resp = _Resp(chunks=[b"x"], headers={"Content-Length": str(50 * 1024 * 1024)})
    monkeypatch.setattr(download_mod.requests, "get", lambda *a, **k: resp)
    with pytest.raises(download_mod.DownloadError):
        download_mod.bounded_get("https://example.test/big", headers={}, timeout=5, max_bytes=1024)


def test_download_total_deadline(monkeypatch):
    """服务器慢慢滴数据：单次读不超时，但总时长到了就停。"""
    clock = {"t": 1000.0}

    def drip():
        for _ in range(100):
            clock["t"] += 1.0  # 每块间隔 1 秒
            yield b"x"

    monkeypatch.setattr(download_mod.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(download_mod.requests, "get", lambda *a, **k: _Resp(chunks=drip()))
    with pytest.raises(download_mod.DownloadError):
        download_mod.bounded_get("https://example.test/slow", headers={}, timeout=5, max_bytes=10 ** 6)
    assert clock["t"] <= 1000.0 + 7

    # 慢源在采集里只算这个源失败
    clock["t"] = 1000.0
    monkeypatch.setattr(download_mod.requests, "get", lambda *a, **k: _Resp(chunks=drip()))
    arts, err = ingest_mod.fetch_source_detailed({"name": "slow", "url": "https://example.test/slow"})
    assert arts == [] and err


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
