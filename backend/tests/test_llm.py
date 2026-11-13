"""Provider 层单元测试（pytest）：全部打桩 HTTP Session，不联网、不读真实 key。

    cd backend && .venv/bin/python -m pytest tests/test_llm.py -q
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest
import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 落盘路径先指到临时目录再导入 app，绝不碰真实 data/
_TMP = tempfile.mkdtemp(prefix="llm-test-")
_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _name in ("LOCAL_STORE_PATH", "STYLE_STORE_PATH", "DRAFT_STORE_PATH", "JOB_STORE_PATH",
              "SOURCE_HEALTH_PATH", "USAGE_STORE_PATH", "PUBLISH_ACCOUNTS_PATH", "HANDOFF_PATH"):
    os.environ.setdefault(_name, os.path.join(_TMP, _name.lower() + ".json"))
os.environ.setdefault("EDIT_LOG_PATH", os.path.join(_TMP, "edit_log.jsonl"))
os.environ.setdefault("PUBLISH_LOG_PATH", os.path.join(_TMP, "publish_log.jsonl"))
os.environ.setdefault("ENV_FILE", os.path.join(_TMP, ".env"))
os.environ.setdefault("CONFIG_PATH", os.path.join(_BACKEND, "config", "clients.yaml"))

from app import config  # noqa: E402
from app.llm import (ChatResult, LLMAuthError, LLMBadResponse, LLMError, LLMProvider,  # noqa: E402
                     LLMRateLimited, LLMTimeout, LLMUnavailable, registry)
from app.llm.openai_compat import OpenAICompatProvider  # noqa: E402

FAKE_KEY = "sk-test-NOT-A-REAL-KEY-1234567890abcdef"
_LLM_ENV = ("LLM_PROVIDER", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "MOONSHOT_API_KEY", "MOONSHOT_MODEL",
            "REWRITE_API_BASE_URL", "REWRITE_API_KEY", "REWRITE_MODEL")


# ------------------------------------------------------------------ 打桩
class FakeResponse:
    def __init__(self, status=200, data=None, text=None, headers=None):
        self.status_code = status
        self._data = data
        self.text = text if text is not None else (json.dumps(data) if data is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._data is None:
            return json.loads(self.text)  # 不是 JSON 时抛 ValueError，跟 requests 一样
        return self._data


class FakeSession:
    """按顺序吐出预设响应；元素是异常就抛。记录每次请求。"""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class Recorder:
    def __init__(self):
        self.records = []

    def record(self, **kw):
        self.records.append(kw)


def ok(text="你好", usage=None, model="deepseek-chat"):
    return FakeResponse(200, {"model": model, "choices": [{"message": {"content": text}}],
                              "usage": usage or {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}})


def refused():
    """真实形态的「连不上」：建连就失败（requests 把 urllib3 的 NewConnectionError 包两层）。"""
    return requests.ConnectionError(MaxRetryError(None, "/v1/chat/completions",
                                                  NewConnectionError(None, "Connection refused")))


def make(session, **kw):
    sleeps = []
    params = dict(base_url="https://api.deepseek.com/v1", api_key=FAKE_KEY, model="deepseek-chat",
                  name="deepseek", session=session, recorder=Recorder(), sleep=sleeps.append,
                  max_retries=3, retry_timeouts=False, retry_server_errors=False)
    params.update(kw)
    provider = OpenAICompatProvider(**params)
    provider.sleeps = sleeps
    return provider


MSGS = [{"role": "user", "content": "hi"}]


# ------------------------------------------------------------------ Provider
def test_success_parses_text_usage_and_records():
    session = FakeSession(ok("  结果文本  "))
    p = make(session)
    assert isinstance(p, LLMProvider)
    r = p.chat(MSGS, temperature=0.5, max_tokens=0, timeout=30, usage_type="rewrite")
    assert isinstance(r, ChatResult)
    assert (r.text, r.model, r.provider) == ("结果文本", "deepseek-chat", "deepseek")
    assert (r.usage.prompt, r.usage.completion, r.usage.total) == (7, 3, 10)
    assert r.latency_ms >= 0
    call = session.calls[0]
    assert call["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert call["json"]["temperature"] == 0.5 and "max_tokens" not in call["json"]  # 0 = 不传
    assert call["timeout"] == (10, 30)
    rec = p.recorder.records
    assert len(rec) == 1 and rec[0]["ok"] and rec[0]["type"] == "rewrite" and rec[0]["usage"]["total_tokens"] == 10


def test_max_tokens_passed_when_positive():
    session = FakeSession(ok())
    make(session).chat(MSGS, max_tokens=256)
    assert session.calls[0]["json"]["max_tokens"] == 256


def test_timeout_raises_llm_timeout_without_retry():
    session = FakeSession(requests.ReadTimeout("read timed out"), ok())
    p = make(session)
    with pytest.raises(LLMTimeout) as ei:
        p.chat(MSGS, timeout=42)
    assert "42" in str(ei.value) and ei.value.retryable
    assert len(session.calls) == 1  # 默认读超时不重试
    assert p.recorder.records[-1]["ok"] is False


def test_timeout_retried_when_enabled():
    session = FakeSession(requests.ReadTimeout("slow"), ok("第二次"))
    p = make(session, retry_timeouts=True)
    assert p.chat(MSGS).text == "第二次" and len(p.sleeps) == 1


def test_connection_error_is_unavailable_and_retried():
    session = FakeSession(refused(), requests.ConnectTimeout("ct"), ok())
    p = make(session)
    assert p.chat(MSGS).text == "你好"
    assert len(session.calls) == 3 and len(p.sleeps) == 2
    # 退避：指数增长 + 抖动，不超上限
    assert 1 <= p.sleeps[0] <= 2 and 2 <= p.sleeps[1] <= 3


def test_429_retry_after_header_then_success():
    session = FakeSession(FakeResponse(429, text="rate limited", headers={"Retry-After": "3"}),
                          FakeResponse(429, text="Please retry after 5 seconds"),
                          ok("好了"))
    p = make(session)
    r = p.chat(MSGS, usage_type="matrix")
    assert r.text == "好了"
    assert p.sleeps == [3.0, 6.0]  # 头里给 3 秒；正文 after 5 seconds 多等 1 秒
    assert len(p.recorder.records) == 1 and p.recorder.records[0]["ok"]


def test_429_exhausted_raises_rate_limited():
    session = FakeSession(*[FakeResponse(429, text="busy") for _ in range(4)])
    p = make(session)
    with pytest.raises(LLMRateLimited) as ei:
        p.chat(MSGS)
    assert len(session.calls) == 4 and "正忙" in str(ei.value)
    assert p.recorder.records[-1]["status_code"] == 429


def test_retry_after_capped():
    session = FakeSession(FakeResponse(429, text="", headers={"Retry-After": "999"}), ok())
    p = make(session)
    p.chat(MSGS)
    assert p.sleeps == [30.0]


@pytest.mark.parametrize("item", [
    FakeResponse(500, text="internal"),
    FakeResponse(502, text="bad gateway"),
    FakeResponse(503, text="overloaded"),            # 没带 Retry-After
    FakeResponse(504, text="gateway timeout"),
    FakeResponse(408, text="request timeout"),
    requests.exceptions.ChunkedEncodingError("响应读到一半断了"),
    requests.ConnectionError("RemoteDisconnected('Remote end closed connection without response')"),
])
def test_maybe_processed_errors_sent_once(item):
    """请求可能已经到了服务端（已生成、已计费）：默认只发一次，不重发。"""
    session = FakeSession(item, ok(), ok(), ok())
    p = make(session)
    with pytest.raises(LLMUnavailable):
        p.chat(MSGS)
    assert len(session.calls) == 1 and p.sleeps == []
    assert p.recorder.records[-1]["attempts"] == 1


def test_server_errors_retried_only_when_opted_in():
    session = FakeSession(*[FakeResponse(500, text="internal") for _ in range(4)])
    p = make(session, retry_server_errors=True)
    with pytest.raises(LLMUnavailable) as ei:
        p.chat(MSGS)
    assert ei.value.status_code == 500 and len(session.calls) == 4


def test_503_with_retry_after_is_retried():
    session = FakeSession(FakeResponse(503, text="busy", headers={"Retry-After": "2"}), ok("好了"))
    p = make(session)
    assert p.chat(MSGS).text == "好了" and p.sleeps == [2.0] and len(session.calls) == 2


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class SlowSession(FakeSession):
    """每次请求「花掉」若干秒（推进假时钟）。"""

    def __init__(self, clock, cost, *responses):
        super().__init__(*responses)
        self.clock, self.cost = clock, cost

    def post(self, url, headers=None, json=None, timeout=None):
        self.clock.t += self.cost
        return super().post(url, headers=headers, json=json, timeout=timeout)


def test_total_time_budget_caps_retries():
    """一次 chat() 的总时限：重试只用剩下的时间，用完就停，不会 4 × 超时。"""
    clock = FakeClock()
    session = SlowSession(clock, 4.0, *[FakeResponse(429, text="busy", headers={"Retry-After": "1"})
                                        for _ in range(4)])
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        clock.t += seconds

    p = make(session, clock=clock, sleep=sleep)
    with pytest.raises(LLMRateLimited):
        p.chat(MSGS, timeout=12)
    # 4 秒 + 等 1 秒 + 4 秒 = 9 秒，还剩 3 秒够再试一次；第 3 次之后总时限用完，停
    assert clock.t - 1000.0 <= 12 + 4  # 最多超出最后一次请求本身
    assert len(session.calls) == 3
    reads = [c["timeout"][1] for c in session.calls]
    assert reads[0] == 12 and reads[1] < 12 and reads[2] < reads[1]  # 后面的尝试只拿剩余时间
    rec = p.recorder.records[-1]
    assert rec["attempts"] == 3 and rec["latency_ms"] == 12000  # 只算请求时间，不含退避


def test_queue_wait_counts_against_budget():
    """并发名额被占满时排队也有时限，不会无限等。"""
    slots = threading.BoundedSemaphore(1)
    slots.acquire()
    session = FakeSession(ok())
    p = make(session, slots=slots)
    started = time.monotonic()
    with pytest.raises(LLMTimeout) as ei:
        p.chat(MSGS, timeout=0.2)
    assert time.monotonic() - started < 2 and "排队" in str(ei.value)
    assert session.calls == []
    slots.release()


def test_usage_summed_across_attempts_and_latency_excludes_backoff():
    clock = FakeClock()
    session = SlowSession(clock, 2.0, FakeResponse(429, text="busy", headers={"Retry-After": "5"}),
                          ok(usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}))

    def sleep(seconds):
        clock.t += seconds

    p = make(session, clock=clock, sleep=sleep)
    r = p.chat(MSGS, timeout=60)
    rec = p.recorder.records[-1]
    assert rec["ok"] and rec["attempts"] == 2
    assert rec["latency_ms"] == 4000 and r.latency_ms == 4000  # 两次各 2 秒；退避的 5 秒不算
    assert rec["usage"]["total_tokens"] == 10


@pytest.mark.parametrize("status,phrase", [(401, "密钥无效"), (403, "没有权限")])
def test_auth_error_not_retried(status, phrase):
    session = FakeSession(FakeResponse(status, text=f'{{"error":"Incorrect API key provided: {FAKE_KEY}"}}'), ok())
    p = make(session)
    with pytest.raises(LLMAuthError) as ei:
        p.chat(MSGS)
    assert not ei.value.retryable and phrase in str(ei.value)
    assert len(session.calls) == 1 and p.sleeps == []
    assert FAKE_KEY not in (p.recorder.records[-1]["error"] or "")  # 上游回显的 key 被打码


def test_other_4xx_is_plain_llm_error_not_retried():
    session = FakeSession(FakeResponse(400, text="bad model"), ok())
    p = make(session)
    with pytest.raises(LLMError) as ei:
        p.chat(MSGS)
    assert "400" in str(ei.value) and not ei.value.retryable and len(session.calls) == 1


@pytest.mark.parametrize("resp", [
    FakeResponse(200, text="<html>gateway</html>"),               # 不是 JSON
    FakeResponse(200, {"id": "x"}),                                # 缺 choices
    FakeResponse(200, {"choices": []}),                            # choices 为空
    FakeResponse(200, text="[1, 2]"),                              # 不是对象
])
def test_malformed_response_is_bad_response(resp):
    p = make(FakeSession(resp, ok()))
    with pytest.raises(LLMBadResponse):
        p.chat(MSGS)
    assert p.sleeps == []


def test_empty_content_is_bad_response_and_usage_kept():
    p = make(FakeSession(ok("   ")))
    with pytest.raises(LLMBadResponse) as ei:
        p.chat(MSGS)
    assert "空内容" in str(ei.value)
    assert p.recorder.records[-1]["usage"]["total_tokens"] == 10


def test_missing_key_fails_fast_without_request():
    session = FakeSession(ok())
    with pytest.raises(LLMAuthError):
        make(session, api_key="").chat(MSGS)
    assert session.calls == []


def test_key_never_in_exception_or_logs(caplog):
    caplog.set_level(logging.DEBUG)
    leaky = FakeResponse(401, text=f"invalid key {FAKE_KEY} / Bearer {FAKE_KEY}")
    errors = [
        requests.ConnectionError(f"failed with Authorization: Bearer {FAKE_KEY}"),
        leaky,
    ]
    for item in errors:
        p = make(FakeSession(item, item, item, item), max_retries=1)
        with pytest.raises(LLMError) as ei:
            p.chat(MSGS)
        err = ei.value
        texts = [str(err), repr(err), err.detail or "", repr(p)]
        texts += [str(r.get("error")) for r in p.recorder.records]
        cause = err.__cause__ or err.__context__
        if cause is not None:
            texts.append(str(cause))
        assert all(FAKE_KEY not in t for t in texts), texts
    assert FAKE_KEY not in caplog.text
    assert "模型调用" in caplog.text  # 确实有日志，不是靠不打日志过关


# ------------------------------------------------------------------ 配置 / 注册表
@pytest.fixture
def clean_env(monkeypatch):
    for name in _LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_default_provider_is_deepseek(clean_env):
    clean_env.setenv("DEEPSEEK_API_KEY", FAKE_KEY)
    s = config.Settings()
    assert s.llm_provider == "deepseek"
    assert s.rewrite_api_base_url == "https://api.deepseek.com/v1" and s.rewrite_model == "deepseek-chat"
    assert s.rewrite_api_key == FAKE_KEY


def test_legacy_rewrite_key_without_base_stays_moonshot(clean_env):
    """老 .env 只有 REWRITE_API_KEY（老版本默认地址是 Moonshot）：不能改发给 DeepSeek。"""
    clean_env.setenv("REWRITE_API_KEY", "sk-legacy-kimi-xxxxxxxx")
    s = config.Settings()
    assert s.llm_provider == "moonshot" and s.rewrite_api_base_url == "https://api.moonshot.cn/v1"
    assert s.rewrite_api_key == "sk-legacy-kimi-xxxxxxxx"
    # 明确选了厂商或填了地址，就按新规则走
    clean_env.setenv("LLM_PROVIDER", "deepseek")
    assert config.Settings().rewrite_api_base_url == "https://api.deepseek.com/v1"


def test_legacy_moonshot_only_env_keeps_moonshot(clean_env):
    clean_env.setenv("MOONSHOT_API_KEY", FAKE_KEY)
    s = config.Settings()
    assert s.llm_provider == "moonshot" and s.rewrite_api_base_url == "https://api.moonshot.cn/v1"
    assert s.rewrite_model == "moonshot-v1-8k" and s.rewrite_api_key == FAKE_KEY


def test_base_url_picks_matching_key(clean_env):
    # 地址指向 Moonshot 时不能把 DeepSeek 的 key 发过去
    clean_env.setenv("DEEPSEEK_API_KEY", "sk-deepseek-xxxxxxxx")
    clean_env.setenv("MOONSHOT_API_KEY", "sk-moonshot-xxxxxxxx")
    clean_env.setenv("REWRITE_API_BASE_URL", "https://api.moonshot.cn/v1")
    s = config.Settings()
    assert s.llm_provider == "moonshot" and s.rewrite_api_key == "sk-moonshot-xxxxxxxx"


def test_openai_compat_custom_base(clean_env):
    clean_env.setenv("LLM_PROVIDER", "openai_compat")
    clean_env.setenv("REWRITE_API_BASE_URL", "https://openrouter.ai/api/v1/")
    clean_env.setenv("REWRITE_API_KEY", FAKE_KEY)
    clean_env.setenv("REWRITE_MODEL", "some/model")
    s = config.Settings()
    assert s.llm_provider == "openai_compat" and s.rewrite_api_base_url == "https://openrouter.ai/api/v1"
    p = registry.build_provider(s, session=FakeSession())
    assert (p.base_url, p.model, p.name) == ("https://openrouter.ai/api/v1", "some/model", "openai_compat")


def test_registry_rebuilds_when_settings_change(clean_env):
    clean_env.setenv("DEEPSEEK_API_KEY", FAKE_KEY)
    s = config.Settings()
    registry.configure(session=FakeSession())
    a = registry.get_provider(s)
    assert registry.get_provider(s) is a  # 配置没变就复用
    s.apply_rewrite({"base_url": "https://api.moonshot.cn/v1", "model": "kimi-k2"})  # 设置页改了
    b = registry.get_provider(s)
    assert b is not a and (b.name, b.base_url, b.model) == ("moonshot", "https://api.moonshot.cn/v1", "kimi-k2")


# ------------------------------------------------------------------ 业务入口不动
@pytest.fixture
def main_mod():
    from app import main
    return main


def _swap_settings(monkeypatch, src):
    for attr in ("rewrite_api_base_url", "rewrite_api_key", "rewrite_model",
                 "rewrite_timeout_seconds", "rewrite_max_tokens"):
        monkeypatch.setattr(config.settings, attr, getattr(src, attr))


def test_provider_swap_via_env_without_touching_business_code(clean_env, main_mod):
    sessions = []
    for env in ({"LLM_PROVIDER": "deepseek", "DEEPSEEK_API_KEY": FAKE_KEY},
                {"LLM_PROVIDER": "moonshot", "MOONSHOT_API_KEY": FAKE_KEY}):
        for k, v in env.items():
            clean_env.setenv(k, v)
        _swap_settings(clean_env, config.Settings())
        session = FakeSession(ok("ok"))
        registry.configure(session=session)
        assert main_mod._call_rewrite_api(MSGS, usage_type="rewrite") == "ok"
        sessions.append(session.calls[0])
        for k in env:
            clean_env.delenv(k)
    assert sessions[0]["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert sessions[0]["json"]["model"] == "deepseek-chat"
    assert sessions[1]["url"] == "https://api.moonshot.cn/v1/chat/completions"
    assert sessions[1]["json"]["model"] == "moonshot-v1-8k"


def test_call_rewrite_api_maps_errors_to_service_error(clean_env, main_mod):
    clean_env.setenv("DEEPSEEK_API_KEY", FAKE_KEY)
    _swap_settings(clean_env, config.Settings())
    registry.configure(session=FakeSession(FakeResponse(401, text=f"bad {FAKE_KEY}")))
    with pytest.raises(main_mod.ServiceError) as ei:
        main_mod._call_rewrite_api(MSGS)
    assert ei.value.status_code == 502 and "密钥无效" in str(ei.value) and FAKE_KEY not in str(ei.value)
    rec = main_mod.usage_store.records[-1]
    assert rec["ok"] is False and rec["status_code"] == 401 and FAKE_KEY not in (rec["error"] or "")


def test_settings_views_keep_fields_and_add_provider(main_mod):
    view = main_mod._rewrite_settings_public()
    for field in ("enabled", "configured", "base_url", "api_key_masked", "model", "temperature",
                  "timeout_seconds", "max_tokens", "env_file"):
        assert field in view
    assert view["provider"] == config.provider_for_base_url(config.settings.rewrite_api_base_url)
    assert view["provider"] in ("deepseek", "moonshot")  # 不是兜底的 openai_compat


def test_env_file_concurrency_and_log_level_take_effect(tmp_path):
    """.env 里的 MODEL_CONCURRENCY / LOG_LEVEL 要生效：导入顺序不能让它们在 .env 加载前就被读走。"""
    env_file = tmp_path / ".env"
    env_file.write_text("MODEL_CONCURRENCY=4\nLOG_LEVEL=WARNING\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("MODEL_CONCURRENCY", "LOG_LEVEL")}
    env["ENV_FILE"] = str(env_file)
    code = ("import logging\n"
            "from app import main\n"
            "from app.llm import openai_compat\n"
            "s = openai_compat.model_slots()\n"
            "n = 0\n"
            "while s.acquire(blocking=False): n += 1\n"
            "print(n, logging.getLevelName(logging.getLogger().level))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=_BACKEND, env=env, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "4 WARNING"


def test_matrix_job_fails_when_every_platform_fails(clean_env, main_mod):
    """唯一的平台因 401 失败：任务要标成 failed 并给友好提示，不能报 succeeded。"""
    from fastapi.testclient import TestClient
    clean_env.setenv("DEEPSEEK_API_KEY", FAKE_KEY)
    _swap_settings(clean_env, config.Settings())
    registry.configure(session=FakeSession(*[FakeResponse(401, text="bad key") for _ in range(4)]))
    text = ("今年第三季度，公司在马来西亚新开了 12 家门店，营收同比增长 18%。"
            "管理层表示，明年会继续扩张，重点放在槟城和新山。")
    client = TestClient(main_mod.app)
    job = client.post("/jobs/matrix", json={"text": text, "platforms": ["xiaohongshu"]}).json()
    for _ in range(200):
        job = client.get(f"/jobs/{job['id']}").json()
        if job["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.02)
    assert job["status"] == "failed", job
    assert "密钥无效" in job["error"] and FAKE_KEY not in json.dumps(job)


@pytest.fixture(autouse=True)
def _reset_registry():
    yield
    registry._session = None
    registry._cached = None
