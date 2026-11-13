"""响应模型的公共基类。

约定（接口契约不变是硬要求）：
- 字段名、嵌套结构都照搬原来手写 dict 的键，不改名、不改类型；
- 路由统一开 response_model_exclude_unset：原来没返回的键不会因为模型有默认值被补出来；
- Out：形状由本仓库代码在接口里写死，所有键都已声明，未声明的键会被过滤（tests/test_api_contract.py 有静态检查兜底）；
- OpenOut：形状由别的模块 / 外部平台决定（存储里的草稿、任务结果、发布平台回包等），
  只声明核心字段，其余键原样透传（extra="allow"）。每个用到它的地方都在类注释里写了原因。
"""
from __future__ import annotations
from typing import Any

from pydantic import BaseModel, ConfigDict

JSONDict = dict[str, Any]
Number = int | float  # 原样保留整数 / 小数，不让 pydantic 把 3 变成 3.0


class Out(BaseModel):
    """形状固定的响应。"""
    model_config = ConfigDict(protected_namespaces=())


class OpenOut(BaseModel):
    """形状开放的响应：声明的字段做文档和校验，没声明的键原样透传。"""
    model_config = ConfigDict(extra="allow", protected_namespaces=())
