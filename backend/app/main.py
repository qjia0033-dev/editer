"""FastAPI 入口：只负责组装——中间件、异常处理、挂路由、托管前端构建产物。

接口代码在 app/routers/，业务逻辑在 app/services/，请求 / 响应模型在 app/schemas/，
共享单例在 app/state.py。旧代码和测试习惯 `from app import main as M` 再读写
M.draft_store、M._call_rewrite_api 之类的名字，本模块末尾的兼容层会把这些读写
转到真正定义它们的模块上。
"""
from __future__ import annotations
import contextlib
import importlib
import logging
import os
import sys
import types
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings  # noqa: F401  先导入：它负责加载 .env，后面读 LOG_LEVEL 等环境变量才拿得到
from .logging_setup import setup_logging

setup_logging()  # 结构化 JSON 日志，级别看 LOG_LEVEL；要在创建各类存储（会打日志）之前

from . import handoff as handoff_mod  # noqa: E402  (兼容旧用法 M.handoff_mod)
from . import auth, errors, jobs, security, state, textutil  # noqa: E402  (导入 jobs 即注册后台任务)
from .api_errors import REQUEST_ID_HEADER, RequestContextMiddleware, install_exception_handlers  # noqa: E402
from .routers import (articles, drafts, external, handoff, matrix, publish, rewrite,  # noqa: E402
                      settings as settings_router, sources, style, system, texttools, workflow)
from .routers import auth as auth_router  # noqa: E402
from .routers import jobs as jobs_router  # noqa: E402
from .services.articles import _migrate_existing_rewrites  # noqa: E402

log = logging.getLogger("main")

ROUTERS = (system, articles, sources, style, drafts, rewrite, texttools, matrix,
           publish, handoff, jobs_router, settings_router, external, workflow, auth_router)


class _WebFiles(StaticFiles):
    """入口页不让浏览器缓存。

    前端每次构建都会换 assets 的文件名；旧的 index.html 被缓存住，就会一直
    指向旧版本界面，只能强刷。带 hash 的 assets 本身照常缓存。"""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.headers.get("content-type", "").startswith("text/html"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp


# 前后端分离：工作台前端在 ../frontend 单独构建（npm run build → frontend/dist）。
# 后端只在找到构建产物时顺带托管它，方便本机一个端口用；找不到就只提供接口。
WEB_DIR = os.getenv("WEB_DIR") or str(Path(__file__).resolve().parents[2] / "frontend" / "dist")


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI):
    # RETRIEVAL_MODE≠hash 或开了重排时，后台先加载模型、建索引；第一个请求不用等（hash 模式什么都不做）
    from .retrieval.engine import warm_in_background
    warm_in_background([getattr(state.store, "retrieval", None), getattr(state.style_store, "retrieval", None)])
    # 编辑部数据库：建表、按需建第一个管理员、把上次没跑完的流程标成「被打断」（检查点还在，可以重试）
    from .agents import runs as workflow_runs
    auth.bootstrap_admin()
    interrupted = workflow_runs.recover_on_startup()
    if interrupted:
        log.info("marked %d workflow runs as interrupted", interrupted)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="RSS Curator", version="0.1", lifespan=_lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["null", "http://127.0.0.1:8000"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["content-type", "x-request-id", "authorization"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    install_exception_handlers(app)  # ServiceError / LLMError / PublishError / 校验错误 → 统一错误体
    # 登录和角色权限（AUTH_MODE=on 时生效）+ 审计日志；放在局域网限制里面
    app.middleware("http")(auth.auth_guard)
    # 局域网访问限制：本机和 TRUSTED_CLIENTS 什么都能调，其他来源只能打开 /m/{token}
    app.middleware("http")(security._lan_guard)
    # 请求 ID 中间件最后加 = 最外层：局域网拦截的 403、未知异常的 500 也带 X-Request-ID
    app.add_middleware(RequestContextMiddleware)
    for module in ROUTERS:
        app.include_router(module.router)
    # 静态托管挂在 "/"，必须在所有 include_router 之后，否则会盖住接口
    if os.path.isdir(WEB_DIR):
        app.mount("/", _WebFiles(directory=WEB_DIR, html=True), name="web")
    return app


_migrate_existing_rewrites()  # 旧版存在文章里的重写结果迁成草稿；只在启动时跑一次
app = create_app()


# ----------------------------- 兼容层 -----------------------------
# 读：M.xxx 找不到时，按顺序去各模块找定义它的那个。
# 写：M.xxx = 新值 时，改到定义它的模块上（例如 M.draft_store → state.draft_store，
#     M._call_rewrite_api → services.llm_call），这样被测代码真的用上替换后的对象。

_COMPAT_MODULE_NAMES = (
    "state", "security", "errors", "textutil", "jobs",
    "services.llm_call", "services.articles", "services.ingest", "services.style",
    "services.rewrite_parse", "services.rewrite", "services.check", "services.quality",
    "services.humanize", "services.translate", "services.selfdetect", "services.matrix",
    "services.settings", "services.drafts",
    "schemas.articles", "schemas.sources", "schemas.external", "schemas.style", "schemas.drafts",
    "schemas.rewrite", "schemas.texttools", "schemas.matrix", "schemas.publish", "schemas.settings",
    "routers.system", "routers.articles", "routers.sources", "routers.style", "routers.drafts",
    "routers.rewrite", "routers.texttools", "routers.matrix", "routers.publish", "routers.handoff",
    "routers.jobs", "routers.settings", "routers.external",
)
_COMPAT_MODULES = tuple(importlib.import_module(f"{__package__}.{n}") for n in _COMPAT_MODULE_NAMES)


def _owner_of(name: str):
    """名字真正定义在哪个模块：函数 / 类看 __module__，其他值取最先出现的模块（state、security 排最前）。"""
    first = None
    for module in _COMPAT_MODULES:
        if name not in vars(module):
            continue
        value = vars(module)[name]
        if getattr(value, "__module__", None) == module.__name__ and isinstance(value, (type, types.FunctionType)):
            return module
        if first is None and not isinstance(value, (type, types.FunctionType, types.ModuleType)):
            first = module
    if first is not None:
        return first
    for module in _COMPAT_MODULES:
        if name in vars(module):
            return module
    return None


def __getattr__(name: str):
    module = _owner_of(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(module, name)


class _CompatModule(types.ModuleType):
    def __setattr__(self, name, value):
        if name not in self.__dict__:
            module = _owner_of(name)
            if module is not None:
                setattr(module, name, value)
                return
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _CompatModule
