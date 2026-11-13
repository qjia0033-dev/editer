"""测试隔离：导入 app 之前把所有落盘路径指到临时目录，绝不碰真实 data/、.env、config/clients.yaml。

脚本式测试在文件开头调用 isolate()；pytest 由 conftest.py 在收集前调用一次。
已经设置过的环境变量不覆盖（setdefault），方便单个测试自己指定路径。
模型 key 一律从环境里拿掉（存进 STASHED_MODEL_ENV），离线测试不可能真的调到模型；
tests/test_live.py 需要时从这里取回。
"""
import os
import shutil
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_JSON_PATHS = ("LOCAL_STORE_PATH", "STYLE_STORE_PATH", "DRAFT_STORE_PATH", "JOB_STORE_PATH",
               "SOURCE_HEALTH_PATH", "USAGE_STORE_PATH", "PUBLISH_ACCOUNTS_PATH", "HANDOFF_PATH")
MODEL_KEY_ENV = ("DEEPSEEK_API_KEY", "MOONSHOT_API_KEY", "REWRITE_API_KEY")
STASHED_MODEL_ENV: dict[str, str] = {}


def isolate(prefix: str = "renhua-test-") -> str:
    tmp = tempfile.mkdtemp(prefix=prefix)
    for name in _JSON_PATHS:
        os.environ.setdefault(name, os.path.join(tmp, name.lower() + ".json"))
    os.environ.setdefault("EDIT_LOG_PATH", os.path.join(tmp, "edit_log.jsonl"))
    os.environ.setdefault("PUBLISH_LOG_PATH", os.path.join(tmp, "publish_log.jsonl"))
    # 检索层：日志、向量缓存、模型目录都进临时目录；测试里绝不下载模型，去重固定用哈希向量
    os.environ.setdefault("RETRIEVAL_LOG_PATH", os.path.join(tmp, "retrieval_log.jsonl"))
    os.environ.setdefault("EMBED_CACHE_PATH", os.path.join(tmp, "embed_cache.sqlite3"))
    os.environ.setdefault("EMBED_MODEL_DIR", os.path.join(tmp, "models"))
    os.environ.setdefault("EMBED_LOCAL_ONLY", "1")
    os.environ.setdefault("DEDUP_EMBED", "hash")
    os.environ.setdefault("RETRIEVAL_MODE", "hash")
    os.environ.setdefault("RERANK", "off")
    os.environ.setdefault("ENV_FILE", os.path.join(tmp, ".env"))
    os.environ.setdefault("EXPORT_DIR", os.path.join(tmp, "exports"))
    # 编辑部数据库（工作流、审计、账号）：临时 SQLite；测试里不连 PostgreSQL
    os.environ.setdefault("EDITORIAL_DB_PATH", os.path.join(tmp, "editorial.sqlite3"))
    os.environ.pop("DATABASE_URL", None)
    # 添加来源 / 导入外部源会改写 clients.yaml：用一份副本，仓库里那份不动
    if "CONFIG_PATH" not in os.environ:
        config = os.path.join(tmp, "clients.yaml")
        shutil.copyfile(os.path.join(BACKEND, "config", "clients.yaml"), config)
        os.environ["CONFIG_PATH"] = config
    # 不托管前端构建产物：接口测试只看 API，也避免 "/" 静态挂载和本机 dist 有关
    os.environ.setdefault("WEB_DIR", os.path.join(tmp, "no-web"))
    for name in MODEL_KEY_ENV:
        value = os.environ.pop(name, None)
        if value:
            STASHED_MODEL_ENV[name] = value
    return tmp
