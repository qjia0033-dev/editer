"""调用写作模型的唯一入口 + 模型 JSON 宽松解析。测试通过 main._call_rewrite_api 打桩到这里。"""
from __future__ import annotations
import json
import re

from .. import faults
from ..api_errors import ServiceError
from ..config import settings
from ..llm import LLMError, get_provider
from ..llm.errors import LLMTimeout


def _loads_model_json(raw: str):
    """把模型返回的内容解析成 JSON。

    模型经常把 JSON 包在 ```json 代码块里，或者在 JSON 前后加一句说明——
    提示词已经明令禁止，但没有哪个模型 100% 听话。与其让整条链路 502，
    不如在这里把外壳剥掉：先直接解析，失败再剥代码块，再失败就取最外层
    的 {...} 片段。三种都不行才算模型真的没给 JSON。
    """
    text = (raw or "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json|JSON)?\s*(.+?)```", text, re.S)
    if fenced:
        try:
            return json.loads(fenced.group(1).strip())
        except json.JSONDecodeError:
            text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start:start + (end - start + 1)])
    raise json.JSONDecodeError("no JSON object found in model output", text or "", 0)


def _call_rewrite_api(messages: list[dict], usage_type: str = "rewrite") -> str:
    """调用写作模型，返回文本。实际请求、重试、限流、用量记录都在 Provider 层（app/llm）。

    失败统一转成 ServiceError(友好中文, 502)，原始错误只进用量日志，绝不带密钥。
    usage_type 区分用量类型：rewrite / compose / self_detect / translate / polish / humanize / matrix。
    """
    # 故障注入（只在 WORKFLOW_FAULTS=on 且编辑部工作流登记过时生效，见 app/faults.py）
    if faults.take("llm_timeout"):
        err = LLMTimeout("模型超时（注入的故障，没有真的调用模型）")
        raise ServiceError(err.message, 502) from err
    if faults.take("bad_json"):
        return "好的，这是改写后的文章：（注入的故障：模型没有按要求返回 JSON）"
    try:
        result = get_provider().chat(
            messages,
            temperature=settings.rewrite_temperature,
            max_tokens=settings.rewrite_max_tokens,
            timeout=settings.rewrite_timeout_seconds,
            usage_type=usage_type,
        )
    except LLMError as e:
        raise ServiceError(e.message, 502) from e
    return result.text
