"""设置、用量、训练数据统计。"""
from __future__ import annotations
import logging
import re
from fastapi import HTTPException

from .. import settings_io, state
from ..config import settings
from ..publishers import PUBLISHERS
from ..schemas.settings import RewriteSettingsReq, SearchSettingsReq
from ..security import _mask_secret
from ..services.settings import _rewrite_settings_public, _search_settings_public
from ..schemas.settings import RewriteSettingsOut, SearchSettingsOut, SettingsStatusOut, TrainingStatsOut, UsageSummaryOut
from .base import ContractRouter

log = logging.getLogger("main")

router = ContractRouter(tags=["settings"])


# ----------------------------- 用量统计 -----------------------------
@router.get("/training/stats", response_model=TrainingStatsOut)
def training_stats():
    """训练数据攒了多少。数字全部来自真实的修订日志，没有估算。"""
    st = state.edit_log.stats()
    st["note"] = ("人工修订是训练模型唯一的对齐信号。老师模型的输出只能教模型模仿"
                  "那个模型的口味，教不了「什么算好」。")
    return st


@router.get("/usage/summary", response_model=UsageSummaryOut)
def usage_summary():
    return state.usage_store.summary()


# ----------------------------- 设置 / 状态 -----------------------------
@router.get("/settings/status", response_model=SettingsStatusOut)
def settings_status():
    """设置页数据：只暴露“是否配置 + 末 4 位脱敏”，绝不返回完整密钥。"""
    rewrite_configured = bool(settings.rewrite_api_key)
    pinecone_configured = bool(settings.pinecone_api_key)
    usage = state.usage_store.summary()
    return {
        "rewrite": {
            "configured": rewrite_configured,
            "enabled": settings.rewrite_enabled,
            "provider": settings.llm_provider,
            "model": settings.rewrite_model,
            "base_url": settings.rewrite_api_base_url,
            "api_key_masked": _mask_secret(settings.rewrite_api_key),
            "timeout_seconds": settings.rewrite_timeout_seconds,
            "temperature": settings.rewrite_temperature,
            "max_tokens": settings.rewrite_max_tokens,
        },
        "vector_backend": settings.vector_backend,
        "pinecone": {
            "configured": pinecone_configured,
            "host_configured": bool(settings.pinecone_index_host),
            "api_key_masked": _mask_secret(settings.pinecone_api_key),
        },
        "search": _search_settings_public(),
        "usage": {
            "total_calls": usage["total_calls"],
            "success": usage["success"],
            "failed": usage["failed"],
            "success_rate": usage["success_rate"],
            "avg_latency_ms": usage["avg_latency_ms"],
            "tokens": usage["tokens"],
            "last_call_at": usage["last_call_at"],
        },
        "sources": state.source_health.summary(settings.sources),
        "drafts": state.draft_store.stats(),
        # 只列真实存在的发布方式；官方接口的账号见 /publish/channels
        "publish_channels": [
            {"id": "local-export", "name": "本地导出 (CSV/JSON)",
             "name_en": "Local export (CSV/JSON)", "status": "available"},
            {"id": "platform-api", "name": "官方接口发布（" + str(len(PUBLISHERS)) + " 个平台）",
             "name_en": f"Official APIs ({len(PUBLISHERS)} platforms)", "status": "available"},
        ],
    }


@router.get("/settings/rewrite", response_model=RewriteSettingsOut)
def get_rewrite_settings():
    """读取当前重写配置（脱敏）。设置页表单据此回填。"""
    return _rewrite_settings_public()


@router.put("/settings/rewrite", response_model=RewriteSettingsOut)
def put_rewrite_settings(req: RewriteSettingsReq):
    """保存重写配置：写回 .env（原子写、保留其它密钥）并立即对运行时生效。

    校验在后端做，不只靠前端。api_key 为空表示保持旧值；返回仍然脱敏。
    """
    env_updates: dict[str, str] = {}   # 写入 .env 的键值
    live_updates: dict[str, object] = {}  # 应用到运行时 settings 的值

    if req.enabled is not None:
        live_updates["enabled"] = bool(req.enabled)
        env_updates["REWRITE_ENABLED"] = "true" if req.enabled else "false"

    if req.base_url is not None:
        base_url = req.base_url.strip().rstrip("/")
        if not re.match(r"^https?://", base_url, re.IGNORECASE):
            raise HTTPException(status_code=400, detail="Base URL 必须以 http:// 或 https:// 开头")
        live_updates["base_url"] = base_url
        env_updates["REWRITE_API_BASE_URL"] = base_url

    if req.model is not None:
        model = req.model.strip()
        if not model:
            raise HTTPException(status_code=400, detail="模型名称不能为空")
        live_updates["model"] = model
        env_updates["REWRITE_MODEL"] = model

    if req.temperature is not None:
        temp = float(req.temperature)
        if not (0.0 <= temp <= 2.0):
            raise HTTPException(status_code=400, detail="Temperature 需在 0–2 之间")
        live_updates["temperature"] = temp
        env_updates["REWRITE_TEMPERATURE"] = repr(temp)

    if req.timeout_seconds is not None:
        timeout = int(req.timeout_seconds)
        if not (1 <= timeout <= 1800):
            raise HTTPException(status_code=400, detail="超时秒数需在 1–1800 之间")
        live_updates["timeout_seconds"] = timeout
        env_updates["REWRITE_TIMEOUT_SECONDS"] = str(timeout)

    if req.max_tokens is not None:
        max_tokens = int(req.max_tokens)
        if not (0 <= max_tokens <= 200000):
            raise HTTPException(status_code=400, detail="Max tokens 需在 0–200000 之间（0 表示不限制）")
        live_updates["max_tokens"] = max_tokens
        env_updates["REWRITE_MAX_TOKENS"] = str(max_tokens)

    # api_key：仅当明确提供非空值才替换；空字符串/None 表示保持旧值。
    if req.api_key is not None:
        new_key = req.api_key.strip()
        if new_key:
            live_updates["api_key"] = new_key
            env_updates["REWRITE_API_KEY"] = new_key
            # 同时写下当前地址：key 和厂商绑在一起，重启后不会按默认厂商把 key 发去别家
            if "REWRITE_API_BASE_URL" not in env_updates and settings.rewrite_api_base_url:
                env_updates["REWRITE_API_BASE_URL"] = settings.rewrite_api_base_url

    if not env_updates:
        # 没有任何要改的字段，直接回当前脱敏视图（幂等）。
        return _rewrite_settings_public()

    with state._settings_lock:
        try:
            settings_io.update_env_file(settings.env_file, env_updates)
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"写入配置文件失败：{e}")
        # 文件落盘成功后再应用到运行时，保证两者一致。
        settings.apply_rewrite(live_updates)

    saved_keys = [k for k in env_updates.keys() if k != "REWRITE_API_KEY"]
    log.info("settings/rewrite 已更新: %s%s", ",".join(saved_keys) or "(none)",
             " +api_key" if "REWRITE_API_KEY" in env_updates else "")
    result = _rewrite_settings_public()
    result["saved"] = True
    result["api_key_changed"] = "REWRITE_API_KEY" in env_updates
    return result


@router.get("/settings/search", response_model=SearchSettingsOut)
def get_search_settings():
    """读取外部搜索配置（脱敏）。设置页表单据此回填。"""
    return _search_settings_public()


@router.put("/settings/search", response_model=SearchSettingsOut)
def put_search_settings(req: SearchSettingsReq):
    """保存外部搜索配置：原子写回 .env（保留其它密钥）并立即对运行时生效。

    provider 允许置空表示停用；key 为空字符串/None 表示保持旧值。返回仍然脱敏。
    """
    env_updates: dict[str, str] = {}
    live_updates: dict[str, object] = {}

    if req.provider is not None:
        provider = req.provider.strip().lower()
        if provider not in ("", "tavily", "brave"):
            raise HTTPException(status_code=400, detail="搜索服务只能选择 tavily 或 brave")
        live_updates["provider"] = provider
        env_updates["SEARCH_PROVIDER"] = provider

    if req.tavily_api_key is not None:
        key = req.tavily_api_key.strip()
        if key:
            live_updates["tavily_api_key"] = key
            env_updates["TAVILY_API_KEY"] = key

    if req.brave_api_key is not None:
        key = req.brave_api_key.strip()
        if key:
            live_updates["brave_api_key"] = key
            env_updates["BRAVE_SEARCH_API_KEY"] = key

    if not env_updates:
        return _search_settings_public()

    with state._settings_lock:
        try:
            settings_io.update_env_file(settings.env_file, env_updates)
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"写入配置文件失败：{e}")
        settings.apply_search(live_updates)

    saved_keys = [k for k in env_updates if k not in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY")]
    log.info("settings/search 已更新: %s%s%s", ",".join(saved_keys) or "(none)",
             " +tavily_key" if "TAVILY_API_KEY" in env_updates else "",
             " +brave_key" if "BRAVE_SEARCH_API_KEY" in env_updates else "")
    result = _search_settings_public()
    result["saved"] = True
    return result
