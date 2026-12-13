"""编辑部数据库：工作流运行记录、节点事件、审计日志、账号和登录会话。

两种后端，表结构一样：
- 没设 DATABASE_URL：SQLite 文件（EDITORIAL_DB_PATH，默认 data/editorial.sqlite3），本机开发用。
- DATABASE_URL=postgresql://...：PostgreSQL（Docker Compose 部署用），连接池由 psycopg_pool 管。

LangGraph 的检查点（工作流每一步的状态）也存在同一个库里：SQLite 用 SqliteSaver，PostgreSQL 用 PostgresSaver。
文章、草稿、风格库仍是 backend/data/ 下的 JSON 文件，不在这里。

SQL 一律用 ? 占位符，PostgreSQL 下自动换成 %s。JSON 字段存成文本。
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger("db")

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS workflow_runs (
        run_id TEXT PRIMARY KEY,
        article_id TEXT NOT NULL,
        status TEXT NOT NULL,
        current_node TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        summary TEXT NOT NULL DEFAULT '{}'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_runs_updated ON workflow_runs (updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_runs_status_article ON workflow_runs (status, article_id)",
    """CREATE TABLE IF NOT EXISTS workflow_events (
        id {autoinc},
        run_id TEXT NOT NULL,
        at TEXT NOT NULL,
        node TEXT NOT NULL,
        kind TEXT NOT NULL,
        message TEXT NOT NULL DEFAULT '',
        message_en TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '{}'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_events_run ON workflow_events (run_id, id)",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id {autoinc},
        at TEXT NOT NULL,
        actor TEXT NOT NULL,
        role TEXT NOT NULL,
        action TEXT NOT NULL,
        target TEXT NOT NULL DEFAULT '',
        status_code INTEGER NOT NULL DEFAULT 0,
        request_id TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '{}'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_audit_at ON audit_log (at)",
    """CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL,
        disabled INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at REAL NOT NULL
    )""",
)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def dumps(value) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, default=str)


def loads(text):
    try:
        return json.loads(text) if text else {}
    except (TypeError, ValueError):
        return {}


class Database:
    """很薄的一层：execute / query / query_one。线程安全。"""

    def __init__(self, url: str | None = None, sqlite_path: str | None = None):
        self.url = (url if url is not None else os.getenv("DATABASE_URL", "")).strip()
        self.kind = "postgres" if self.url.startswith(("postgres://", "postgresql://")) else "sqlite"
        self._lock = threading.RLock()
        self._pool = None
        self._conn = None
        self._saver = None
        if self.kind == "postgres":
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            # LangGraph 的 PostgresSaver 要求 autocommit + dict_row + 关掉预编译
            self._pool = ConnectionPool(self.url, min_size=1, max_size=int(os.getenv("DB_POOL_SIZE", "5")),
                                        kwargs={"autocommit": True, "row_factory": dict_row,
                                                "prepare_threshold": None},
                                        open=True)
            self.where = "postgresql"
        else:
            path = sqlite_path or os.getenv("EDITORIAL_DB_PATH", "data/editorial.sqlite3")
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.path = path
            self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self.where = f"sqlite:{path}"
        self._create_schema()

    # ------------------------------------------------------------ 基本操作
    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.kind == "postgres" else sql

    def _create_schema(self) -> None:
        autoinc = "BIGSERIAL PRIMARY KEY" if self.kind == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        for stmt in _SCHEMA:
            self.execute(stmt.replace("{autoinc}", autoinc))
        self._add_column("workflow_events", "message_en", "TEXT NOT NULL DEFAULT ''")

    def _add_column(self, table: str, column: str, ddl: str) -> None:
        """给旧库补列（早期建的表没有这一列）。"""
        if self.kind == "postgres":
            self.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {ddl}")
            return
        cols = {r["name"] for r in self.query(f"PRAGMA table_info({table})")}
        if column not in cols:
            self.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        """执行写语句，返回影响的行数。"""
        sql = self._sql(sql)
        if self.kind == "postgres":
            with self._pool.connection() as conn:
                cur = conn.execute(sql, params)
                return cur.rowcount
        with self._lock:
            cur = self._conn.execute(sql, params)
            return cur.rowcount

    def query(self, sql: str, params: tuple | list = ()) -> list[dict]:
        sql = self._sql(sql)
        if self.kind == "postgres":
            with self._pool.connection() as conn:
                return [dict(r) for r in conn.execute(sql, params).fetchall()]
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple | list = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # ------------------------------------------------------------ LangGraph 检查点
    def checkpointer(self):
        """同一个库里的 LangGraph 检查点存储，整个进程共用一个。"""
        with self._lock:
            if self._saver is not None:
                return self._saver
            if self.kind == "postgres":
                from langgraph.checkpoint.postgres import PostgresSaver
                saver = PostgresSaver(self._pool)
            else:
                from langgraph.checkpoint.sqlite import SqliteSaver
                conn = sqlite3.connect(self.path, check_same_thread=False)
                conn.execute("PRAGMA busy_timeout=5000")
                saver = SqliteSaver(conn)
            saver.setup()
            self._saver = saver
            return saver

    def ping(self) -> bool:
        try:
            self.query("SELECT 1 AS ok")
            return True
        except Exception as e:  # noqa: BLE001 — 健康检查只要结论
            log.warning("database ping failed: %s", type(e).__name__)
            return False

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
        if self._conn is not None:
            self._conn.close()


_db: Database | None = None
_db_lock = threading.Lock()


def get_db() -> Database:
    global _db
    with _db_lock:
        if _db is None:
            _db = Database()
            log.info("editorial database ready", extra={"where": _db.where})
        return _db


def reset_db(db: Database | None = None) -> None:
    """测试用：换成一个新库（或指定的库）。"""
    global _db
    with _db_lock:
        _db = db
