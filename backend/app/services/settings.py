"""设置页对外展示（脱敏）和搜索密钥解析。"""
from __future__ import annotations

from ..config import settings
from ..security import _mask_secret


def _rewrite_settings_public() -> dict:
    """重写设置的对外视图：永远脱敏，绝不返回完整 key。GET 和 PUT 共用。"""
    return {
        "enabled": settings.rewrite_enabled,
        "configured": bool(settings.rewrite_api_key),
        "provider": settings.llm_provider,
        "base_url": settings.rewrite_api_base_url,
        "api_key_masked": _mask_secret(settings.rewrite_api_key),
        "model": settings.rewrite_model,
        "temperature": settings.rewrite_temperature,
        "timeout_seconds": settings.rewrite_timeout_seconds,
        "max_tokens": settings.rewrite_max_tokens,
        "env_file": settings.env_file,
    }


# ----------------------------- 外部搜索 -----------------------------
def _active_search_configured() -> bool:
    """当前选中的 provider 是否已具备可用 key。"""
    if settings.search_provider == "tavily":
        return bool(settings.tavily_api_key)
    if settings.search_provider == "brave":
        return bool(settings.brave_search_api_key)
    return False


def _resolve_search_key(provider: str) -> str:
    if provider == "tavily":
        return settings.tavily_api_key
    if provider == "brave":
        return settings.brave_search_api_key
    return ""


def _search_settings_public() -> dict:
    """外部搜索配置对外视图：永远脱敏，绝不返回完整 key。GET/PUT 共用。"""
    return {
        "provider": settings.search_provider,
        "configured": _active_search_configured(),
        "tavily_configured": bool(settings.tavily_api_key),
        "brave_configured": bool(settings.brave_search_api_key),
        "tavily_api_key_masked": _mask_secret(settings.tavily_api_key),
        "brave_api_key_masked": _mask_secret(settings.brave_search_api_key),
        "topics": ["general", "news", "finance"],
        "time_ranges": ["day", "week", "month", "year"],
        "env_file": settings.env_file,
    }
