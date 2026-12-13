"""回归测试。仅使用隔离测试库、虚构来稿和模拟发布接口。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main, state
from app.agents import runs
from test_workflow import add_article, fake_wordpress, start, wf  # noqa: F401


@pytest.fixture
def reviews(monkeypatch):
    record = Mock()
    monkeypatch.setattr(state.edit_log, "record_review", record)
    return record


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_draft_content_conflicts_and_noop(decision, reviews):
    client = TestClient(main.app)
    draft = state.draft_store.create({"title": "原稿"}, "内容", "test", "", [])
    draft_id = draft["id"]
    state.draft_store.drafts[draft_id].pop("edit_count")  # 旧草稿没有版本字段
    path = f"/drafts/{draft_id}"
    body = {"title": "修订稿", "content": "内容", "expected_revision": 0}
    assert client.patch(path, json=body).json()["edit_count"] == 1
    snapshot = client.get(path).json()
    assert client.patch(path, json={**body, "content": "覆盖"}).status_code == 409
    assert client.post(f"{path}/{decision}", json={"expected_revision": 0}).status_code == 409
    assert client.get(path).json() == snapshot
    reviews.assert_not_called()
    assert client.post(f"{path}/{decision}", json={"expected_revision": 1}).status_code == 200
    reviews.assert_called_once()
    decided = client.get(path).json()
    assert client.patch(path, json={**body, "expected_revision": 1}).status_code == 200
    assert client.get(path).json() == decided


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_stale_workflow_decision_does_not_claim_run(wf, fake_wordpress, reviews, decision):
    client = TestClient(main.app)
    run = start(add_article(), publish_platform="website", publish_mode="draft")
    rid, did = run["run_id"], run["draft_id"]
    path = f"/workflow/runs/{rid}/decision"
    edited = client.patch(f"/drafts/{did}", json={
        "title": "刚修改的标题", "content": "刚修改的正文", "expected_revision": 0,
    })
    assert edited.status_code == 200
    assert client.post(path, json={"decision": decision, "expected_revision": 0}).status_code == 409
    assert runs.get(rid)["status"] == "waiting_review"
    assert state.draft_store.get(did)["status"] == "draft"
    assert fake_wordpress == []
    reviews.assert_not_called()
    current = client.post(path, json={"decision": decision, "expected_revision": 1, "note": "已核对"})
    assert current.status_code == 200
    assert current.json()["status"] == ("published" if decision == "approve" else "rejected")
    reviews.assert_called_once()
    assert fake_wordpress == ([("刚修改的标题", "刚修改的正文", "draft")] if decision == "approve" else [])


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_concurrent_edit_at_decision_write_reopens_review(wf, fake_wordpress, reviews, decision, monkeypatch):
    client = TestClient(main.app)
    run = start(add_article(), publish_platform="website", publish_mode="draft")
    rid, did = run["run_id"], run["draft_id"]
    path = f"/workflow/runs/{rid}/decision"
    write = getattr(state.draft_store, decision)

    def edit_then_write(draft_id, **kwargs):
        state.draft_store.update(draft_id, "修改后", "必须重新核对的内容")
        return write(draft_id, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(state.draft_store, decision, edit_then_write)
        result = client.post(path, json={"decision": decision, "expected_revision": 0})
    assert result.status_code == 409
    assert runs.get(rid)["pending"]["revision_conflict"] is True
    assert runs.get(rid)["status"] == "waiting_review"
    assert state.draft_store.get(did)["status"] == "draft"
    assert fake_wordpress == []
    reviews.assert_not_called()
    # 新决定必须生效，旧决定不能在恢复检查点时被重放为成功。
    fresh = "reject" if decision == "approve" else "approve"
    updated = client.post(path, json={"decision": fresh, "expected_revision": 1, "note": "看过修改"})
    assert updated.status_code == 200
    assert updated.json()["status"] == ("published" if fresh == "approve" else "rejected")
    reviews.assert_called_once()
    assert reviews.call_args.args[1] == fresh
    assert fake_wordpress == ([("修改后", "必须重新核对的内容", "draft")] if fresh == "approve" else [])


def test_deferred_approval_is_bound_to_content_when_accepted(wf, fake_wordpress, reviews, monkeypatch):
    run = start(add_article(), publish_platform="website", publish_mode="draft")
    rid, did = run["run_id"], run["draft_id"]
    queue = []
    with monkeypatch.context() as patch:
        patch.setattr(runs, "_submit", lambda *args: queue.append(args))
        assert runs.decide(rid, "approve")["status"] == "running"  # 旧客户端
    state.draft_store.update(did, "更新版本", "尚未审核")
    drive, *args = queue.pop()
    drive(*args)
    assert runs.get(rid)["status"] == "waiting_review"
    assert state.draft_store.get(did)["status"] == "draft"
    assert fake_wordpress == []
    reviews.assert_not_called()
    assert runs.decide(rid, "approve", expected_revision=1)["status"] == "published"
    assert fake_wordpress == [("更新版本", "尚未审核", "draft")]


def test_stopping_a_failure_clears_pause_details(wf):
    failed = start(add_article(), fault_spec={"llm_timeout": 5})
    assert failed["status"] == "failed" and failed["error"]
    stopped = runs.stop(failed["run_id"])
    assert stopped["status"] == "stopped"
    assert not any(stopped.get(k) for k in ("error", "error_en", "current_node", "current_label", "pending"))
    assert any(e["kind"] == "error" for e in stopped["events"])


def test_review_is_kept_with_its_original_revision(tmp_path, monkeypatch):
    import json
    from app.edit_log import EditLog

    path = tmp_path / "local-reviews.jsonl"
    monkeypatch.setattr(state, "edit_log", EditLog(str(path)))
    client = TestClient(main.app)
    draft = state.draft_store.create({"title": "原始标题"}, "原始正文", "test", "", [])
    url = "/drafts/" + draft["id"]
    assert client.post(url + "/reject", json={"reason": "请复核", "score": 2}).status_code == 200
    updated = client.patch(url, json={"title": "修改后", "content": "原始正文", "expected_revision": 0}).json()
    assert updated["status"] == "draft" and updated["review_score"] is None
    assert not updated["review_note"] and not updated["reject_reason"]
    assert updated["revision_history"][-2]["reason"] == "请复核"
    assert client.post(url + "/approve", json={"expected_revision": 1}).status_code == 200
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert [(r["title"], r["revision"]) for r in records if r["kind"] != "edit"] == [
        ("原始标题", 0), ("修改后", 1),
    ]


def test_waiting_review_survives_history_window_and_stays_bound_to_its_run(wf, reviews):
    from app.db import get_db
    client = TestClient(main.app)
    run = start(add_article())
    for i in range(51):
        get_db().execute("INSERT INTO workflow_runs(run_id, article_id, status, created_at, updated_at) "
                         "VALUES (?, ?, 'approved', ?, ?)",
                         (f"later-{i}", f"other-{i}", "2099-01-01", "2099-01-01"))
    assert run["run_id"] not in [r["run_id"] for r in client.get("/workflow/runs").json()["runs"]]
    queue = client.get("/workflow/queue").json()["runs"]
    assert sum(r["run_id"] == run["run_id"] for r in queue) == 1
    for action in ("approve","reject"):
        assert client.post(f"/drafts/{run['draft_id']}/{action}", json={}).status_code == 409
    assert runs.get(run["run_id"])["status"] == "waiting_review"
    reviews.assert_not_called()
    assert runs.decide(run["run_id"], "approve", expected_revision=0)["status"] == "approved"
    reviews.assert_called_once()


def test_new_values_after_manual_edits_and_undo(wf):
    client = TestClient(main.app)
    run = start(add_article())
    path = f"/drafts/{run['draft_id']}"
    first = client.get(path).json()
    assert first["current_check"]["new"] == []
    wrong = client.patch(path,json={"title":"已开 120 家店", "content":"营收增长 12%", "expected_revision":0}).json()
    check = wrong["current_check"]
    assert check["revision"]==1 and check["title_new"]==["120"] and check["body_new"]==["12%"]
    assert client.get(path).json()["current_check"] == check
    fixed = client.patch(path,json={"title":first["title"], "content":first["content"], "expected_revision":1}).json()
    assert fixed["current_check"]["revision"]==2 and fixed["current_check"]["new"]==[]
    assert fixed["quality"] == first["quality"]
    assert client.post(f"/workflow/runs/{run['run_id']}/decision",json={"decision":"approve","expected_revision":0}).status_code==409


def test_no_source_is_not_reported_as_verified():
    draft = state.draft_store.create({"title":"未归档材料"}, "已有 35 家", "test", "", [])
    detail = TestClient(main.app).get("/drafts/"+draft["id"]).json()
    assert detail["current_check"]=={"revision":0, "available":False}


@pytest.mark.parametrize("status", ["approved", "rejected", "published"])
def test_restart_does_not_create_an_unreviewable_run(wf, status):
    client = TestClient(main.app)
    aid = add_article()
    run = start(aid)
    runs.decide(run["run_id"], "reject" if status == "rejected" else "approve")
    if status == "published":
        state.draft_store.publish(run["draft_id"], {"json_url": "export.json"})
    response = client.post("/workflow/runs", json={"article_id": aid})
    assert response.status_code == 409 and "审核发布" in response.json()["detail"]
    assert len(runs.desk_queue()) == 1 and wf.calls == 1
    assert state.draft_store.get(run["draft_id"])["status"] == status


def test_concurrent_starts_can_only_claim_one_run(wf, monkeypatch):
    aid = add_article()
    barrier = Barrier(4)
    tasks = []
    monkeypatch.setattr(runs, "_submit", lambda *args: tasks.append(args))

    def submit():
        barrier.wait(timeout=5)
        try:
            return start(aid)["status"]
        except runs.RunError as exc:
            return str(exc.status_code)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [pool.submit(submit) for _ in range(4)]
    assert sorted(r.result() for r in results) == ["409", "409", "409", "running"]
    assert len(runs.desk_queue()) == len(tasks) == 1


def test_race_between_standalone_approval_and_reusing_an_open_draft(wf):
    aid = add_article()
    run = start(aid)
    runs.stop(run["run_id"])
    barrier = Barrier(2)

    def submit(url, payload):
        client = TestClient(main.app)
        barrier.wait(timeout=5)
        return client.post(url, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        new_run = pool.submit(submit, "/workflow/runs", {"article_id": aid})
        approve = pool.submit(submit, f"/drafts/{run['draft_id']}/approve", {"expected_revision": 0})
    assert sorted([new_run.result().status_code, approve.result().status_code]) == [200, 409]
    status = state.draft_store.get(run["draft_id"])["status"]
    assert status == ("draft" if new_run.result().status_code == 200 else "approved")


def test_restart_before_approval_worker_keeps_review_in_the_desk(wf, monkeypatch, reviews):
    client = TestClient(main.app)
    run = start(add_article())
    did, rid = run["draft_id"], run["run_id"]
    with monkeypatch.context() as patch:
        patch.setattr(runs, "_submit", lambda *args: None)
        assert runs.decide(rid, "approve")["status"] == "running"
    assert runs.recover_on_startup() == 1
    item = client.get("/workflow/queue").json()["runs"][0]
    assert item["status"] == "interrupted" and item["draft_id"] == did
    for decision in ("approve", "reject"):
        assert client.post(f"/drafts/{did}/{decision}", json={}).status_code == 409
    reviews.assert_not_called()
    assert runs.retry(rid)["status"] == "waiting_review"
    assert state.draft_store.get(did)["status"] == "draft"
    assert runs.decide(rid, "approve", expected_revision=0)["status"] == "approved"


def test_draft_already_saved_before_workflow_checkpoint_remains_owned(wf, monkeypatch):
    client = TestClient(main.app)
    aid = add_article()
    monkeypatch.setattr(runs, "_submit", lambda *args: None)
    run = start(aid)
    did = state.draft_store.create({"id": aid, "title": "新版"}, "正文", "fake", "", [])["id"]
    assert client.get("/workflow/queue").json()["runs"][0]["draft_id"] == did
    assert client.post(f"/drafts/{did}/approve", json={}).status_code == 409
    assert runs.recover_on_startup() == 1
    runs.stop(run["run_id"])
    assert client.post(f"/drafts/{did}/approve", json={}).status_code == 200


def test_old_publish_retry_cannot_send_a_different_revision(wf, fake_wordpress):
    client = TestClient(main.app)
    run = start(add_article(), publish_platform="website", publish_mode="draft", fault_spec={"publish_fail": 3})
    rid, did = run["run_id"], run["draft_id"]
    assert runs.decide(rid, "approve", expected_revision=0)["status"] == "failed"
    state.draft_store.update(did, "另一版标题", "另一版正文")
    assert client.post(f"/drafts/{did}/approve", json={"expected_revision": 1}).status_code == 409
    # 模拟旧版本已另行通过的历史稿，独立审批保护不能替代发布节点自身的验版。
    state.draft_store.approve(did, expected_revision=1)
    result = runs.retry(rid)
    assert result["status"] == "failed" and "版本已变" in result["error"]
    assert fake_wordpress == []
    assert runs.stop(rid)["status"] == "stopped"


def test_publish_retry_keeps_valid_nonzero_revision(wf, fake_wordpress):
    run = start(add_article(), publish_platform="website", publish_mode="draft", fault_spec={"publish_fail": 3})
    rid, did = run["run_id"], run["draft_id"]
    state.draft_store.update(did, "已核对", "修改过的正文")
    failed = runs.decide(rid, "approve", expected_revision=1)
    assert failed["status"] == "failed"
    assert failed["state"]["review"]["revision"] == 1
    assert runs.retry(rid)["status"] == "published"
    assert fake_wordpress == [("已核对", "修改过的正文", "draft")]


def test_late_stop_cannot_release_a_run_that_was_just_resumed(wf, monkeypatch):
    run = start(add_article(), fault_spec={"llm_timeout": 5})
    rid = run["run_id"]
    row = runs._row(rid)
    assert row["status"] == "failed"
    monkeypatch.setattr(runs, "_submit", lambda *args: None)
    assert runs.retry(rid)["status"] == "running"
    with monkeypatch.context() as patch:
        patch.setattr(runs, "_row", lambda _: row)
        with pytest.raises(runs.RunError) as conflict:
            runs.stop(rid)
    assert conflict.value.status_code == 409
    assert runs.get(rid)["status"] == "running"
    with pytest.raises(runs.RunError):
        start(run["article_id"])
