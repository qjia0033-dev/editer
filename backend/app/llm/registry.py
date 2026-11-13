"""按当前配置拿 Provider。

配置来自 config.settings（.env / 环境变量 / 设置页运行时修改）。地址、key、模型
任一变化就重建 Provider；HTTP 连接池（Session）全局共用一个。
"""
from __future__ import annotations

import threading

import requests

from .openai_compat import OpenAICompatProvider

_lock = threading.Lock()
_session = None
_recorder = None
_cached: tuple | None = None  # (配置指纹, provider)


def configure(*, usage_recorder=None, session=None) -> None:
    """注入用量记录器 / HTTP Session（测试用它换成假 Session）。会清掉缓存的 Provider。"""
    global _recorder, _session, _cached
    with _lock:
        if usage_recorder is not None:
            _recorder = usage_recorder
        if session is not None:
            _session = session
        _cached = None


def build_provider(cfg, *, session=None, recorder=None) -> OpenAICompatProvider:
    """用一份 Settings 造 Provider。目前所有预设都是 OpenAI 兼容接口。"""
    return OpenAICompatProvider(
        name=cfg.llm_provider,
        base_url=cfg.rewrite_api_base_url,
        api_key=cfg.rewrite_api_key,
        model=cfg.rewrite_model,
        temperature=cfg.rewrite_temperature,
        max_tokens=cfg.rewrite_max_tokens,
        timeout=cfg.rewrite_timeout_seconds,
        session=session,
        recorder=recorder,
    )


def get_provider(cfg=None) -> OpenAICompatProvider:
    """业务代码唯一入口。cfg 不传就用全局 settings。"""
    global _session, _cached
    if cfg is None:
        from ..config import settings as cfg
    with _lock:
        if _session is None:
            _session = requests.Session()
        # key 只参与比较，不出现在任何输出里
        fingerprint = (cfg.llm_provider, cfg.rewrite_api_base_url, cfg.rewrite_api_key, cfg.rewrite_model,
                       cfg.rewrite_temperature, cfg.rewrite_max_tokens, cfg.rewrite_timeout_seconds,
                       id(_session), id(_recorder))
        if _cached is not None and _cached[0] == fingerprint:
            return _cached[1]
        provider = build_provider(cfg, session=_session, recorder=_recorder)
        _cached = (fingerprint, provider)
        return provider
