"""evaluation/ 评测工具（池子、标注服务、指标、run_eval、失败案例）的单测。

全部用 evaluation/tests/fixtures 里的合成玩具语料和合成玩具答案；不联网、不加载真实模型
（向量模型和重排模型用本地哈希向量 / 词重叠冒充），也不读写 evaluation/data/。
"""
import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[2] / "evaluation"
sys.path.insert(0, str(EVAL))

import evallib as E  # noqa: E402
import failure_cases as FC  # noqa: E402
import label_server as LS  # noqa: E402
import make_pools as MP  # noqa: E402
import metrics as M  # noqa: E402
import run_eval as RE  # noqa: E402

from app import embedding as emb  # noqa: E402
from app.retrieval.dense import Embedder  # noqa: E402
from app.retrieval.rerank import Reranker  # noqa: E402


# ----------------------------------------------------------------- 桩
class _FakeDenseModel:
    def embed(self, texts):
        return [emb._local_embed(t) for t in texts]


class _FakeCrossEncoder:
    def rerank(self, query, docs):
        q = set(emb._tokenize(query))
        return [float(len(q & set(emb._tokenize(d)))) - 3.0 for d in docs]


def _fake_models() -> E.Models:
    return E.Models(embedders={"fake": Embedder("synthetic-fake", _FakeDenseModel(), cache=None)},
                    rerankers={"fake-rr": Reranker("synthetic-fake-rr", _FakeCrossEncoder())})


@pytest.fixture(scope="module")
def synth():
    records = E.load_corpus(E.SYNTH_CORPUS)
    queries = json.loads(E.SYNTH_QUERIES.read_text(encoding="utf-8"))
    labels = json.loads(E.SYNTH_LABELS.read_text(encoding="utf-8"))
    return records, queries, labels


@pytest.fixture(scope="module")
def pools(synth):
    records, queries, _ = synth
    return MP.build_pools(records, queries, _fake_models(), synthetic=True, **MP._synthetic_sizes())


# ----------------------------------------------------------------- 指标
def test_prf_and_sweep():
    r = M.prf_at([0.9, 0.8, 0.3, 0.1], [True, False, True, False], 0.5)
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (1, 1, 1, 1)
    assert r["precision"] == r["recall"] == r["f1"] == 0.5
    best = M.threshold_sweep([0.9, 0.8, 0.3, 0.1], [True, True, False, False])
    assert best["threshold"] == 0.8 and best["f1"] == 1.0
    assert M.prf_at([0.2], [True], 0.5)["f1"] == 0.0


def test_average_precision_and_ties():
    assert M.average_precision([0.9, 0.1], [True, False]) == 1.0
    assert M.average_precision([0.9, 0.8], [False, True]) == 0.5
    # 同分不吃排序顺序的便宜
    assert M.average_precision([0.5, 0.5], [True, False]) == 0.5
    assert M.average_precision([0.5], [False]) == 0.0


def test_ranking_metrics():
    assert M.recall_at_k(["a", "b", "c"], {"a", "c"}, 2) == 0.5
    assert M.precision_at_k(["a", "b", "c"], {"a", "c"}, 2) == 0.5
    assert M.mrr(["x", "a"], {"a"}) == 0.5
    assert M.mrr(["x"], {"a"}) == 0.0
    assert M.ndcg_at_k(["x", "a"], {"a"}, 2) == pytest.approx(0.6309, abs=1e-4)
    assert M.ndcg_at_k(["a", "x"], {"a"}, 2) == 1.0
    assert M.recall_at_k(["a"], set(), 1) is None and M.mrr(["a"], set()) is None
    assert M.judged_at_k(["a", "b"], {"a"}, 10) == 0.5
    assert M.mean([None, 1.0, 0.0]) == 0.5


def test_unsure_dropped_and_counted():
    kept, n = M.drop_unsure([("p1", "same"), ("p2", "unsure"), ("p3", "different")])
    assert n == 1 and [k[0] for k in kept] == ["p1", "p3"]


def test_bootstrap_deterministic():
    data = [0.0, 1.0, 1.0, 0.0, 1.0]
    a = M.bootstrap_ci(data, lambda s: sum(s) / len(s), n=200, seed=3)
    b = M.bootstrap_ci(data, lambda s: sum(s) / len(s), n=200, seed=3)
    assert a == b and a[0] <= 0.6 <= a[1]
    assert M.bootstrap_ci([1.0, 1.0], lambda s: sum(s) / len(s), n=50) == (1.0, 1.0)
    assert M.mean_ci([]) == {"mean": None, "ci95": [None, None], "n": 0}


# ----------------------------------------------------------------- 池子
def test_pool_methods_cover_every_family():
    names = [m.name for m in E.pool_methods(_fake_models())]
    assert names == ["hash", "bm25", "dense:fake", "hybrid:fake", "hybrid:fake+rerank:fake-rr"]
    assert E.Method.parse("hybrid:fake+rerank:fake-rr") == E.Method("hybrid", "fake", "fake-rr")


def test_pools_structure_and_no_answers(pools, synth):
    records = synth[0]
    ids = {r["id"] for r in records}
    dup = pools["tasks"]["dup"]["items"]
    assert dup and len({it["id"] for it in dup}) == len(dup)
    for it in dup:
        assert it["a"] != it["b"] and it["a"] in ids and it["b"] in ids
        assert it["id"] == E.pair_id(it["a"], it["b"])
        assert it["stratum"] in ("pooled", "random")
    assert any("@跨语种" in s for s in pools["tasks"]["dup"]["streams"])
    for task, cap in (("topic", 5), ("style", 4 + 1)):
        for q in pools["tasks"][task]["queries"]:
            assert 0 < len(q["items"]) <= cap
            assert all(it["id"] == E.item_id(q["id"], it["doc"]) for it in q["items"])
            if task == "style":
                assert all(it["doc"] != q["doc"] for it in q["items"])
    # 池子里不能有任何答案
    text = json.dumps(pools, ensure_ascii=False)
    for answers in E.LABELS.values():
        for a in answers:
            assert f'"{a}"' not in text
    assert set(pools["estimate"]["counts"]) == {"dup", "topic", "style"}


def test_pools_deterministic(synth, pools):
    records, queries, _ = synth
    again = MP.build_pools(records, queries, _fake_models(), synthetic=True, **MP._synthetic_sizes())
    for key in ("tasks", "docs", "methods", "estimate"):
        assert again[key] == pools[key]


def test_round_robin_is_fair():
    streams = {"a": [1, 2, 3], "b": [1, 4, 5], "c": [6]}
    assert MP._round_robin(streams, 4) == [1, 4, 6, 2]


# ----------------------------------------------------------------- 标注服务
@pytest.fixture
def server(tmp_path, pools):
    pools_path = tmp_path / "pools.json"
    E.write_json_atomic(pools_path, pools)
    labels_path = tmp_path / "labels.json"
    httpd, store = LS.serve(0, pools_path, labels_path)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd.server_address[1], labels_path, pools
    httpd.shutdown()
    httpd.server_close()


def _req(port, method, path, body=None, ctype="application/json", host=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode() if not isinstance(body, bytes) else body
        headers["Content-Type"] = ctype
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    payload = r.read()
    conn.close()
    return r.status, payload


def test_label_server_hides_methods_and_never_prefills(server):
    port, labels_path, pools = server
    status, html = _req(port, "GET", "/")
    assert status == 200 and "是同一件事" in html.decode("utf-8")
    status, body = _req(port, "GET", "/api/data")
    data = json.loads(body)
    assert status == 200 and data["ready"] and data["synthetic"] is True
    assert "proposed_by" not in body.decode("utf-8") and "stratum" not in body.decode("utf-8")
    assert data["labels"] == {"dup": {}, "topic": {}, "style": {}}
    assert _req(port, "GET", "/favicon.ico")[0] == 204   # 浏览器自动来要图标：不报 404
    assert not labels_path.exists()   # 没人点之前不建文件


def test_label_server_saves_each_click(server):
    port, labels_path, pools = server
    pid = pools["tasks"]["dup"]["items"][0]["id"]
    status, body = _req(port, "POST", "/api/label", {"task": "dup", "id": pid, "label": "unsure", "seconds": 4.2})
    assert status == 200 and json.loads(body)["done"]["dup"] == 1
    saved = json.loads(labels_path.read_text(encoding="utf-8"))
    assert saved["labels"]["dup"] == {pid: {"label": "unsure", "at": saved["labels"]["dup"][pid]["at"], "seconds": 4.2}}
    assert saved["labels"]["topic"] == {} and saved["labels"]["style"] == {}
    # 改答案、清掉
    _req(port, "POST", "/api/label", {"task": "dup", "id": pid, "label": "different"})
    assert json.loads(labels_path.read_text())["labels"]["dup"][pid]["label"] == "different"
    _req(port, "POST", "/api/label", {"task": "dup", "id": pid, "label": None})
    assert json.loads(labels_path.read_text())["labels"]["dup"] == {}
    assert not list(labels_path.parent.glob("labels.json.tmp-*"))


@pytest.mark.parametrize("body,ctype,host,code", [
    ({"task": "dup", "id": "dup|x|y", "label": "same"}, "application/json", None, 400),       # 不在池子里
    ({"task": "topic", "id": "?", "label": "same"}, "application/json", None, 400),
    ({"task": "nope", "id": "x", "label": "same"}, "application/json", None, 400),
    (b"task=dup", "application/x-www-form-urlencoded", None, 415),                         # 跨站表单
    ({"task": "dup"}, "application/json", "evil.example:8765", 403),                       # DNS rebinding
])
def test_label_server_rejects_bad_requests(server, body, ctype, host, code):
    port, labels_path, _ = server
    status, _ = _req(port, "POST", "/api/label", body, ctype=ctype, host=host)
    assert status == code
    assert not labels_path.exists()


def test_label_server_rejects_wrong_answer_for_task(server):
    port, labels_path, pools = server
    iid = pools["tasks"]["topic"]["queries"][0]["items"][0]["id"]
    assert _req(port, "POST", "/api/label", {"task": "topic", "id": iid, "label": "same"})[0] == 400
    assert _req(port, "POST", "/api/label", {"task": "topic", "id": iid, "label": "relevant"})[0] == 200


# ----------------------------------------------------------------- 闸门 / run_eval / 失败案例
def test_readiness_refuses_without_labels(pools):
    r = E.readiness(pools, {"labels": {}})
    assert not r.ok and "标注还不够" in r.message and "至少要 40 对" in r.message


def test_run_eval_refuses_real_mode_without_labels(tmp_path, pools, monkeypatch, capsys):
    monkeypatch.setattr(E, "configure_env", lambda *a, **k: None)
    real = dict(pools, synthetic=False)
    E.write_json_atomic(tmp_path / "pools.json", real)
    loaded = []
    monkeypatch.setattr(E, "load_models", lambda *a, **k: loaded.append(1) or _fake_models())
    code = RE.main(["--pools", str(tmp_path / "pools.json"), "--labels", str(tmp_path / "labels.json"),
                    "--corpus", str(E.SYNTH_CORPUS), "--out-dir", str(tmp_path / "out")])
    assert code == 2 and not loaded and not (tmp_path / "out").exists()
    assert "标注还不够" in capsys.readouterr().err
    assert not (tmp_path / "labels.json").exists()
    # 失败案例也拒绝
    assert FC.main(["--pools", str(tmp_path / "pools.json"), "--labels", str(tmp_path / "labels.json"),
                    "--corpus", str(E.SYNTH_CORPUS)]) == 2


def test_run_eval_synthetic_only_writes_under_results_synthetic(tmp_path, capsys):
    """合成演练的数字不能落到会被提交的地方（evaluation/results/experiments_*.md 是可提交的）。"""
    for out in (E.RESULTS_DIR, tmp_path / "elsewhere"):
        assert RE.main(["--synthetic", "--out-dir", str(out), "--no-dense"]) == 2
        assert "只能写进" in capsys.readouterr().err
    assert not (tmp_path / "elsewhere").exists()


def test_synthetic_pipeline_end_to_end(synth, pools):
    records, _, labels = synth
    ready = E.readiness(pools, labels, min_dup=6, min_topic=2, min_style=1, done_share=0.0)
    assert ready.ok and ready.dup_unsure == 1
    models = _fake_models()
    res = RE.evaluate(records, pools, labels, models, synthetic=True, chunkings=["whole", "fixed"],
                      bootstrap_n=50, ready=ready, min_style=1)
    names = [c["name"] for c in res["topic"]["configs"]]
    assert "hybrid:fake+rerank:fake-rr · fixed · mean_top2" in names
    assert {r["method"] for r in res["dup"]["methods"]} >= {"hash", "bm25", "title", "dense:fake",
                                                             "hybrid:fake", "rerank:fake-rr"}
    assert res["dup"]["n_unsure"] == 1 and res["dup"]["n_pairs"] == 13
    assert res["style"]["configs"] and res["dup"]["production_rule"]
    row = res["topic"]["configs"][0]
    assert row["latency_ms"]["p50"] is not None and 0 <= row["metrics"]["ndcg@10"]["mean"] <= 1
    md = RE.to_markdown(res)
    assert md.startswith(f"> **{E.SYNTH_BANNER}**")
    assert all(r["text"][:40] not in md for r in records)     # 表里没有正文
    by_id = {r["id"]: r for r in records}
    method, th, cases = FC.dup_cases(res, by_id, None)
    assert method == res["dup"]["methods"][0]["method"]
    meta = {q["id"]: q for q in pools["tasks"]["topic"]["queries"]}
    config, topic_cases = FC.ranking_cases("topic", res, labels, by_id, meta, None, 5)
    assert config == res["topic"]["configs"][0]["name"]
    # 按合成标注和排名独立算一遍：漏召 = 标了相关但不在前 5；误召 = 前 5 里标了不相关
    judged = E.task_labels(labels, "topic")
    expected = set()
    for qid, pq in res["topic"]["configs"][0]["per_query"].items():
        top = pq["ranking"][:5]
        for iid, value in judged.items():
            q, d = E.split_item_id(iid)
            if q != qid:
                continue
            if value == "relevant" and d not in top:
                expected.add((qid, d, "漏召"))
            if value == "not_relevant" and d in top:
                expected.add((qid, d, "误召"))
    got = {(c["query"], c["doc"]["id"], c["kind"][:2]) for c in topic_cases}
    assert got == expected and expected
    assert all(set(c["cats"]) <= set(FC.CATEGORIES) for c in topic_cases)
    text, summary = FC.to_markdown(res, (method, th, cases), None, None, 5)
    assert "SYNTHETIC" in text


def test_failure_categories(synth):
    by_id = {r["id"]: r for r in synth[0]}
    assert FC.boilerplate_ratio(by_id["syn-14"]["text"]) >= 0.4
    assert "boilerplate_heavy" in FC.categorize_pair(by_id["syn-13"], by_id["syn-14"], True)
    assert "short_text" in FC.categorize_pair(by_id["syn-13"], by_id["syn-14"], True)
    assert "cross_language" in FC.categorize_pair(by_id["syn-01"], by_id["syn-03"], True)
    assert "headline_rewrite" in FC.categorize_pair(by_id["syn-01"], by_id["syn-02"], True)
    assert "same_company_different_event" in FC.categorize_pair(by_id["syn-05"], by_id["syn-06"], False)
    assert "cross_language" in FC.categorize_query("zh", by_id["syn-12"])
    assert "cross_language" not in FC.categorize_query("en", by_id["syn-12"])
