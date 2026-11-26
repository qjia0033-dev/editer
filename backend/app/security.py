"""局域网访问限制、本机 IP 探测、密钥脱敏。中间件函数在这里，由 main 挂到 app 上。"""
from __future__ import annotations
import ipaddress
import logging
import os
from fastapi import Request

from .api_errors import error_response
from .config import settings

log = logging.getLogger("main")


def _in_docker() -> bool:
    return os.path.exists("/.dockerenv")


_DOCKER_DEFAULT_NETS = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"


def _parse_nets(text: str):
    nets = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            log.warning("TRUSTED_CLIENTS 里有写不对的地址，已忽略：%s", part)
    return nets


_TRUST_ALL = settings.trusted_clients == "*"


_TRUSTED_NETS = [] if _TRUST_ALL else _parse_nets(
    settings.trusted_clients or (_DOCKER_DEFAULT_NETS if _in_docker() else ""))




# Starlette TestClient 固定用这个占位当客户端地址；uvicorn 只会给真实 IP
_TEST_CLIENT = "testclient"


def _trusted_client(host: str | None) -> bool:
    if _TRUST_ALL or host is None or host == _TEST_CLIENT:   # None：unix socket，只有本机能连
        return True
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    if ip.is_loopback or (mapped is not None and mapped.is_loopback):
        return True
    return any(ip in n for n in _TRUSTED_NETS)


async def _lan_guard(request: Request, call_next):
    if _trusted_client(request.client.host if request.client else None):
        return await call_next(request)
    return error_response(403, "此设备没有工作台访问权限", "forbidden")


def _mask_secret(value: str | None) -> str:
    """脱敏密钥：只暴露末 4 位，绝不返回完整 key 给前端/日志。"""
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 4:
        return "••••"
    return "••••" + value[-4:]
