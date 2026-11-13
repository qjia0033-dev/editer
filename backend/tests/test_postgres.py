"""同一套工作流和登录在真的 PostgreSQL 上跑一遍（LangGraph 检查点用 PostgresSaver）。

默认跳过。要跑：先起一个 PostgreSQL，再设 TEST_DATABASE_URL，例如
    docker run -d --name editer-pg-test -e POSTGRES_USER=editer -e POSTGRES_PASSWORD=... \\
        -e POSTGRES_DB=editer_test -p 127.0.0.1:55432:5432 postgres:16-alpine
    TEST_DATABASE_URL=postgresql://editer:...@127.0.0.1:55432/editer_test .venv/bin/python -m pytest tests/test_postgres.py
测试会清空这个库里本项目的表，别指到正式库。
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app import auth, db as dbmod, main as M
from app.agents import runs

URL = os.getenv("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="设 TEST_DATABASE_URL 才跑 PostgreSQL 测试")

_TABLES = ("workflow_runs", "workflow_events", "audit_log", "users", "sessions",
           "checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations")


@pytest.fixture()
def pg(monkeypatch):
    from test_workflow import FakeProvider
    from app.services import llm_call
    database = dbmod.Database(url=URL)
    for table in _TABLES:
        database.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    database.close()
    database = dbmod.Database(url=URL)
    assert database.kind == "postgres"
    dbmod.reset_db(database)
    runs.reset()
    monkeypatch.setenv("WORKFLOW_SYNC", "1")
    monkeypatch.setenv("WORKFLOW_FAULTS", "on")
    monkeypatch.setenv("WORKFLOW_RETRY_INTERVAL", "0.01")
    monkeypatch.setattr(M.settings, "rewrite_api_key", "sk-workflow-test-not-real")
    provider = FakeProvider()
    monkeypatch.setattr(llm_call, "get_provider", lambda: provider)
    yield database
    runs.reset()
    dbmod.reset_db(None)
    database.close()


def test_health_reports_postgres(pg):
    body = TestClient(M.app).get("/health").json()
    assert body["database"] == "ok" and body["database_kind"] == "postgres"


def test_workflow_on_postgres_with_checkpoint_resume(pg):
    from test_workflow import add_article, kinds, start
    run = start(add_article(), fault_spec={"llm_timeout": 4})
    assert run["status"] == "failed" and run["current_node"] == "generate"
    run = runs.retry(run["run_id"])
    assert run["status"] == "waiting_review"
    assert len(kinds(run, "load_article", "done")) == 1
    # 检查点真的写进了 PostgreSQL
    n = pg.query_one("SELECT COUNT(*) AS n FROM checkpoints WHERE thread_id = ?", (run["run_id"],))["n"]
    assert n > 0
    # 换一个新的连接池和新编译的图（相当于服务重启），还能从检查点接着审核
    runs.reset()
    fresh = dbmod.Database(url=URL)
    dbmod.reset_db(fresh)
    try:
        run = runs.decide(run["run_id"], "approve")
        assert run["status"] == "approved"
    finally:
        fresh.close()


def test_auth_on_postgres(pg, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "on")
    auth.create_user("rita", "review-password-1", "reviewer")
    client = TestClient(M.app)
    tok = client.post("/auth/login", json={"username": "rita", "password": "review-password-1"}).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}
    assert client.get("/auth/me", headers=headers).json()["role"] == "reviewer"
    client.post("/drafts/nope/approve", headers=headers)
    row = pg.query_one("SELECT actor, action, target, status_code FROM audit_log WHERE action = 'POST'")
    assert row == {"actor": "rita", "action": "POST", "target": "/drafts/nope/approve", "status_code": 404}
