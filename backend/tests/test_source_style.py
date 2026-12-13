"""RSS 选稿和风格绑定的离线验收。真实 XML 解析、筛选、检索、提示词、运行记录，替换网络及模型。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest
import yaml

from app import ingest, main, source_discovery, state
from app.config import settings
from app.models import Article
from app.style_store import StyleVectorStore
from app.vectordb import LocalVectorStore
from test_workflow import SOURCE, wf  # noqa: F401

FEED = "槟城商报"
FEED_URL = "https://news.example/feed"
PRIMARY, OTHER = "业绩报道", "地方快讯"
NOTE = "先写门店变动，再写营收。"
RULE = {"source": FEED, "style_library": PRIMARY, "instruction": NOTE}


@pytest.fixture()
def client(wf, tmp_path, monkeypatch):
    config = tmp_path / "clients.yaml"
    config.write_text("profile: test\nfetch:\n  full_text: false\nsources: []\n", encoding="utf-8")
    monkeypatch.setattr(settings, "config_path", str(config))
    monkeypatch.setattr(settings, "_yaml", None)
    monkeypatch.setattr(settings, "yaml_snapshot", None)
    monkeypatch.setattr(state, "store", LocalVectorStore(str(tmp_path / "articles.json")))
    monkeypatch.setattr(state, "draft_store", state.DraftStore(str(tmp_path / "drafts.json")))
    monkeypatch.setattr(state, "source_health", state.SourceHealthStore(str(tmp_path / "health.json")))
    monkeypatch.setattr(state, "style_store", StyleVectorStore(str(tmp_path / "style.json")))
    monkeypatch.setattr(source_discovery, "discover_feed_url", lambda url, timeout=None: url)
    monkeypatch.setattr(state.job_manager._executor, "submit", lambda fn, *args: fn(*args))
    feed = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{FEED}</title>
      <item><title>家具厂门店扩张</title><link>https://news.example/shops</link><description>{SOURCE}</description></item>
      <item><title>海港延长服务</title><link>https://news.example/port</link><description>夜间提货启用预约。</description></item>
    </channel></rss>""".encode()
    monkeypatch.setattr(ingest, "bounded_get", lambda url, **kwargs:
                        (SimpleNamespace(status_code=200, url=url, headers={"Content-Type": "application/rss+xml; charset=utf-8"}), feed))
    # 两库主题相同，未绑定的库更相似；绝不能因相似度更高而串库。
    state.style_store.add_articles([
        Article(id=name, source=name, title="范文-" + name, url=f"https://styles.example/{i}",
                full_text=body, chunks=[body])
        for i, (name, body) in enumerate([(PRIMARY, SOURCE + "业绩分析"), (OTHER, SOURCE)])
    ])
    monkeypatch.setattr(wf, "chat", Mock(wraps=wf.chat))
    test_client = TestClient(main.app)
    assert test_client.post("/sources", json={"name": FEED, "url": FEED_URL}).status_code == 200
    return test_client


def pick(client):
    job = client.post("/jobs/ingest", json={"sources": [FEED]}).json()
    assert client.get("/jobs/" + job["id"]).json()["result"]["ingested"] == 2
    found = client.post("/filter", json={"query": "门店", "source": FEED}).json()["candidates"]
    assert [x["title"] for x in found] == ["家具厂门店扩张"]
    aid = found[0]["id"]
    assert client.post("/workflow/runs", json={"article_id": aid}).status_code == 400
    assert client.post("/confirm", json={"article_ids": [aid]}).json()["confirmed"] == 1
    return aid


def execute(client, wf, aid, **params):
    wf.chat.assert_not_called()
    response = client.post("/workflow/runs", json={"article_id": aid, **params})
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["status"] == "waiting_review", run
    wf.chat.assert_called_once()
    sent = json.loads(wf.chat.call_args.args[0][-1]["content"])
    return run, sent


def test_selected_article_uses_persisted_feed_style(client, wf):
    result = client.put("/sources/style", json=RULE)
    assert result.status_code == 200, result.text
    source = result.json()["source"]
    data = yaml.safe_load(Path(settings.config_path).read_text(encoding="utf-8"))
    assert data == {"profile": "test", "fetch": {"full_text": False}, "sources": [source]}
    settings._yaml = None
    assert client.get("/sources").json()["sources"][0]["style_library"] == PRIMARY
    aid = pick(client)
    run, sent = execute(client, wf, aid)
    assert sent["source_article"]["url"] == "https://news.example/shops"
    assert sent["user_instruction"] == run["options"]["instruction"] == NOTE
    assert sent["brand_voice"]["id"] == sent["style_profile"]["library"] == PRIMARY
    assert [x["source"] for x in sent["style_references"]] == [PRIMARY]
    assert [x["article_id"] for x in run["state"]["style"]["examples"]] == [PRIMARY]
    draft = state.draft_store.get(run["draft_id"])
    assert draft["style_library"] == PRIMARY and NOTE in draft["instruction"]
    assert state.store.get_article(aid)["rewrite"]["style_library"] == PRIMARY


@pytest.mark.parametrize("params, library, note", [
    ({"style_library": OTHER}, OTHER, None),
    ({"style_library": OTHER, "instruction": "只写事实"}, OTHER, "只写事实"),
    ({"style_library": None}, None, None),
    ({"instruction": None}, PRIMARY, None),
    ({"instruction": "先写营收"}, PRIMARY, "先写营收"),
    ({"use_style": False}, None, None),
    ({"use_style": False, "instruction": "单独写作"}, None, "单独写作"),
])
def test_per_article_overrides(client, wf, params, library, note):
    aid = pick(client)
    assert client.put("/sources/style", json=RULE).status_code == 200
    run, sent = execute(client, wf, aid, **params)
    assert run["options"]["style_library"] == library
    assert run["options"]["instruction"] == note
    assert NOTE not in sent["user_instruction"]
    if note:
        assert sent["user_instruction"] == note
    if not params.get("use_style", True):
        assert sent["style_status"] == "disabled"
        assert not sent["brand_voice"] and not sent["style_profile"] and not sent["style_references"]
    elif library:
        assert sent["brand_voice"]["id"] == library
        assert [x["source"] for x in sent["style_references"]] == [library]
    else:
        assert {x["source"] for x in sent["style_references"]} == {PRIMARY, OTHER}
    assert client.get("/sources").json()["sources"][0]["instruction"] == NOTE


def test_unbind_removes_both_defaults(client, wf):
    assert client.put("/sources/style", json=RULE).status_code == 200
    assert client.put("/sources/style", json={"source": FEED, "style_library": None, "instruction": None}).status_code == 200
    source = yaml.safe_load(Path(settings.config_path).read_text(encoding="utf-8"))["sources"][0]
    assert "style_library" not in source and "instruction" not in source
    run, sent = execute(client, wf, pick(client))
    assert run["options"]["style_library"] is None and NOTE not in sent["user_instruction"]


def test_invalid_binding_never_changes_configuration(client, wf):
    assert client.put("/sources/style", json=RULE).status_code == 200
    path = Path(settings.config_path)
    before = path.read_bytes()
    for changes, code in [({"source": FEED[:2]}, 404), ({"style_library": "未知"}, 400),
                          ({"style_library": "__all__"}, 400), ({"style_library": "  "}, 422),
                          ({"instruction": "长" * 2001}, 422), ({"typo": True}, 422)]:
        assert client.put("/sources/style", json={**RULE, **changes}).status_code == code
    assert path.read_bytes() == before
    aid = pick(client)
    for changes in [{"style_library": "未导入"}, {"use_style": False, "style_library": PRIMARY}]:
        response = client.post("/workflow/runs", json={"article_id": aid, **changes})
        assert response.status_code == 400
    state.style_store.documents.pop(PRIMARY)
    assert client.post("/workflow/runs", json={"article_id": aid}).status_code == 400
    assert client.get("/workflow/runs").json()["runs"] == []
    wf.chat.assert_not_called()


def test_paste_never_uses_rss_binding(client, wf):
    assert client.post("/sources", json={"name": "粘贴导入", "url": FEED_URL + "/paste"}).status_code == 200
    assert client.put("/sources/style", json={**RULE, "source": "粘贴导入"}).status_code == 200
    aid = client.post("/articles/paste", json={"text": SOURCE}).json()["article"]["id"]
    run, sent = execute(client, wf, aid)
    assert run["options"]["style_library"] is None and NOTE not in sent["user_instruction"]


def test_external_story_with_same_label_does_not_inherit(client, wf):
    assert client.put("/sources/style", json=RULE).status_code == 200
    article = {"title": "新开门店", "source": FEED, "url": "https://news.example/import", "snippet": SOURCE}
    imported = client.post("/external/import", json={"items": [article]}).json()
    aid = imported["imported_items"][0]["id"]
    assert client.get(f"/articles/{aid}").json()["source_kind"] == "external"
    assert client.post("/confirm", json={"article_ids": [aid]}).json()["confirmed"] == 1
    run, sent = execute(client, wf, aid)
    assert run["options"]["style_library"] is None and NOTE not in sent["user_instruction"]


def test_rebinding_during_duplicate_review_applies_to_future_runs_only(client, wf):
    assert client.put("/sources/style", json=RULE).status_code == 200
    aid = pick(client)
    assert client.get(f"/articles/{aid}").json()["source_kind"] == "rss"
    state.store.get_article(aid)["possible_duplicate_of"] = [{"id": "previous", "score": 0.94}]
    run = client.post("/workflow/runs", json={"article_id": aid}).json()
    assert run["status"] == "waiting_duplicate"
    wf.chat.assert_not_called()
    assert client.put("/sources/style", json={"source": FEED, "style_library": OTHER}).status_code == 200
    response = client.post(f"/workflow/runs/{run['run_id']}/decision", json={"decision": "continue"}).json()
    assert response["status"] == "waiting_review"
    sent = json.loads(wf.chat.call_args.args[0][-1]["content"])
    assert sent["brand_voice"]["id"] == PRIMARY
    assert sent["user_instruction"] == NOTE
    assert client.get("/sources").json()["sources"][0]["style_library"] == OTHER


def test_instruction_alone_and_ambiguous_feed_names(client, wf):
    assert client.put("/sources/style", json={**RULE, "style_library": None}).status_code == 200
    run, sent = execute(client, wf, pick(client))
    assert run["options"]["style_library"] is None and sent["user_instruction"] == NOTE
    settings.sources.append({"name": FEED, "url": FEED_URL + "/other"})
    assert client.put("/sources/style", json=RULE).status_code == 409


def test_concurrent_updates_do_not_discard_another_source(client):
    assert client.post("/sources", json={"name": "另一家", "url": FEED_URL + "/2"}).status_code == 200
    rules = [RULE, {"source": "另一家", "style_library": OTHER}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert [r.status_code for r in pool.map(lambda rule: client.put("/sources/style", json=rule), rules)] == [200, 200]
    assert [s["style_library"] for s in client.get("/sources").json()["sources"]] == [PRIMARY, OTHER]


@pytest.mark.parametrize("endpoint", ["/rewrite", "/rewrite/batch", "/jobs/rewrite", "/jobs/rewrite/batch"])
@pytest.mark.parametrize("override", [False, True])
def test_other_rewrite_entries_follow_preview(client, wf, endpoint, override):
    assert client.put("/sources/style", json=RULE).status_code == 200
    aid = pick(client)
    params = {"style_library": None, "instruction": None} if override else {}
    brief = client.post("/rewrite/brief", json={"article_id": aid, **params}).json()
    assert brief["style_library"] == (None if override else PRIMARY)
    assert (brief["instruction"] == NOTE) is not override
    wf.chat.assert_not_called()
    selection = {"article_ids": [aid]} if endpoint.endswith("/batch") else {"article_id": aid}
    response = client.post(endpoint, json={**selection, **params})
    assert response.status_code == 200, response.text
    result = response.json()
    if endpoint.startswith("/jobs/"):
        job = client.get("/jobs/" + result["id"]).json()
        assert job["status"] == "succeeded", job
        result = job["result"]
    if endpoint.endswith("/batch"):
        assert result["rewritten"] == 1, result
    wf.chat.assert_called_once()
    sent = json.loads(wf.chat.call_args.args[0][-1]["content"])
    assert (sent["user_instruction"] == NOTE) is not override
    assert {x["source"] for x in sent["style_references"]} == ({PRIMARY, OTHER} if override else {PRIMARY})


def test_reimport_replaces_old_chunks_and_keeps_document_id(client):
    store = state.style_store
    article = Article(id=PRIMARY, source=PRIMARY, title="更新", url="https://styles.example/0",
                      full_text="旧稿。旧末段。", chunks=["旧稿。", "旧末段。"])
    assert store.add_articles([article]) == 1
    assert store.search("旧末段", library=PRIMARY)[0]["snippet"] == "旧末段。"
    article.id = "same-url-from-web"
    article.full_text, article.chunks = "新稿。", ["新稿。"]
    assert store.add_articles([article, article]) == 1
    for current in [store, StyleVectorStore(store.path)]:
        assert current.get_document(PRIMARY)["chunk_texts"] == ["新稿。"]
        assert current.get_document(article.id) is None
        assert current.get_document(OTHER)["chunk_texts"] == [SOURCE]
        assert [x["snippet"] for x in current.search("新稿", library=PRIMARY)] == ["新稿。"]


def test_style_library_cannot_take_samples_from_another_library(client):
    response = client.post("/style/ingest", json={"name": PRIMARY, "url": FEED_URL})
    assert response.status_code == 200 and response.json()["imported"] == 2
    path = Path(state.style_store.path)
    before = path.read_bytes()
    conflict = client.post("/style/ingest", json={"name": OTHER, "url": FEED_URL})
    assert conflict.status_code == 409, conflict.text
    assert path.read_bytes() == before
    assert len(state.style_store.list_library_documents(PRIMARY)) == 3
    assert len(state.style_store.list_library_documents(OTHER)) == 1


def test_external_edit_is_preserved_and_can_be_reviewed_before_retry(client):
    assert len(client.get("/sources").json()["sources"]) == 1
    path = Path(settings.config_path)
    data = yaml.safe_load(path.read_bytes())
    data["sources"].append({"name": "来源二", "url": FEED_URL + "/2"})
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    before = path.read_bytes()
    assert client.put("/sources/style", json=RULE).status_code == 409
    assert path.read_bytes() == before
    assert [item["name"] for item in client.get("/sources").json()["sources"]] == [FEED, "来源二"]
    assert client.put("/sources/style", json=RULE).status_code == 200
    saved = yaml.safe_load(path.read_bytes())["sources"]
    assert saved[0]["style_library"] == PRIMARY and saved[1] == data["sources"][1]
