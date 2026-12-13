"""采集、选稿与确认都在调用改写模型之前。"""
import json
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app import main, state
from app.models import Article
from app.services import ingest
from app.vectordb import LocalVectorStore
from test_workflow import SOURCE, wf  # noqa: F401


def test_only_started_article_reaches_rewrite_model(wf, tmp_path, monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(state, "store", LocalVectorStore(str(tmp_path / "articles.json")))
    monkeypatch.setattr(state, "draft_store", state.DraftStore(str(tmp_path / "drafts.json")))
    monkeypatch.setattr(state, "source_health", state.SourceHealthStore(str(tmp_path / "health.json")))
    feed = {"name": "商报", "url": "https://feed.example/rss"}
    monkeypatch.setattr(main.settings, "_yaml", {"sources": [feed]})
    articles = [
        Article(id=key, title=title, url=f"https://feed.example/{key}", source=feed["name"],
                full_text=text, chunks=[text])
        for key, title, text in [
            ("factory", "家具厂新开门店", SOURCE),
            ("bakery", "面包房试点无人门店", "一间面包房将试行自助结账，顾客可扫码购买面包。"),
            ("port", "北港启用新码头", "港口新建的集装箱泊位开始装卸货物。"),
        ]
    ]
    monkeypatch.setattr(ingest, "fetch_source_detailed", lambda src: (articles, None))
    monkeypatch.setattr(ingest, "enrich", lambda art: None)  # 样例已含全文
    monkeypatch.setattr(state.job_manager._executor, "submit", lambda fn, *args: fn(*args))
    monkeypatch.setattr(wf, "chat", Mock(wraps=wf.chat))

    def statuses():
        return {a["id"]: (a["status"], a["has_rewrite"]) for a in client.get("/articles").json()["articles"]}

    job = client.post("/jobs/ingest", json={}).json()
    assert client.get("/jobs/" + job["id"]).json()["result"]["ingested"] == 3
    assert statuses() == {a.id: ("new", False) for a in articles}
    assert client.get("/articles/factory").json()["full_text"] == SOURCE
    result = client.post("/filter", json={"query": "门店", "source": feed["name"]}).json()
    assert {a["id"] for a in result["candidates"]} == {"factory", "bakery"}
    assert client.post("/confirm", json={"article_ids": ["factory"]}).json()["confirmed"] == 1
    assert statuses()["factory"] == ("saved", False)
    assert client.get("/workflow/runs").json()["runs"] == []
    wf.chat.assert_not_called()

    run = client.post("/workflow/runs", json={"article_id": "factory", "output_language": "zh"}).json()
    assert run["status"] == "waiting_review" and run["article_id"] == "factory"
    wf.chat.assert_called_once()
    messages = wf.chat.call_args.args[0]
    source = json.loads(messages[-1]["content"])["source_article"]
    assert source["url"] == articles[0].url and source["full_text"] == SOURCE
    prompt = "\n".join(message["content"] for message in messages)
    assert all(a.title not in prompt and a.full_text not in prompt for a in articles[1:])
    assert statuses() == {"factory": ("saved", True), "bakery": ("new", False), "port": ("new", False)}
