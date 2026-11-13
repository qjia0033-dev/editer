"""Provider 接口：业务代码只认 chat()，换模型厂商不动业务节点。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Usage:
    prompt: int = 0
    completion: int = 0
    total: int = 0

    @classmethod
    def from_openai(cls, usage) -> "Usage":
        if not isinstance(usage, dict):
            return cls()

        def num(key):
            value = usage.get(key)
            return int(value) if isinstance(value, (int, float)) else 0
        prompt, completion = num("prompt_tokens"), num("completion_tokens")
        return cls(prompt, completion, num("total_tokens") or prompt + completion)


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    provider: str
    usage: Usage = field(default_factory=Usage)
    latency_ms: int = 0


@runtime_checkable
class LLMProvider(Protocol):
    """模型 Provider。失败一律抛 LLMError 子类（见 errors.py）。

    temperature / max_tokens / timeout 传 None 表示用 Provider 默认值；
    max_tokens <= 0 视为不传（部分 Kimi 模型传了会返回空内容）。
    usage_type 只用于用量统计分类（rewrite / compose / matrix ...）。
    """

    name: str
    model: str

    def chat(self, messages: list[dict], *, temperature: float | None = None,
             max_tokens: int | None = None, timeout: float | None = None,
             usage_type: str = "chat") -> ChatResult:
        ...
