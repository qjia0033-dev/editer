"""关键接口测试（pytest + TestClient）：不联网、不调模型，落盘全在临时目录。

    cd backend && .venv/bin/python -m pytest tests/test_endpoints.py -q

覆盖健康检查、草稿审核与导出、WordPress 发布前校验。
"""
import os

import pytest
import requests
from fastapi.testclient import TestClient

from app import main as M, state
from app.config import settings

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LONG_ZH = ("今年第三季度，公司在马来西亚新开了 12 家门店，营收同比增长 18%。"
           "管理层表示，明年会继续扩张，重点放在槟城和新山。"
           "不过，原材料成本上涨了 9%，毛利率因此下降了 2 个百分点。")
@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """任何出站 HTTP（平台接口、模型接口）都直接判失败。"""
    def boom(self, method, url, *a, **kw):
        raise AssertionError(f"测试不许联网：{method} {url}")
    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture
def client():
    return TestClient(M.app)


@pytest.fixture
def export_dir(tmp_path, monkeypatch):
    d = tmp_path / "exports"
    monkeypatch.setattr(state, "EXPORT_DIR", d)
    return d


def test_data_paths_isolated():
    """所有落盘路径都在临时目录，绝不碰 backend/data、backend/exports。"""
    real = (os.path.join(BACKEND, "data"), os.path.join(BACKEND, "exports"))
    paths = [settings.local_store_path, settings.style_store_path, settings.draft_store_path,
             settings.job_store_path, settings.source_health_path, settings.usage_store_path,
             settings.edit_log_path, settings.publish_accounts_path, settings.publish_log_path,
             settings.env_file, str(state.EXPORT_DIR)]
    for p in paths:
        assert os.path.isabs(p), p
        assert not os.path.abspath(p).startswith(real), p


# ----------------------------------------------------------------- /health

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["vector_backend"] == "local"
    assert isinstance(body["sources"], int)
    assert r.headers.get("x-request-id")


# ----------------------------------------------------------------- 草稿流程

def _new_draft() -> str:
    return state.draft_store.create({"title": "新开 12 家店"}, LONG_ZH, "test", "", [], submitted=False)["id"]


def test_draft_create_submit_approve_publish_export(client, export_dir):
    draft_id = _new_draft()
    d = client.get(f"/drafts/{draft_id}").json()
    assert d["status"] == "draft"
    assert d["content"] == LONG_ZH

    r = client.post(f"/drafts/{draft_id}/submit")
    assert r.status_code == 200 and r.json()["submitted"] is True

    r = client.post(f"/drafts/{draft_id}/approve", json={"score": 5, "note": "可以发"})
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["approved_at"]

    r = client.post(f"/drafts/{draft_id}/publish")
    assert r.status_code == 200, r.text
    pub = r.json()
    assert pub["status"] == "published"
    files = sorted(p.name for p in export_dir.iterdir())
    assert len(files) == 2 and {f.rsplit(".", 1)[1] for f in files} == {"csv", "json"}
    assert all(f.startswith(f"published-{draft_id}-") for f in files)

    listing = client.get("/exports").json()
    assert listing["count"] == 2
    csv = client.get(listing["files"][0]["url"] if listing["files"][0]["name"].endswith(".csv")
                     else listing["files"][1]["url"])
    assert csv.status_code == 200 and "新开 12 家店" in csv.text

    # 发布后不能再审核 / 送审 / 重复发布
    assert client.post(f"/drafts/{draft_id}/approve").status_code == 400
    assert client.post(f"/drafts/{draft_id}/submit").status_code == 400
    assert client.post(f"/drafts/{draft_id}/publish").status_code == 400
    assert len(list(export_dir.iterdir())) == 2


def test_draft_publish_requires_approval(client, export_dir):
    draft_id = _new_draft()
    client.post(f"/drafts/{draft_id}/submit")
    r = client.post(f"/drafts/{draft_id}/publish")
    assert r.status_code == 400 and "审核通过" in r.json()["detail"]
    assert not export_dir.exists() or not any(export_dir.iterdir())  # 没通过审核，不留导出文件


def test_bmi_reading_list_does_not_import_articles(client, tmp_path, monkeypatch):
    from app.style_store import StyleVectorStore

    store = StyleVectorStore(str(tmp_path / "empty-style.json"))
    monkeypatch.setattr(state, "style_store", store)
    response = client.get("/style/bmi-sources")
    assert response.status_code == 200
    sources = response.json()["items"]
    assert sources
    assert all(all(row[key].strip() for key in
                   ("title", "issue", "pages", "published_at", "byline", "style_note", "style_note_en")) for row in sources)
    assert all(row["url"].startswith("https://") for row in sources)
    assert store.stats()["documents"] == 0
    assert store.stats()["chunks"] == 0
    assert not (tmp_path / "empty-style.json").exists()


def test_draft_not_found(client):
    for method, path in (("GET", "/drafts/nope"), ("POST", "/drafts/nope/submit"),
                         ("POST", "/drafts/nope/approve"), ("POST", "/drafts/nope/publish")):
        assert client.request(method, path).status_code == 404, path


def test_export_download_rejects_traversal(client, export_dir):
    assert client.get("/exports/..%2F.env").status_code == 404
    assert client.get("/exports/nothing.csv").status_code == 404


# ----------------------------------------------------------------- /publish 本地校验

@pytest.mark.parametrize("payload, status, phrase", [
    ({"platform": "myspace", "version": {"body": "hi"}}, 404, "未知平台"),
    ({"platform": "website", "mode": "invalid", "version": {"body": "hi"}}, 400, "不支持这种发布方式"),
    ({"platform": "website", "version": {"body": " "}}, 400, "正文为空"),
    ({"platform": "website", "version": {"body": "hi"}, "draft_id": "missing"}, 404, "草稿不存在"),
    ({"platform": "website", "version": {"body": "hi"}}, 400, "draft_id"),
])
def test_publish_validation(client, payload, status, phrase):
    r = client.post("/publish", json=payload)
    assert r.status_code == status, r.text
    assert phrase in r.json()["detail"]


def test_publish_schema_errors(client):
    assert client.post("/publish", json={"platform": "website"}).status_code == 422


def test_network_guard_blocks_real_requests():
    """conftest 的断网真的生效：连外网的请求在 DNS 这一步就失败，并被记下来。"""
    from conftest import no_network
    with no_network() as attempts:
        # 本文件的 no_network 夹具拦的是 Session.request，这里绕过它直接走 HTTPAdapter
        with pytest.raises(requests.ConnectionError):
            requests.adapters.HTTPAdapter().send(
                requests.Request("GET", "https://example.com/").prepare(), timeout=1)
    assert attempts == ["example.com"]
