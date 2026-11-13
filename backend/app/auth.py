"""登录、角色权限、审计日志。

AUTH_MODE=off（默认）：本机单人使用，不用登录，所有请求都当成本机管理员 local；局域网限制照旧（security.py）。
AUTH_MODE=on（Docker Compose 部署时打开）：除健康检查、登录接口、前端静态文件和「发到手机」页以外，
  每个接口都要带 `Authorization: Bearer <token>`；token 由 POST /auth/login 换取，默认 12 小时过期。

角色（高的包含低的）：
  editor    编辑：采集、选文、改写、开始流程、重复确认
  reviewer  审稿人：再加上审核通过 / 退回、发布、导出
  admin     管理员：再加上改设置、配发布账号、管账号、看审计日志

密码用 scrypt 加盐哈希；token 库里只存 SHA-256。审计日志记谁、什么角色、做了什么（方法 + 路径）、结果码、
请求 ID，不记请求体，所以不会把稿子正文或密钥写进审计表。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from . import db as dbmod
from .api_errors import error_response
from .logging_setup import current_request_id

log = logging.getLogger("auth")

ROLES = ("editor", "reviewer", "admin")
_RANK = {r: i for i, r in enumerate(ROLES)}

# 不用登录就能访问的接口
PUBLIC = {("GET", "/health"), ("POST", "/auth/login"), ("GET", "/auth/status")}
_HANDOFF = re.compile(r"^/m/[^/]+$")

# (方法, 路径正则, 需要的角色)。没列到的接口：登录了就行（editor）。按顺序取第一个匹配的。
RULES: tuple[tuple[str, re.Pattern, str], ...] = tuple((m, re.compile(p), r) for m, p, r in (
    ("*", r"^/auth/users", "admin"),
    ("GET", r"^/audit", "admin"),
    ("PUT", r"^/settings", "admin"),
    ("POST", r"^/settings", "admin"),
    ("*", r"^/publish/channels", "admin"),
    ("POST", r"^/drafts/[^/]+/(approve|reject|publish)$", "reviewer"),
    ("POST", r"^/publish($|/)", "reviewer"),
    # 流程里的审核拍板在路由里按 decision 判断（approve / reject 要 reviewer）
))


@dataclass(frozen=True)
class User:
    username: str
    role: str


LOCAL_USER = User("local", "admin")


def enabled() -> bool:
    return os.getenv("AUTH_MODE", "off").strip().lower() in ("on", "1", "true", "yes")


def session_hours() -> float:
    try:
        return max(0.1, float(os.getenv("AUTH_SESSION_HOURS", "12")))
    except ValueError:
        return 12.0


# ------------------------------------------------------------------ 密码
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode(), **_SCRYPT)


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), dklen=32,
                             n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ 账号
def create_user(username: str, password: str, role: str) -> dict:
    username = (username or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{2,40}", username):
        raise ValueError("用户名只能用 2–40 个字母、数字、点、横线、下划线")
    if role not in ROLES:
        raise ValueError(f"角色只能是：{' / '.join(ROLES)}")
    if len(password or "") < 10:
        raise ValueError("密码至少 10 位")
    db = dbmod.get_db()
    if db.query_one("SELECT username FROM users WHERE username = ?", (username,)):
        raise ValueError("用户名已存在")
    db.execute("INSERT INTO users (username, password_hash, role, disabled, created_at) VALUES (?, ?, ?, 0, ?)",
               (username, hash_password(password), role, dbmod.now_iso()))
    return {"username": username, "role": role, "disabled": False}


def list_users() -> list[dict]:
    rows = dbmod.get_db().query("SELECT username, role, disabled, created_at FROM users ORDER BY username")
    return [{**r, "disabled": bool(r["disabled"])} for r in rows]


def set_disabled(username: str, disabled: bool) -> dict:
    db = dbmod.get_db()
    if not db.execute("UPDATE users SET disabled = ? WHERE username = ?", (1 if disabled else 0, username)):
        raise KeyError(username)
    if disabled:
        db.execute("DELETE FROM sessions WHERE username = ?", (username,))
    return next(u for u in list_users() if u["username"] == username)


def bootstrap_admin() -> bool:
    """库里一个账号都没有时，用 AUTH_BOOTSTRAP_ADMIN / AUTH_BOOTSTRAP_PASSWORD 建第一个管理员。"""
    name = os.getenv("AUTH_BOOTSTRAP_ADMIN", "").strip()
    password = os.getenv("AUTH_BOOTSTRAP_PASSWORD", "")
    if not (name and password):
        return False
    db = dbmod.get_db()
    if db.query_one("SELECT username FROM users LIMIT 1"):
        return False
    create_user(name, password, "admin")
    log.info("bootstrap admin created", extra={"username": name})
    return True


# ------------------------------------------------------------------ 登录会话
def login(username: str, password: str) -> dict:
    db = dbmod.get_db()
    row = db.query_one("SELECT username, password_hash, role, disabled FROM users WHERE username = ?",
                       ((username or "").strip(),))
    # 用户不存在时也算一次哈希，避免靠响应时间猜用户名
    ok = verify_password(password or "", row["password_hash"] if row else hash_password("x" * 12))
    if not row or not ok or row["disabled"]:
        audit(User((username or "")[:40], ""), "login_failed", "/auth/login", 401)
        raise HTTPException(status_code=401, detail="用户名或密码不对")
    token = secrets.token_urlsafe(32)
    expires = time.time() + session_hours() * 3600
    db.execute("INSERT INTO sessions (token_hash, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
               (_token_hash(token), row["username"], dbmod.now_iso(), expires))
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
    user = User(row["username"], row["role"])
    audit(user, "login", "/auth/login", 200)
    return {"token": token, "username": user.username, "role": user.role,
            "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires))}


def logout(token: str) -> None:
    dbmod.get_db().execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def user_for_token(token: str) -> User | None:
    if not token:
        return None
    row = dbmod.get_db().query_one(
        "SELECT s.username, s.expires_at, u.role, u.disabled FROM sessions s JOIN users u ON u.username = s.username "
        "WHERE s.token_hash = ?", (_token_hash(token),))
    if not row or row["disabled"] or float(row["expires_at"]) < time.time():
        return None
    return User(row["username"], row["role"])


def _bearer(request: Request) -> str:
    value = request.headers.get("authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else ""


# ------------------------------------------------------------------ 权限
def has_role(user: User, role: str) -> bool:
    return _RANK.get(user.role, -1) >= _RANK[role]


def require_role(user: User, role: str) -> None:
    if not has_role(user, role):
        raise HTTPException(status_code=403, detail=f"这个操作要「{role}」角色，你现在是「{user.role}」")


def required_role(method: str, path: str) -> str:
    for m, pattern, role in RULES:
        if (m == "*" or m == method) and pattern.search(path):
            return role
    return "editor"


def current_user(request: Request) -> User:
    return getattr(request.state, "user", None) or LOCAL_USER


def _is_api(request: Request) -> bool:
    """这个地址是不是一个接口（不是前端静态文件）。"""
    scope = {"type": "http", "path": request.url.path, "method": request.method}
    for route in request.app.routes:
        if isinstance(route, APIRoute):
            match, _ = route.matches(scope)
            if match.name != "NONE":
                return True
    return False


# ------------------------------------------------------------------ 审计
def audit(user: User, action: str, target: str, status_code: int, detail: dict | None = None) -> None:
    try:
        dbmod.get_db().execute(
            "INSERT INTO audit_log (at, actor, role, action, target, status_code, request_id, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (dbmod.now_iso(), user.username, user.role, action, target[:300], int(status_code),
             current_request_id() or "", dbmod.dumps(detail)))
    except Exception as e:  # noqa: BLE001 — 审计写失败只记日志，不挡业务
        log.warning("audit write failed: %s", type(e).__name__)


def list_audit(limit: int = 200) -> list[dict]:
    rows = dbmod.get_db().query(
        "SELECT id, at, actor, role, action, target, status_code, request_id FROM audit_log ORDER BY id DESC LIMIT ?",
        (max(1, min(int(limit), 1000)),))
    return rows


# ------------------------------------------------------------------ 中间件
async def auth_guard(request: Request, call_next):
    method, path = request.method, request.url.path
    if not enabled():
        request.state.user = LOCAL_USER
        response = await call_next(request)
        if method not in ("GET", "HEAD", "OPTIONS") and _is_api(request):
            audit(LOCAL_USER, method, path, response.status_code)
        return response
    if method == "OPTIONS" or (method, path) in PUBLIC or _HANDOFF.match(path) or not _is_api(request):
        return await call_next(request)
    user = user_for_token(_bearer(request))
    if user is None:
        return error_response(401, "请先登录", "auth_required")
    need = required_role(method, path)
    if not has_role(user, need):
        audit(user, method, path, 403)
        return error_response(403, f"这个操作要「{need}」角色，你现在是「{user.role}」", "forbidden")
    request.state.user = user
    response = await call_next(request)
    if method not in ("GET", "HEAD"):
        audit(user, method, path, response.status_code)
    return response
