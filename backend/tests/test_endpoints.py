"""关键接口测试（pytest + TestClient）：不联网、不调模型，落盘全在临时目录。

    cd backend && .venv/bin/python -m pytest tests/test_endpoints.py -q

覆盖：/health、/self-detector/scan、/platforms/check、/jobs/matrix 校验、
草稿 建→送审→通过→发布导出、/publish 发帖前的本地校验。
"""
import os

import pytest
import requests
from fastapi.testclient import TestClient

from app import main as M, state
from app import platforms as P
from app.config import settings
from app.services.matrix import _MATRIX_MAX_PLATFORMS

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LONG_ZH = ("今年第三季度，公司在马来西亚新开了 12 家门店，营收同比增长 18%。"
           "管理层表示，明年会继续扩张，重点放在槟城和新山。"
           "不过，原材料成本上涨了 9%，毛利率因此下降了 2 个百分点。")
AI_ZH = ("在当今快速发展的数字化时代，人工智能正在深刻改变着各行各业的格局。"
         "通过赋能企业实现降本增效，AI技术不仅提升了运营效率，更是推动了整个产业生态的闭环建设。"
         "未来，人工智能必将重塑商业世界的底层逻辑。总体而言，这一趋势彰显了技术创新的重要价值。")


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
             settings.handoff_path, settings.env_file, str(state.EXPORT_DIR)]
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


# ----------------------------------------------------------------- /self-detector/scan

def test_self_detector_rules_only(client):
    r = client.post("/self-detector/scan", json={"text": AI_ZH, "use_model": False})
    assert r.status_code == 200
    d = r.json()
    assert d["lang"] == "zh"
    assert d["overall"]["risk_level"] == "high"
    assert d["rule_hits"].get("buzzword", 0) > 0
    assert d["hits"] and all(h.get("why") and h.get("suggestion") for h in d["hits"])
    assert d["model_layer"]["status"] == "skipped"
    assert d["char_count"] > 0


def test_self_detector_auto_lang_english(client):
    text = "The quarterly report shows revenue grew by twelve percent across all regions this year."
    r = client.post("/self-detector/scan", json={"text": text, "use_model": False})
    assert r.status_code == 200
    assert r.json()["lang"] == "en"


@pytest.mark.parametrize("text", ["", "太短了", "   \n  "])
def test_self_detector_too_short(client, text):
    r = client.post("/self-detector/scan", json={"text": text, "use_model": False})
    assert r.status_code == 400
    assert r.json()["error"]["type"] == "bad_request"


def test_self_detector_requires_text(client):
    assert client.post("/self-detector/scan", json={}).status_code == 422


# ----------------------------------------------------------------- /platforms/check

def test_platforms_check_ok(client):
    r = client.post("/platforms/check", json={
        "platform": "xiaohongshu", "title": "门店扩张", "body": LONG_ZH, "hashtags": ["门店", "马来西亚", "零售"]})
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True and d["issues"] == []
    assert {x["field"] for x in d["limits"]} >= {"title", "body", "hashtags"}


def test_platforms_check_reports_issues(client):
    r = client.post("/platforms/check", json={
        "platform": "xiaohongshu", "title": "测" * 30, "body": LONG_ZH, "hashtags": ["门店"]})
    d = r.json()
    assert r.status_code == 200 and d["ok"] is False
    types = {i["type"] for i in d["issues"]}
    assert {"length", "hashtags"} <= types
    title = next(x for x in d["limits"] if x["field"] == "title")
    assert title["value"] == 30 and title["max"] == 20 and title["ok"] is False


def test_platforms_check_unknown_platform(client):
    r = client.post("/platforms/check", json={"platform": "myspace", "body": "x"})
    assert r.status_code == 400
    assert "未知平台" in r.json()["detail"]


# ----------------------------------------------------------------- /jobs/matrix

@pytest.mark.parametrize("payload, phrase", [
    ({"text": "太短", "platforms": ["x"]}, "素材太短"),
    ({"text": "长" * 8001, "platforms": ["x"]}, "素材太长"),
    ({"text": LONG_ZH, "platforms": []}, "至少选择一个平台"),
    ({"text": LONG_ZH, "platforms": ["myspace"]}, "未知平台"),
    ({"text": LONG_ZH, "platforms": list(P.PLATFORMS)[:_MATRIX_MAX_PLATFORMS + 1]}, "一次最多选"),
    ({"text": LONG_ZH, "platforms": ["x"], "requirements": "要" * 501}, "额外要求"),
    ({"text": LONG_ZH, "platforms": ["x"], "output_language": {"x": "fr"}}, "output_language"),
    ({"text": LONG_ZH, "platforms": ["x"], "output_language": {"myspace": "en"}}, "output_language"),
    ({"text": LONG_ZH, "platforms": ["x"], "voice_id": "no-such-voice"}, "品牌声音"),
])
def test_matrix_job_validation(client, payload, phrase):
    before = len(state.job_manager.list(1000))
    r = client.post("/jobs/matrix", json=payload)
    assert r.status_code == 400, r.text
    assert phrase in r.json()["detail"]
    assert len(state.job_manager.list(1000)) == before  # 校验不过不建任务


def test_matrix_job_schema_errors(client):
    assert client.post("/jobs/matrix", json={"text": LONG_ZH}).status_code == 422
    assert client.post("/jobs/matrix", json={"platforms": ["x"]}).status_code == 422


def test_matrix_job_accepted_and_dedupes(client, monkeypatch):
    # 只看提交：不让后台线程真的跑（否则会去调模型）
    monkeypatch.setattr(state.job_manager._executor, "submit", lambda *a, **kw: None)
    r = client.post("/jobs/matrix", json={"text": LONG_ZH, "platforms": ["x", "linkedin", "x"]})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["type"] == "matrix" and job["status"] == "queued"
    assert job["title"] == "文案矩阵：2 个平台"
    assert "payload" not in job  # 对外视图不带请求原文
    assert state.job_manager.jobs[job["id"]]["payload"]["platforms"] == ["x", "linkedin"]
    assert client.get(f"/jobs/{job['id']}").json()["id"] == job["id"]


# ----------------------------------------------------------------- 草稿流程

def _new_draft(client) -> str:
    r = client.post("/matrix/save", json={
        "source_text": LONG_ZH, "source_title": "门店扩张",
        "versions": [{"platform": "xiaohongshu", "title": "新开 12 家店", "body": LONG_ZH,
                      "hashtags": ["门店", "马来西亚", "零售"]}]})
    assert r.status_code == 200, r.text
    (draft_id,) = r.json()["drafts"]
    return draft_id


def test_matrix_save_validation(client):
    v = {"platform": "xiaohongshu", "body": LONG_ZH}
    assert client.post("/matrix/save", json={"source_text": " ", "versions": [v]}).status_code == 400
    assert client.post("/matrix/save", json={"source_text": LONG_ZH, "versions": []}).status_code == 400
    bad = {"platform": "myspace", "body": LONG_ZH}
    assert client.post("/matrix/save", json={"source_text": LONG_ZH, "versions": [bad]}).status_code == 400
    empty = {"platform": "xiaohongshu", "body": "  "}
    assert client.post("/matrix/save", json={"source_text": LONG_ZH, "versions": [empty]}).status_code == 400


def test_draft_create_submit_approve_publish_export(client, export_dir):
    draft_id = _new_draft(client)
    d = client.get(f"/drafts/{draft_id}").json()
    assert d["status"] == "draft"
    assert "#门店" in d["content"]  # 话题拼进正文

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
    draft_id = _new_draft(client)
    client.post(f"/drafts/{draft_id}/submit")
    r = client.post(f"/drafts/{draft_id}/publish")
    assert r.status_code == 400 and "审核通过" in r.json()["detail"]
    assert not export_dir.exists() or not any(export_dir.iterdir())  # 没通过审核，不留导出文件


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
    ({"platform": "xiaohongshu", "version": {"body": "hi"}}, 400, "没有开放发帖接口"),
    ({"platform": "x", "mode": "draft", "version": {"body": "hi"}}, 400, "不支持这种发布方式"),
    ({"platform": "x", "version": {"body": "   "}}, 400, "正文为空"),
    ({"platform": "x", "version": {"body": "hi"}, "draft_id": "nope"}, 404, "草稿不存在"),
    ({"platform": "tiktok", "version": {"body": "hi"}}, 400, "不能发纯文字"),
    ({"platform": "tiktok", "version": {"body": "hi"},
      "media": {"type": "video", "urls": ["http://example.com/a.mp4"]}}, 400, "https://"),
    ({"platform": "x", "version": {"body": "hi"}}, 400, "还没连接"),
])
def test_publish_validation(client, payload, status, phrase):
    r = client.post("/publish", json=payload)
    assert r.status_code == status, r.text
    assert phrase in r.json()["detail"]


def test_publish_schema_errors(client):
    assert client.post("/publish", json={"platform": "x"}).status_code == 422
    r = client.post("/publish", json={"platform": "x", "version": {"body": "hi"},
                                       "media": {"type": "video", "urls": ["https://a.example/x"] * 36}})
    assert r.status_code == 422


def test_network_guard_blocks_real_requests():
    """conftest 的断网真的生效：连外网的请求在 DNS 这一步就失败，并被记下来。"""
    from conftest import no_network
    with no_network() as attempts:
        # 本文件的 no_network 夹具拦的是 Session.request，这里绕过它直接走 HTTPAdapter
        with pytest.raises(requests.ConnectionError):
            requests.adapters.HTTPAdapter().send(
                requests.Request("GET", "https://example.com/").prepare(), timeout=1)
    assert attempts == ["example.com"]
