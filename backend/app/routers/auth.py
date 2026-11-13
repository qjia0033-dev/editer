"""登录、账号、审计日志接口。"""
from __future__ import annotations

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from .. import auth
from ..schemas.common import Out
from .base import ContractRouter

router = ContractRouter(tags=["auth"])


class LoginReq(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


class UserCreateReq(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(min_length=10, max_length=200)
    role: str


class UserUpdateReq(BaseModel):
    disabled: bool


class AuthStatusOut(Out):
    enabled: bool


class LoginOut(Out):
    token: str
    username: str
    role: str
    expires_at: str


class MeOut(Out):
    username: str
    role: str
    auth_enabled: bool


class OkOut(Out):
    ok: bool


class UserOut(Out):
    username: str
    role: str
    disabled: bool
    created_at: str | None = None


class UserListOut(Out):
    users: list[UserOut]


class AuditEntryOut(Out):
    id: int
    at: str
    actor: str
    role: str
    action: str
    target: str
    status_code: int
    request_id: str


class AuditListOut(Out):
    entries: list[AuditEntryOut]


@router.get("/auth/status", response_model=AuthStatusOut)
def auth_status():
    """前端启动时先问一句：要不要登录。"""
    return {"enabled": auth.enabled()}


@router.post("/auth/login", response_model=LoginOut)
def auth_login(req: LoginReq):
    if not auth.enabled():
        raise HTTPException(status_code=400, detail="没有打开登录（AUTH_MODE=off），不用登录")
    return auth.login(req.username, req.password)


@router.post("/auth/logout", response_model=OkOut)
def auth_logout(request: Request):
    token = request.headers.get("authorization", "")[7:].strip()
    if token:
        auth.logout(token)
    return {"ok": True}


@router.get("/auth/me", response_model=MeOut)
def auth_me(request: Request):
    user = auth.current_user(request)
    return {"username": user.username, "role": user.role, "auth_enabled": auth.enabled()}


@router.get("/auth/users", response_model=UserListOut)
def auth_list_users():
    return {"users": auth.list_users()}


@router.post("/auth/users", response_model=UserOut)
def auth_create_user(req: UserCreateReq):
    try:
        return auth.create_user(req.username, req.password, req.role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/auth/users/{username}", response_model=UserOut)
def auth_update_user(username: str, req: UserUpdateReq, request: Request):
    if username == auth.current_user(request).username and req.disabled:
        raise HTTPException(status_code=400, detail="不能停用自己")
    try:
        return auth.set_disabled(username, req.disabled)
    except KeyError:
        raise HTTPException(status_code=404, detail="账号不存在")


@router.get("/audit", response_model=AuditListOut)
def audit_list(limit: int = 200):
    return {"entries": auth.list_audit(limit)}
