"""模型费用估算：用量记录里的 Token 数 × 单价。

默认单价是 DeepSeek `deepseek-flash` 的高峰价（美元 / 百万 Token），2026-11-13 从
https://api-docs.deepseek.com/quick_start/pricing 读的；当天 `deepseek-chat` 这个名字实际由 deepseek-flash 回答。
非高峰时段（UTC 01–04、06–10 以外）是半价，所以按高峰价算出来的是上限。
换模型或价格变了，改 .env 里的 MODEL_PRICE_* 就行。
"""
from __future__ import annotations

import os


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def prices() -> dict:
    return {
        "currency": os.getenv("MODEL_PRICE_CURRENCY", "USD"),
        "input_cache_miss_per_m": _f("MODEL_PRICE_INPUT_PER_M", 0.30),
        "input_cache_hit_per_m": _f("MODEL_PRICE_INPUT_CACHE_HIT_PER_M", 0.006),
        "output_per_m": _f("MODEL_PRICE_OUTPUT_PER_M", 1.20),
    }


def estimate(usage: dict | None) -> float:
    """一条用量的费用。没有缓存拆分时，输入全部按未命中价算（偏高，不偏低）。"""
    u = usage or {}
    p = prices()
    prompt = int(u.get("prompt_tokens") or 0)
    hit = int(u.get("prompt_cache_hit_tokens") or 0)
    miss = int(u.get("prompt_cache_miss_tokens") or 0) or max(prompt - hit, 0)
    out = int(u.get("completion_tokens") or 0)
    return (miss * p["input_cache_miss_per_m"] + hit * p["input_cache_hit_per_m"] + out * p["output_per_m"]) / 1_000_000
