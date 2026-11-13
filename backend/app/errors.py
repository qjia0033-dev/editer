"""业务异常：模型输出校验失败等。ServiceError 定义在 api_errors，这里一并导出。"""
from __future__ import annotations

from .api_errors import ServiceError


class RewriteValidationError(Exception):
    """重写结果未通过本地校验。用于触发一次自动重试，而不是脆弱地后处理修补 JSON。"""


__all__ = ["RewriteValidationError", "ServiceError"]
