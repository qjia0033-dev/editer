"""真实模型冒烟测试：默认跳过。

    RUN_LIVE=1 DEEPSEEK_API_KEY=... .venv/bin/python -m pytest -m live -q

key 只从环境变量读（没设就读 backend/.env 里的值），绝不打印、不落盘。
换模型同样只靠环境变量：LLM_PROVIDER / REWRITE_API_BASE_URL / REWRITE_MODEL。
"""
import os

import pytest
from _isolation import STASHED_MODEL_ENV
from dotenv import dotenv_values

from app.config import Settings
from app.llm import build_provider

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pytestmark = pytest.mark.live

_KEYS = ("LLM_PROVIDER", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "MOONSHOT_API_KEY", "MOONSHOT_MODEL",
         "REWRITE_API_BASE_URL", "REWRITE_API_KEY", "REWRITE_MODEL")


@pytest.fixture
def live_settings(monkeypatch):
    # 测试进程不加载 .env（conftest 把 ENV_FILE 指到了临时文件），这里只补模型相关的几项
    # 模型 key 被 _isolation 从环境里收走了，在这里显式取回：命令行传的优先，其次 backend/.env
    local = dotenv_values(os.path.join(BACKEND, ".env"))
    for k in _KEYS:
        value = os.getenv(k) or STASHED_MODEL_ENV.get(k) or local.get(k)
        if value:
            monkeypatch.setenv(k, value)
    cfg = Settings()
    if not cfg.rewrite_api_key:
        pytest.skip("没有模型 key：设 DEEPSEEK_API_KEY（或 REWRITE_API_KEY）")
    return cfg


def test_provider_round_trip(live_settings):
    provider = build_provider(live_settings)
    res = provider.chat([{"role": "user", "content": "只回复两个字：你好"}],
                        max_tokens=16, timeout=60, usage_type="live_test")
    assert res.text.strip()
    assert res.usage.total > 0
    assert res.model
