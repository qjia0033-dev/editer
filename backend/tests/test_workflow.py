"""编辑部工作流（LangGraph）：正常流程、重复确认、临时故障重试、断点恢复、结构校验失败、检索为空、发布防重复。

不联网、不调真模型：Provider 换成假模型，WordPress 发布换成假接口。
故障用 app/faults.py 在真实代码路径上注入（WORKFLOW_FAULTS=on）。
工作流在测试里同步跑完（WORKFLOW_SYNC=1）。
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod, main as M, state
from app.agents import runs
from app.llm.base import ChatResult
from app.models import Article
from app.routers import publish as publish_router
from app.services import llm_call
from app.services.rewrite_parse import ARTICLE_STRICT_KEYS

SOURCE = ("今年第三季度，槟城一家家具厂在马来西亚新开了 12 家门店，营收同比增长 18%。"
          "管理层表示，明年会继续扩张，重点放在槟城和新山。"
          "不过，原材料成本上涨了 9%，毛利率因此下降了 2 个百分点。"
          "分析师认为，扩张速度需要和现金流匹配，否则风险会放大。") * 2
GOOD = json.dumps({
    "suggested_title": "家具厂第三季度新开 12 家门店",
    "fact_anchors": ["新开 12 家门店", "营收同比增长 18%", "原材料成本上涨 9%"],
    "rewritten_text": SOURCE,
    "omitted_facts": [],
    "editorial_review_notes": "扩张计划出自管理层表态。",
    "strict_self_check": {k: True for k in ARTICLE_STRICT_KEYS},
}, ensure_ascii=False)


class FakeProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        return ChatResult(text=GOOD, model=self.model, provider=self.name)


@pytest.fixture()
def wf(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_SYNC", "1")
    monkeypatch.setenv("WORKFLOW_FAULTS", "on")
    monkeypatch.setenv("WORKFLOW_RETRY_INTERVAL", "0.01")
    monkeypatch.setenv("WORKFLOW_MAX_ATTEMPTS", "3")
    monkeypatch.setattr(M.settings, "rewrite_api_key", "sk-workflow-test-not-real")
    provider = FakeProvider()
    monkeypatch.setattr(llm_call, "get_provider", lambda: provider)
    dbmod.reset_db(dbmod.Database(url="", sqlite_path=str(tmp_path / "editorial.sqlite3")))
    runs.reset()
    yield provider
    runs.reset()
    dbmod.reset_db(None)


def start(*args, **kwargs):
    """这里的假模型回的是中文稿，所以这些用例按中文跑；英文流程见 test_english_rewrite_path。"""
    kwargs.setdefault("output_language", "zh")
    return runs.start(*args, **kwargs)


_seq = [0]


def add_article(duplicates=None) -> str:
    _seq[0] += 1
    art = Article(id=f"art-wf-{_seq[0]:04d}", title=f"家具厂扩张 {_seq[0]}", url=f"https://news.example.my/{_seq[0]}",
                  source="test-feed", summary=SOURCE[:80], full_text=SOURCE, chunks=[SOURCE[:200]],
                  possible_duplicate_of=duplicates or [])
    state.store.add_candidates([art])
    state.store.save_article(art.id)
    return art.id


def kinds(run, node=None, kind=None):
    return [e for e in run["events"] if (node is None or e["node"] == node) and (kind is None or e["kind"] == kind)]


# ------------------------------------------------------------------ 正常流程
def test_happy_path_stops_for_review_then_approves(wf):
    run = start(add_article(), user="amy")
    assert run["status"] == "waiting_review"
    assert run["current_node"] == "human_review"
    assert run["pending"]["type"] == "review"
    st = run["state"]
    assert st["draft_id"] and st["checks"]["fact_anchor_count"] == 3
    assert state.draft_store.get(st["draft_id"])["status"] == "draft"
    for node in ("load_article", "check_duplicates", "retrieve_style", "generate", "validate"):
        assert kinds(run, node), node
    assert wf.calls == 1

    run = runs.decide(run["run_id"], "approve", user="ben", note="可以发", score=4)
    assert run["status"] == "approved"
    draft = state.draft_store.get(run["draft_id"])
    assert draft["status"] == "approved" and draft["review_score"] == 4
    assert run["state"]["review"]["by"] == "ben"


def test_reject_ends_run(wf):
    run = start(add_article())
    run = runs.decide(run["run_id"], "reject", note="角度不对")
    assert run["status"] == "rejected"
    assert state.draft_store.get(run["draft_id"])["status"] == "rejected"


def test_wrong_decision_for_stage_is_refused(wf):
    run = start(add_article())
    with pytest.raises(runs.RunError):
        runs.decide(run["run_id"], "continue")
    assert runs.get(run["run_id"])["status"] == "waiting_review"


def test_one_open_run_per_article(wf):
    aid = add_article()
    start(aid)
    with pytest.raises(runs.RunError) as e:
        start(aid)
    assert e.value.status_code == 409


def test_article_must_be_confirmed_first(wf):
    art = Article(id="art-wf-unsaved", title="t", url="https://news.example.my/x", source="s",
                  full_text=SOURCE, chunks=[SOURCE[:100]])
    state.store.add_candidates([art])
    with pytest.raises(runs.RunError):
        start(art.id)


# ------------------------------------------------------------------ 条件路由：疑似重复先问人
def test_duplicate_goes_to_human_before_spending_tokens(wf):
    dup = [{"id": "art-old", "score": 0.93, "title_score": 0.8, "method": "hash"}]
    run = start(add_article(dup))
    assert run["status"] == "waiting_duplicate"
    assert run["pending"]["duplicates"][0]["id"] == "art-old"
    assert wf.calls == 0

    run = runs.decide(run["run_id"], "stop")
    assert run["status"] == "dropped" and wf.calls == 0


def test_duplicate_continue_then_flagged_in_review(wf):
    run = start(add_article([{"id": "art-old", "score": 0.9, "method": "hash"}]))
    run = runs.decide(run["run_id"], "continue")
    assert run["status"] == "waiting_review"
    assert any("疑似重复" in a for a in run["state"]["attention"])


# ------------------------------------------------------------------ 故障：自动重试、转人工、断点恢复
def test_transient_timeout_is_retried_automatically(wf):
    run = start(add_article(), fault_spec={"llm_timeout": 2})
    assert run["status"] == "waiting_review"
    assert len(kinds(run, "generate", "retry")) == 2
    assert wf.calls == 1  # 前两次在注入点就超时了，没真调模型


def test_timeout_exhausts_retries_then_resumes_from_checkpoint(wf):
    run = start(add_article(), fault_spec={"llm_timeout": 4})
    assert run["status"] == "failed" and run["current_node"] == "generate"
    assert "一共试了 3 次仍失败" in run["error"]
    assert len(kinds(run, "load_article", "done")) == 1

    run = runs.retry(run["run_id"], user="amy")
    assert run["status"] == "waiting_review"
    # 从改写这一步接着跑，前面的读文章、查重、找样例没有重做
    assert len(kinds(run, "load_article", "done")) == 1
    assert len(kinds(run, "retrieve_style")) == 1


def test_bad_json_once_is_repaired_by_revalidation(wf):
    run = start(add_article(), fault_spec={"bad_json": 1})
    assert run["status"] == "waiting_review"
    assert wf.calls == 1  # 第一次乱回（注入），后端把错误原因发回去重做，第二次真调假模型通过


def test_bad_json_twice_goes_to_human(wf):
    run = start(add_article(), fault_spec={"bad_json": 2})
    assert run["status"] == "failed" and run["current_node"] == "generate"
    assert "校验失败" in run["error"]
    assert not kinds(run, "generate", "retry")  # 结构错误不是临时故障，不自动重试
    run = runs.retry(run["run_id"])
    assert run["status"] == "waiting_review"


def test_empty_retrieval_is_flagged(wf):
    run = start(add_article(), fault_spec={"empty_retrieval": True})
    assert run["status"] == "waiting_review"
    assert run["state"]["style"]["examples"] == []
    assert any("风格样例" in a for a in run["state"]["attention"])


def test_faults_ignored_when_switch_off(wf, monkeypatch):
    monkeypatch.setenv("WORKFLOW_FAULTS", "off")
    run = start(add_article(), fault_spec={"llm_timeout": 5})
    assert run["status"] == "waiting_review" and run["faults"] == {}


def test_restart_marks_running_as_interrupted_and_retry_continues(wf):
    run = start(add_article())
    rid = run["run_id"]
    # 模拟：审核通过后正在跑的时候服务被杀掉
    dbmod.get_db().execute("UPDATE workflow_runs SET status = 'running' WHERE run_id = ?", (rid,))
    assert runs.recover_on_startup() == 1
    assert runs.get(rid)["status"] == "interrupted"
    run = runs.retry(rid)
    assert run["status"] == "waiting_review"  # 检查点停在人工审核，重试后照样等人


def test_generate_reuses_existing_draft_instead_of_paying_twice(wf):
    aid = add_article()
    run = start(aid)
    first_draft = run["draft_id"]
    runs.stop(run["run_id"])
    run2 = start(aid)
    assert run2["draft_id"] == first_draft and wf.calls == 1


# ------------------------------------------------------------------ 发布：防重复
@pytest.fixture()
def fake_wordpress(monkeypatch):
    sent = []

    def fake_publish(version, creds, mode):
        sent.append((version["title"], mode))
        return {"mode": mode, "remote_id": "77", "url": "https://bmi.example.my/?p=77"}

    monkeypatch.setattr(publish_router.PUBLISHERS["website"], "publish", fake_publish)
    monkeypatch.setattr(publish_router, "_with_creds", lambda key, fn, missing: fn({}))
    return sent


def test_publish_after_approval_retries_and_never_double_posts(wf, fake_wordpress):
    run = start(add_article(), publish_platform="website", publish_mode="draft",
                     fault_spec={"publish_fail": 1})
    run = runs.decide(run["run_id"], "approve")
    assert run["status"] == "published"
    assert len(fake_wordpress) == 1
    assert len(kinds(run, "publish", "retry")) == 1
    assert run["state"]["publish"]["remote_id"] == "77"

    # 同一篇草稿再走一次发布接口：直接返回上次结果，不再调 WordPress
    client = TestClient(M.app)
    r = client.post("/publish", json={"platform": "website", "mode": "draft", "draft_id": run["draft_id"],
                                      "version": {"title": "x", "body": "y"}})
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert len(fake_wordpress) == 1


def test_publish_failure_stops_and_retry_is_idempotent(wf, fake_wordpress):
    run = start(add_article(), publish_platform="website", publish_mode="draft",
                     fault_spec={"publish_fail": 3})
    run = runs.decide(run["run_id"], "approve")
    assert run["status"] == "failed" and run["current_node"] == "publish"
    assert fake_wordpress == []
    run = runs.retry(run["run_id"])
    assert run["status"] == "published" and len(fake_wordpress) == 1


# ------------------------------------------------------------------ 接口
def test_http_endpoints(wf):
    client = TestClient(M.app)
    aid = add_article()
    r = client.post("/workflow/runs", json={"article_id": aid, "output_language": "zh"})
    assert r.status_code == 200, r.text
    rid = r.json()["run_id"]
    assert r.json()["status"] == "waiting_review"
    assert client.post("/workflow/runs", json={"article_id": aid}).status_code == 409
    assert client.post(f"/workflow/runs/{rid}/decision", json={"decision": "maybe"}).status_code == 422
    assert client.post(f"/workflow/runs/{rid}/retry").status_code == 409
    r = client.post(f"/workflow/runs/{rid}/decision", json={"decision": "approve", "score": 5})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    listed = client.get("/workflow/runs").json()["runs"]
    assert listed[0]["run_id"] == rid
    assert client.get("/workflow/runs/nope").status_code == 404
    g = client.get("/workflow/graph").json()
    assert "human_review" in g["mermaid"] and g["nodes"]["generate"] == "改写"
    assert client.post("/workflow/runs", json={"article_id": aid, "publish_platform": "facebook"}).status_code == 422


# ------------------------------------------------------------------ 英文（BMI 默认）
EN_SOURCE = ("Penang furniture maker Lim Brothers opened 12 new stores in the third quarter, "
             "lifting revenue by 18% year on year. Management said it will keep expanding next year, "
             "focusing on Penang and Johor Bahru. Raw material costs rose 9%, cutting gross margin by 2 percentage points. "
             "Analysts said the pace of expansion must match cash flow. ") * 3
EN_GOOD = json.dumps({
    "suggested_title": "Penang furniture maker opens 12 stores in Q3",
    "fact_anchors": ["12 new stores", "revenue up 18%", "raw material costs up 9%"],
    "rewritten_text": EN_SOURCE, "omitted_facts": [],
    "editorial_review_notes": "Expansion plan is management's own statement.",
    "strict_self_check": {k: True for k in ARTICLE_STRICT_KEYS},
})


def test_english_rewrite_path(wf, monkeypatch):
    seen = {}

    class EnglishProvider(FakeProvider):
        def chat(self, messages, **kwargs):
            seen["system"] = messages[0]["content"]
            self.calls += 1
            return ChatResult(text=EN_GOOD, model="fake", provider="fake",
                              usage=__import__("app.llm.base", fromlist=["Usage"]).Usage(1000, 400, 1400))

    provider = EnglishProvider()
    monkeypatch.setattr(llm_call, "get_provider", lambda: provider)
    _seq[0] += 1
    art = Article(id=f"art-wf-en-{_seq[0]}", title="Lim Brothers expands", url="https://news.example.my/en",
                  source="test-feed", full_text=EN_SOURCE, chunks=[EN_SOURCE[:200]])
    state.store.add_candidates([art])
    state.store.save_article(art.id)
    run = runs.start(art.id)  # 默认英文
    assert run["options"]["output_language"] == "en"
    assert run["status"] == "waiting_review", run["error"]
    assert "English" in seen["system"] or "english" in seen["system"].lower()
    assert all(e["message_en"] for e in run["events"])
    assert run["state"]["attention_en"] and len(run["state"]["attention_en"]) == len(run["state"]["attention"])
    assert state.draft_store.get(run["draft_id"])["title"] == "Penang furniture maker opens 12 stores in Q3"


def test_metrics_and_stats(wf, monkeypatch):
    from app.llm.base import Usage

    class CountingProvider(FakeProvider):
        def chat(self, messages, **kwargs):
            self.calls += 1
            # 走真实 Provider 才会记用量；这里直接替它记一条，模拟一次成功的改写调用
            state.usage_store.record(type="rewrite", model="fake", ok=True, latency_ms=1500,
                                     usage={"prompt_tokens": 2000, "completion_tokens": 500,
                                            "prompt_cache_hit_tokens": 1000, "prompt_cache_miss_tokens": 1000})
            return ChatResult(text=GOOD, model="fake", provider="fake", usage=Usage(2000, 500, 2500))

    monkeypatch.setattr(llm_call, "get_provider", lambda: CountingProvider())
    run = start(add_article(), fault_spec={"llm_timeout": 1})
    m = run["metrics"]
    assert m["model_calls"] == 1 and m["rewrite_calls"] == 1 and m["auto_retries"] == 1
    assert m["tokens_in"] == 2000 and m["tokens_out"] == 500 and m["model_seconds"] == 1.5
    # 1000×0.30 + 1000×0.006 + 500×1.20，单位：美元 / 百万 Token
    assert m["cost_usd"] == round((1000 * 0.30 + 1000 * 0.006 + 500 * 1.20) / 1e6, 5)
    st = runs.stats()
    assert st["runs"] == 1 and st["waiting"] == 1 and st["first_pass_rate"] == 1.0 and st["auto_retries"] == 1
    body = TestClient(M.app).get("/workflow/stats").json()
    assert body["runs"] == 1 and body["price"]["currency"] == "USD"


def test_target_length_follows_source():
    """改写要保留每个事实，篇幅就得跟着原文走；固定 250–450 词会让 600 多词的原文必然校验失败。"""
    from app.agents.editorial_graph import _target_length
    assert _target_length({"full_text": "word " * 639}, "en") == "383-735 words"
    assert _target_length({"full_text": "word " * 100}, "en") == "120-250 words"
    assert _target_length({"full_text": "今年" * 300}, "zh") == "360-690 中文字符"
    assert _target_length({"full_text": "word " * 100}, "zh") == "auto"  # 英译中交给后端按体裁定


# ------------------------------------------------------------------ AI 腔检测 + 去 AI 腔（人话改写）
class ToneProvider(FakeProvider):
    """改写回 GOOD；人话改写管线的三步（翻译打散、顺句、去 AI 腔）按调用类型回能过校验的内容。"""

    def __init__(self, humanize_ok=True):
        super().__init__()
        self.humanize_ok = humanize_ok
        self.by_type = {}

    def chat(self, messages, usage_type="chat", **kwargs):
        from app.services.humanize import HUMANIZE_STRICT_KEYS
        self.calls += 1
        self.by_type[usage_type] = self.by_type.get(usage_type, 0) + 1
        if usage_type == "rewrite":
            return ChatResult(text=GOOD, model=self.model, provider=self.name)
        if usage_type == "translate":
            payload = json.loads(messages[1]["content"])
            return ChatResult(text=json.dumps({"translations": list(payload["sentences"])}, ensure_ascii=False),
                              model=self.model, provider=self.name)
        if usage_type == "polish":
            return ChatResult(text=json.dumps({"polished": SOURCE}, ensure_ascii=False), model=self.model, provider=self.name)
        if usage_type == "humanize":
            if not self.humanize_ok:
                return ChatResult(text="not json at all", model=self.model, provider=self.name)
            out = {"fact_anchors": ["新开 12 家门店", "营收同比增长 18%"],
                   "rewritten_text": SOURCE.replace("管理层表示", "公司管理层说"), "changes": [],
                   "editor_notes": "", "self_check": "ok", "strict_self_check": {k: True for k in HUMANIZE_STRICT_KEYS}}
            return ChatResult(text=json.dumps(out, ensure_ascii=False), model=self.model, provider=self.name)
        raise AssertionError(f"没预料到的调用类型 {usage_type}")


def test_low_ai_tone_skips_humanize(wf):
    run = start(add_article())
    tone = run["state"]["ai_tone"]
    assert tone["will_humanize"] is False and tone["threshold"] == 32 and "score" in tone
    assert kinds(run, "detect_ai_tone", "done") and not kinds(run, "humanize")
    assert "humanized" not in run["state"]


def test_always_humanize_then_reviewer_picks_humanized_version(wf, monkeypatch):
    provider = ToneProvider()
    monkeypatch.setattr(llm_call, "get_provider", lambda: provider)
    run = start(add_article(), humanize="always")
    assert run["status"] == "waiting_review", run["error"]
    hz = run["state"]["humanized"]
    assert hz["ok"] and hz["text"] and hz["score_before"] is not None and hz["score_after"] is not None
    assert provider.by_type.get("humanize") == 1 and provider.by_type.get("translate")
    assert run["pending"]["versions"] == ["model", "humanized"]
    assert any("两版" in a for a in run["state"]["attention"])
    run = runs.decide(run["run_id"], "approve", version="humanized", user="rita")
    assert run["status"] == "approved" and run["state"]["review"]["version"] == "humanized"
    draft = state.draft_store.get(run["draft_id"])
    assert draft["content"] == hz["text"] and draft["status"] == "approved"
    assert any(h.get("type") == "edit" for h in draft.get("revision_history") or [])


def test_auto_humanize_follows_threshold(wf, monkeypatch):
    monkeypatch.setenv("WORKFLOW_HUMANIZE_AT", "0")      # 0 分也算达到：一定会走去 AI 腔
    monkeypatch.setattr(llm_call, "get_provider", lambda: ToneProvider())
    run = start(add_article())
    assert run["state"]["ai_tone"]["will_humanize"] is True and run["state"]["humanized"]["ok"]


def test_humanize_failure_does_not_block_review(wf, monkeypatch):
    monkeypatch.setattr(llm_call, "get_provider", lambda: ToneProvider(humanize_ok=False))
    run = start(add_article(), humanize="always")
    assert run["status"] == "waiting_review"
    assert run["state"]["humanized"]["ok"] is False
    assert run["pending"]["versions"] == ["model"]
    with pytest.raises(runs.RunError):
        runs.decide(run["run_id"], "approve", version="humanized")
    run = runs.decide(run["run_id"], "approve")
    assert run["status"] == "approved" and run["state"]["review"]["version"] == "model"


def test_humanize_never(wf, monkeypatch):
    monkeypatch.setenv("WORKFLOW_HUMANIZE_AT", "0")
    run = start(add_article(), humanize="never")
    assert run["state"]["ai_tone"]["will_humanize"] is False and not kinds(run, "humanize")
