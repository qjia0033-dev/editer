"""所有接口路由共用的 APIRouter。"""
from __future__ import annotations
from fastapi import APIRouter


class ContractRouter(APIRouter):
    """统一打开 response_model_exclude_unset：响应模型只做声明和校验，
    原接口没返回的键不会因为模型字段有默认值而被补成 null，响应体和拆分前逐键一致。"""

    def add_api_route(self, path, endpoint, **kwargs):
        kwargs["response_model_exclude_unset"] = True
        super().add_api_route(path, endpoint, **kwargs)
