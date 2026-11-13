"""登录、角色权限、审计日志（AUTH_MODE=on）。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import auth, db as dbmod, main as M


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "on")
    dbmod.reset_db(dbmod.Database(url="", sqlite_path=str(tmp_path / "auth.sqlite3")))
    auth.create_user("boss", "admin-password-1", "admin")
    auth.create_user("rita", "review-password-1", "reviewer")
    auth.create_user("eddy", "editor-password-1", "editor")
    yield TestClient(M.app)
    dbmod.reset_db(None)


def token(client, name, password):
    r = client.post("/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_password_hash_roundtrip():
    h = auth.hash_password("correct horse battery")
    assert h.startswith("scrypt$") and "correct" not in h
    assert auth.verify_password("correct horse battery", h)
    assert not auth.verify_password("wrong", h)
    assert not auth.verify_password("x", "garbage")


def test_public_paths_and_login_required(client):
    assert client.get("/health").status_code == 200
    assert client.get("/auth/status").json() == {"enabled": True}
    r = client.get("/drafts")
    assert r.status_code == 401 and r.json()["error"]["type"] == "auth_required"
    assert client.get("/drafts", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_bad_login_is_audited_without_password(client):
    r = client.post("/auth/login", json={"username": "boss", "password": "wrong-password"})
    assert r.status_code == 401
    rows = dbmod.get_db().query("SELECT * FROM audit_log WHERE action = 'login_failed'")
    assert rows and "wrong-password" not in str(rows)


def test_roles(client):
    editor = token(client, "eddy", "editor-password-1")
    reviewer = token(client, "rita", "review-password-1")
    admin = token(client, "boss", "admin-password-1")
    assert client.get("/drafts", headers=editor).status_code == 200
    # 审核、发布要审稿人
    r = client.post("/drafts/any/approve", headers=editor)
    assert r.status_code == 403 and "reviewer" in r.json()["detail"]
    assert client.post("/drafts/any/approve", headers=reviewer).status_code == 404  # 过了权限，草稿不存在
    assert client.post("/publish", headers=editor, json={"platform": "website", "version": {"body": "x"}}).status_code == 403
    # 设置、发布账号、账号管理、审计只给管理员
    assert client.get("/audit", headers=reviewer).status_code == 403
    assert client.get("/audit", headers=admin).status_code == 200
    assert client.get("/auth/users", headers=reviewer).status_code == 403
    assert client.put("/publish/channels/website", headers=reviewer, json={"creds": {}}).status_code == 403
    me = client.get("/auth/me", headers=reviewer).json()
    assert me == {"username": "rita", "role": "reviewer", "auth_enabled": True}


def test_workflow_review_needs_reviewer(client, monkeypatch):
    editor = token(client, "eddy", "editor-password-1")
    r = client.post("/workflow/runs/run-x/decision", headers=editor, json={"decision": "approve"})
    assert r.status_code == 403
    r = client.post("/workflow/runs/run-x/decision", headers=editor, json={"decision": "continue"})
    assert r.status_code == 404  # 重复确认编辑能做；这里流程不存在


def test_audit_log_records_writes(client):
    admin = token(client, "boss", "admin-password-1")
    client.post("/auth/users", headers=admin, json={"username": "newbie", "password": "newbie-password", "role": "editor"})
    entries = client.get("/audit", headers=admin).json()["entries"]
    actions = {(e["actor"], e["action"], e["target"]) for e in entries}
    assert ("boss", "POST", "/auth/users") in actions
    assert ("boss", "login", "/auth/login") in actions
    assert all("newbie-password" not in str(e) for e in entries)


def test_disable_user_kills_sessions(client):
    admin = token(client, "boss", "admin-password-1")
    editor = token(client, "eddy", "editor-password-1")
    assert client.patch("/auth/users/eddy", headers=admin, json={"disabled": True}).status_code == 200
    assert client.get("/drafts", headers=editor).status_code == 401
    assert client.post("/auth/login", json={"username": "eddy", "password": "editor-password-1"}).status_code == 401
    assert client.patch("/auth/users/boss", headers=admin, json={"disabled": True}).status_code == 400


def test_logout(client):
    editor = token(client, "eddy", "editor-password-1")
    client.post("/auth/logout", headers=editor)
    assert client.get("/drafts", headers=editor).status_code == 401


def test_create_user_validation(client):
    admin = token(client, "boss", "admin-password-1")
    r = client.post("/auth/users", headers=admin, json={"username": "x y", "password": "long-enough-pw", "role": "editor"})
    assert r.status_code == 400
    r = client.post("/auth/users", headers=admin, json={"username": "ok", "password": "long-enough-pw", "role": "god"})
    assert r.status_code == 400


def test_auth_off_means_local_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "off")
    dbmod.reset_db(dbmod.Database(url="", sqlite_path=str(tmp_path / "off.sqlite3")))
    try:
        c = TestClient(M.app)
        assert c.get("/auth/me").json() == {"username": "local", "role": "admin", "auth_enabled": False}
        assert c.get("/drafts").status_code == 200
        assert c.post("/auth/login", json={"username": "a", "password": "b"}).status_code == 400
    finally:
        dbmod.reset_db(None)


def test_bootstrap_admin_only_when_empty(tmp_path, monkeypatch):
    dbmod.reset_db(dbmod.Database(url="", sqlite_path=str(tmp_path / "boot.sqlite3")))
    try:
        monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN", "first")
        monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", "first-password-1")
        assert auth.bootstrap_admin() is True
        assert auth.bootstrap_admin() is False
        assert [u["username"] for u in auth.list_users()] == ["first"]
    finally:
        dbmod.reset_db(None)
