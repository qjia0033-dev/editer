"""检索层测试（离线、不下载模型）：BM25、RRF、过滤、分块聚合、hash 模式和旧排序完全一致、
检索日志、入库语义去重、稠密检索退回哈希、重排。

    cd backend && .venv/bin/python -m pytest tests/test_retrieval.py -q

语料全部是合成的玩具数据（tests/fixtures/synthetic_retrieval_corpus.json 和下面随机拼的假词），
不是真实文章，也不是评测标注。稠密模型 / 重排模型一律用桩，测试里绝不加载真模型。
"""
import json
import os
import random

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import embedding as emb
from app import main as M, state
from app.logging_setup import request_id_var
from app.matcher import match
from app.models import Article
from app.retrieval import Doc, Filters, Hit, aggregate, chunk
from app.retrieval import dedup as dedup_mod
from app.retrieval import dense as dense_mod
from app.retrieval import engine as engine_mod
from app.retrieval import log as rlog
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.dedup import flag_duplicates, title_similarity
from app.retrieval.hash import HashRetriever
from app.retrieval.hybrid import HybridRetriever, rrf_fuse
from app.retrieval.rerank import Reranker
from app.style_store import StyleVectorStore
from app.vectordb import LocalVectorStore

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                       "synthetic_retrieval_corpus.json")


# ----------------------------------------------------------------- 公共
@pytest.fixture(autouse=True)
def _retrieval_env(tmp_path, monkeypatch):
    """每个测试各用一份检索日志；默认 hash 模式、不重排。"""
    monkeypatch.setenv("RETRIEVAL_LOG_PATH", str(tmp_path / "retrieval_log.jsonl"))
    monkeypatch.setenv("EMBED_CACHE_PATH", str(tmp_path / "embed_cache.sqlite3"))
    monkeypatch.setenv("RETRIEVAL_MODE", "hash")
    monkeypatch.setenv("RERANK", "off")
    dense_mod.reset_embedders()
    dedup_mod.reset_cache()
    yield
    dense_mod.reset_embedders()
    dedup_mod.reset_cache()


def _log_lines(tmp_path):
    path = tmp_path / "retrieval_log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _synthetic_articles() -> list[dict]:
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)["articles"]


def _article(a: dict) -> Article:
    return Article(id=a["id"], title=a["title"], url=f"https://example.invalid/{a['id']}",
                   source=a["source"], published_at=a["published_at"], summary=a["summary"],
                   full_text=" ".join(a["chunks"]), chunks=list(a["chunks"]))


def _docs() -> list[Doc]:
    from app.retrieval.base import detect_language
    docs = []
    for a in _synthetic_articles():
        meta = {"source": a["source"], "published_at": a["published_at"], "title": a["title"],
                "language": detect_language(a["title"] + " " + a["summary"])}
        for i, text in enumerate(a["chunks"]):
            docs.append(Doc(id=f"{a['id']}::{i}", text=text, doc_id=a["id"], meta=meta))
    return docs


_WORDS = ["alpha", "beta", "gamma", "delta", "omega", "sigma", "kappa", "lambda",
          "数据", "市场", "价格", "政策", "增长", "风险"]


def _random_articles(n: int, seed: int = 7) -> list[Article]:
    """随机拼的假词文章：故意放进重复块（同分）和空块，考验同分次序。"""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        chunks = []
        for _ in range(rng.randint(1, 4)):
            chunks.append(" ".join(rng.choice(_WORDS) for _ in range(rng.randint(3, 12))))
        if i % 5 == 0:
            chunks.append("alpha beta gamma")      # 好几篇共用的块：分数完全相同
        if i % 7 == 0:
            chunks.append("!!!")                    # 零向量块
        out.append(Article(id=f"syn-rand-{i:03d}", title=f"synthetic {i}", url=f"https://example.invalid/r{i}",
                           source=rng.choice(["SynA", "SynB", "SynC"]), published_at=f"2026-0{1 + i % 9}-01",
                           summary="synthetic", full_text=" ".join(chunks), chunks=chunks))
    return out


# 旧实现原样搬过来（改造前的 LocalVectorStore.search / StyleVectorStore.search），做对照
def _old_store_search(store, query_text, top_n):
    qv = emb.embed_texts([query_text])[0]
    best = {}
    for c in store.candidates.values():
        score = emb.cosine(qv, np.array(c["vector"], dtype=np.float32))
        aid = c["article_id"]
        if aid not in best or score > best[aid]["score"]:
            best[aid] = {"article_id": aid, "score": score, "snippet": c["text"][:200]}
    ranked = sorted(best.values(), key=lambda x: x["score"], reverse=True)
    return ranked[:top_n]


def _old_style_search(store, query_text, top_k=3, library=None):
    if not store.chunks:
        return []
    query_vec = emb.embed_texts([query_text])[0]
    best = {}
    for ch in store.chunks.values():
        article_id = ch["article_id"]
        doc = store.documents.get(article_id, {})
        if library and (doc.get("source") or "") != library:
            continue
        score = emb.cosine(query_vec, np.array(ch["vector"], dtype=np.float32))
        if article_id not in best or score > best[article_id]["score"]:
            best[article_id] = {"article_id": article_id, "title": doc.get("title", ""),
                                "url": doc.get("url", ""), "source": doc.get("source", ""),
                                "score": round(score, 4), "snippet": ch["text"][:900]}
    ranked = sorted(best.values(), key=lambda item: item["score"], reverse=True)
    return ranked[:top_k]


QUERIES = ["alpha beta", "数据 价格", "gamma", "", "omega 风险 kappa", "solar panel", "新能源汽车", "zzz"]


@pytest.fixture
def article_store(tmp_path):
    store = LocalVectorStore(str(tmp_path / "store.json"))
    rand = _random_articles(40)
    store.add_candidates([_article(a) for a in _synthetic_articles()] + rand[:30])
    # 同一篇重新入库且块变多：新增的块排到最后（索引里不连续），考验同分次序
    grown = rand[3]
    grown.chunks = grown.chunks + ["delta sigma 价格", "alpha beta gamma"]
    store.add_candidates([grown] + rand[30:])
    return store


@pytest.fixture
def style_store(tmp_path):
    store = StyleVectorStore(str(tmp_path / "style.json"))
    store.add_articles([_article(a) for a in _synthetic_articles()] + _random_articles(25, seed=3))
    return store


# ----------------------------------------------------------------- BM25
def test_bm25_ranks_synthetic_corpus():
    r = BM25Retriever()
    r.index(_docs())
    top = r.search("solar panel", 3)
    assert top[0].doc_id == "syn-solar" and top[0].id == "syn-solar::0"
    assert top[0].score == pytest.approx(1.0)                 # 归一化：最高的是 1
    assert top[0].components["bm25"] > 0 and top[0].components["dense"] is None
    assert r.search("新能源汽车", 1)[0].doc_id == "syn-ev-zh"
    assert r.search("minyak sawit", 1)[0].doc_id == "syn-ms"
    assert r.search("interest rates inflation", 1)[0].doc_id == "syn-rates"
    assert r.search("zzz qqq", 5) == []                         # 一个词都不命中：没有结果


def test_bm25_rare_term_outweighs_common_term():
    docs = [Doc(id="a", text="market market market update"), Doc(id="b", text="market zebra"),
            Doc(id="c", text="market news"), Doc(id="d", text="market report")]
    r = BM25Retriever()
    r.index(docs)
    assert r.idf["zebra"] > r.idf["market"]
    assert r.search("market zebra", 1)[0].id == "b"


def test_bm25_tokenizer_matches_embedding_tokenizer():
    from app.retrieval.bm25 import tokenize
    assert tokenize("Solar 新能源车 2026") == emb._tokenize("Solar 新能源车 2026")
    assert tokenize("新能源车") == ["新能", "能源", "源车"]


# ----------------------------------------------------------------- RRF / 混合
def test_rrf_math():
    a, b, c = Hit("a", 0.9), Hit("b", 0.5), Hit("c", 0.8)
    scores = rrf_fuse([[a, b], [c, a]], k=60)
    assert scores["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert scores["b"] == pytest.approx(1 / 62)
    assert scores["c"] == pytest.approx(1 / 61)
    assert rrf_fuse([[a]], k=1)["a"] == pytest.approx(0.5)


class _ListRetriever:
    """按给定次序返回命中的桩。"""

    def __init__(self, name, ranking, key):
        self.name = name
        self.ranking = ranking
        self.key = key

    def index(self, docs):
        self.pos = {d.id: i for i, d in enumerate(docs)}

    def search(self, query, k, filters=None):
        hits = []
        for cid, s in self.ranking:
            comps = {"bm25": None, "dense": None, "hash": None, "rerank": None}
            comps[self.key] = s
            hits.append(Hit(cid, s, comps, pos=self.pos[cid]))
        return hits


def test_hybrid_rrf_and_weighted():
    docs = [Doc(id=x, text=x) for x in ("a", "b", "c")]
    kw = _ListRetriever("bm25", [("a", 1.0), ("b", 0.5)], "bm25")
    vec = _ListRetriever("dense", [("c", 0.8), ("a", 0.6)], "dense")
    h = HybridRetriever(kw, vec, fusion="rrf", rrf_k=60)
    h.index(docs)
    hits = h.search("q", None)
    assert [x.id for x in hits] == ["a", "c", "b"]
    assert hits[0].components["fusion"] == pytest.approx(1 / 61 + 1 / 62)
    assert hits[0].score == pytest.approx((1 / 61 + 1 / 62) / (2 / 61))   # 换算到 0-1
    assert hits[0].components["bm25"] == 1.0 and hits[0].components["dense"] == 0.6

    w = HybridRetriever(kw, vec, fusion="weighted", dense_weight=0.5)
    w.index(docs)
    by_id = {x.id: x.score for x in w.search("q", None)}
    # min-max：bm25 a=1 b=0；dense c=1 a=0
    assert by_id == pytest.approx({"a": 0.5, "b": 0.0, "c": 0.5})


# ----------------------------------------------------------------- 过滤
def test_filters_source_language_date():
    r = BM25Retriever()
    r.index(_docs())
    q = "prices interest solar panel 新能源汽车 minyak"
    assert {h.doc_id for h in r.search(q, None, Filters(source="SynWire"))} == {"syn-solar", "syn-rates"}
    assert {h.doc_id for h in r.search(q, None, Filters(language="zh"))} == {"syn-ev-zh"}
    dated = r.search(q, None, Filters(date_from="2026-03-01", date_to="2026-03-31"))
    assert {h.doc_id for h in dated} == {"syn-rates", "syn-coffee"}
    assert not Filters(date_from="2026-01-01").allows({"source": "x"})      # 没日期不放进来
    assert Filters().empty() and Filters().to_log() is None
    h = HashRetriever()
    h.index(_docs())
    assert {x.doc_id for x in h.search("anything", None, Filters(source=["SynMarkets", "SynMelayu"]))} \
        == {"syn-coffee", "syn-ms"}


# ----------------------------------------------------------------- 分块 + 聚合
def test_chunk_strategies():
    from app.fetch import _chunk
    text = "".join(f"第{i}句话在这里。" for i in range(400))
    assert chunk(text, "fixed", size=800, overlap=100) == _chunk(text, 800, 100)
    assert chunk("  a  b ", "whole") == ["a b"]
    five = "One. Two. Three. Four. Five."
    assert chunk(five, "sentence_window", window=3, stride=2) == ["One. Two. Three.", "Three. Four. Five."]
    with pytest.raises(ValueError):
        chunk("x", "nope")


def test_aggregate_max_and_mean_top2():
    hits = [Hit("A::0", 0.5, doc_id="A", pos=0), Hit("A::1", 0.9, doc_id="A", pos=1),
            Hit("B::0", 0.9, doc_id="B", pos=2), Hit("C::0", 0.2, doc_id="C", pos=3),
            Hit("C::1", 0.1, doc_id="C", pos=4), Hit("C::2", 0.3, doc_id="C", pos=5)]
    by_max = aggregate(hits, "max")
    assert [(d.doc_id, d.chunk_id) for d in by_max] == [("A", "A::1"), ("B", "B::0"), ("C", "C::2")]
    by_mean = aggregate(hits, "mean_top2")
    assert [d.doc_id for d in by_mean] == ["B", "A", "C"]
    assert by_mean[1].score == pytest.approx(0.7) and by_mean[2].score == pytest.approx(0.25)
    # 风格库旧实现的细节：存 round(分,4)，但拿原始分去比
    quirk = aggregate([Hit("X::0", 0.12341, doc_id="X", pos=0), Hit("X::1", 0.12344, doc_id="X", pos=1)],
                      "max", score_round=4)
    assert quirk[0].chunk_id == "X::1" and quirk[0].score == 0.1234


# ----------------------------------------------------------------- hash 模式 = 旧排序
def test_hash_mode_matches_old_article_ranking(article_store):
    for q in QUERIES:
        for top_n in (1, 5, 75, 500):
            assert article_store.search(q, top_n) == _old_store_search(article_store, q, top_n), (q, top_n)


def test_hash_mode_matches_old_match_output(article_store):
    class OldStore:
        """改造前的 store：只有旧 search，没有 retrieve。"""

        def __init__(self, inner):
            self.inner = inner

        def search(self, q, n):
            return _old_store_search(self.inner, q, n)

        def get_article(self, aid):
            return self.inner.get_article(aid)

        def is_seen(self, aid):
            return self.inner.is_seen(aid)

    for kws in (["alpha", "beta"], ["数据"], ["solar", "panel"], ["gamma"], ["omega", "风险"]):
        for min_score in (None, 0.0, -1.0):
            new = [c.to_dict() for c in match(article_store, kws, 25, min_score)]
            old = [c.to_dict() for c in match(OldStore(article_store), kws, 25, min_score)]
            assert new == old, kws


def test_hash_mode_matches_old_style_ranking(style_store):
    for q in QUERIES:
        for lib in (None, "SynWire", "SynA", "nope"):
            for k in (1, 3, 5, 100):
                assert style_store.search(q, k, library=lib) == _old_style_search(style_store, q, k, lib), \
                    (q, lib, k)


def test_index_follows_store_changes(article_store, monkeypatch):
    monkeypatch.setenv("RETRIEVAL_MODE", "bm25")
    assert all(h["article_id"] != "syn-new" for h in article_store.search("quokka", 5))
    article_store.add_candidates([Article(id="syn-new", title="synthetic quokka", url="u", source="SynA",
                                          chunks=["quokka quokka sighting"])])
    assert article_store.search("quokka", 5)[0]["article_id"] == "syn-new"


# ----------------------------------------------------------------- 检索日志
def test_retrieval_log_line_shape_and_request_id(article_store, tmp_path):
    token = request_id_var.set("req-test-0001")
    try:
        final = match(article_store, ["alpha", "beta"], 3, 0.0, endpoint="/search")
        article_store.search("x" * 1200, 80)
    finally:
        request_id_var.reset(token)
    lines = _log_lines(tmp_path)
    assert len(lines) == 2
    first = lines[0]
    assert set(first) == {"ts", "request_id", "endpoint", "corpus", "mode", "effective_mode", "degraded",
                          "rerank", "query", "filters", "k", "candidates", "final", "extra"}
    assert first["request_id"] == "req-test-0001"
    assert first["endpoint"] == "/search" and first["corpus"] == "articles"
    assert first["mode"] == "hash" and first["effective_mode"] == "hash" and first["degraded"] is False
    assert first["query"] == "alpha beta" and first["k"] == 9 and first["filters"] is None
    assert first["final"] == [c.article.id for c in final]
    cand = first["candidates"][0]
    assert set(cand) == {"id", "chunk", "score", "components"}
    assert set(cand["components"]) == {"bm25", "dense", "hash", "rerank", "fusion"}
    assert cand["components"]["hash"] == cand["score"]
    assert first["extra"]["min_score"] == 0.0
    second = lines[1]
    assert len(second["query"]) == 500                       # query 截断
    n_docs = len({c["article_id"] for c in article_store.candidates.values()})
    assert second["endpoint"] == "store.search" and second["k"] == 80
    assert len(second["candidates"]) == min(50, n_docs) and len(second["final"]) == min(80, n_docs)
    rlog.write({"endpoint": "t", "query": "q", "final": [],
                "candidates": [{"id": str(i), "score": 0, "components": {}} for i in range(80)]})
    assert len(_log_lines(tmp_path)[-1]["candidates"]) == 50   # 候选只记前 50


def test_retrieval_log_via_http_and_style(article_store, style_store, tmp_path, monkeypatch):
    monkeypatch.setattr(state, "store", article_store)
    monkeypatch.setattr(state, "style_store", style_store)
    client = TestClient(M.app)
    r = client.post("/search", json={"keywords": ["alpha", "gamma"], "top_n": 5, "min_score": 0.0},
                    headers={"X-Request-ID": "req-http-search-01"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"count", "candidates"}
    assert body["candidates"] and "possible_duplicate_of" in body["candidates"][0]
    r = client.post("/brand-voices/test", json={"text": "Rooftop solar panel subsidy", "voice_id": "SynWire"},
                    headers={"X-Request-ID": "req-http-voice-01"})
    assert r.status_code == 200
    assert r.json()["matched_examples"][0]["title"].startswith("Synthetic: rooftop solar")
    lines = _log_lines(tmp_path)
    assert [(x["endpoint"], x["request_id"], x["corpus"]) for x in lines] == [
        ("/search", "req-http-search-01", "articles"),
        ("/brand-voices/test", "req-http-voice-01", "style")]
    assert lines[1]["filters"] == {"source": "SynWire"}


def test_retrieval_log_rotates_and_can_be_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("RETRIEVAL_LOG_MAX_BYTES", str(64 * 1024))
    big = [{"id": f"d{i}", "score": 0.1, "components": {}} for i in range(50)]
    for _ in range(60):
        rlog.write({"endpoint": "t", "query": "q", "candidates": big, "final": []})
    path = tmp_path / "retrieval_log.jsonl"
    assert (tmp_path / "retrieval_log.jsonl.1").exists()
    assert path.stat().st_size <= 64 * 1024
    monkeypatch.setenv("RETRIEVAL_LOG", "off")
    size = path.stat().st_size
    rlog.write({"endpoint": "t", "query": "q", "candidates": [], "final": []})
    assert path.stat().st_size == size


def test_retrieval_log_redacts_secrets(tmp_path):
    rlog.write({"endpoint": "t", "query": "api_key=sk-abcdefghijklmnopqrstuvwx hello", "candidates": [],
                "final": []})
    line = _log_lines(tmp_path)[-1]
    assert "sk-abcdefghijklmnopqrstuvwx" not in line["query"]


# ----------------------------------------------------------------- 稠密检索：桩 / 退回哈希
class _StubModel:
    """稠密模型的桩：用本地哈希向量冒充，记下被调用了几次。"""

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        texts = list(texts)
        self.calls += len(texts)
        return [emb._local_embed(t) for t in texts]


def test_dense_degrades_to_hash_when_fastembed_missing(article_store, tmp_path, monkeypatch):
    def no_fastembed():
        raise ImportError("fastembed not installed (simulated)")
    monkeypatch.setattr(dense_mod, "_load_fastembed", no_fastembed)
    r = dense_mod.DenseRetriever()
    assert r.degraded and r.name == "hash"
    docs = _docs()
    r.index(docs)
    base = HashRetriever()
    base.index(docs)
    assert [(h.id, h.score) for h in r.search("solar panel", None)] == \
        [(h.id, h.score) for h in base.search("solar panel", None)]

    monkeypatch.setenv("RETRIEVAL_MODE", "dense")
    for q in ("alpha beta", "数据"):
        assert article_store.search(q, 10) == _old_store_search(article_store, q, 10)
    line = _log_lines(tmp_path)[-1]
    assert line["mode"] == "dense" and line["effective_mode"] == "hash" and line["degraded"] is True


def test_dense_without_downloaded_model_degrades_offline(tmp_path, monkeypatch):
    """真走 fastembed 的加载路径，但只许用本机文件：模型不在就退回哈希，且不联网（conftest 会拦）。"""
    pytest.importorskip("fastembed")
    monkeypatch.setenv("EMBED_LOCAL_ONLY", "1")
    monkeypatch.setenv("EMBED_MODEL_DIR", str(tmp_path / "empty-models"))
    assert dense_mod.get_embedder() is None
    assert dense_mod.DenseRetriever().degraded


def test_dense_embedder_cache_and_search(tmp_path):
    model = _StubModel()
    cache = dense_mod.VectorCache(str(tmp_path / "cache.sqlite3"))
    e = dense_mod.Embedder("stub-model", model, cache)
    r = dense_mod.DenseRetriever(embedder=e)
    assert not r.degraded and r.name == "dense"
    docs = _docs()
    r.index(docs)
    n_docs = model.calls
    assert n_docs == len(docs)
    hits = r.search("solar panel subsidy", 2)
    assert hits[0].doc_id == "syn-solar" and hits[0].components["dense"] == pytest.approx(hits[0].score)
    # 第二次建索引全部命中缓存；换一个 Embedder 实例（同一个缓存文件）也一样
    r.index(docs)
    dense_mod.DenseRetriever(embedder=dense_mod.Embedder("stub-model", model, cache)).index(docs)
    assert model.calls == n_docs + 1                         # 只多了那一次 query
    # 换模型名就不复用（缓存键里有模型名）
    dense_mod.Embedder("other-model", model, cache).embed_passages(["Rooftop solar"])
    assert model.calls == n_docs + 2


def test_e5_prefixes():
    model = _StubModel()
    e = dense_mod.Embedder("intfloat/multilingual-e5-small", model, None)
    seen = []
    model.embed = lambda texts: [seen.extend(texts) or emb._local_embed(t) for t in texts]
    e.embed_query("hello")
    e.embed_passages(["world"])
    assert seen == ["query: hello", "passage: world"]


def test_hybrid_mode_through_store(article_store, tmp_path, monkeypatch):
    stub = dense_mod.Embedder("stub-model", _StubModel(), None)
    monkeypatch.setattr(dense_mod, "get_embedder", lambda *a, **kw: stub)
    monkeypatch.setenv("RETRIEVAL_MODE", "hybrid")
    out = article_store.search("solar panel", 3)
    assert out[0]["article_id"] == "syn-solar"
    line = _log_lines(tmp_path)[-1]
    assert line["mode"] == "hybrid" and line["effective_mode"] == "hybrid"
    comps = line["candidates"][0]["components"]
    assert comps["bm25"] is not None and comps["dense"] is not None and "fusion" in comps


def test_rerank_reorders_top_n(article_store, tmp_path, monkeypatch):
    class StubCross:
        def rerank(self, query, documents):
            return [5.0 if "coffee" in d.lower() else -5.0 for d in documents]

    monkeypatch.setattr(engine_mod, "get_reranker", lambda *a, **kw: Reranker("stub", StubCross()))
    monkeypatch.setenv("RETRIEVAL_MODE", "bm25")
    monkeypatch.setenv("RERANK", "on")
    out = article_store.search("prices", 3)
    assert out[0]["article_id"] == "syn-coffee"
    assert 0 < out[-1]["score"] < 0.5 < out[0]["score"] < 1
    line = _log_lines(tmp_path)[-1]
    assert line["rerank"] is True and line["candidates"][0]["components"]["rerank"] == 5.0


def test_rerank_unavailable_keeps_order(article_store, monkeypatch):
    monkeypatch.setattr(engine_mod, "get_reranker", lambda *a, **kw: None)
    monkeypatch.setenv("RERANK", "on")
    assert article_store.search("alpha beta", 10) == _old_store_search(article_store, "alpha beta", 10)


# ----------------------------------------------------------------- 入库语义去重
class _TopicEmbedder:
    """去重用的桩编码器：按关键词给固定方向的向量。"""

    def embed_passages(self, texts):
        rows = []
        for t in texts:
            t = t.lower()
            v = [1.0, 0, 0] if "solar" in t else [0, 1.0, 0] if "rates" in t else [0, 0, 1.0]
            rows.append(v)
        return np.array(rows, dtype=np.float32)


def test_dedup_flags_with_stub_embedder():
    existing = [{"id": "old-solar", "title": "Solar subsidy extended", "summary": "solar"},
                {"id": "old-rates", "title": "Bank holds", "summary": "rates"}]
    new = [Article(id="n1", title="Synthetic again", url="", source="s", summary="more solar news"),
           Article(id="n2", title="Unrelated", url="", source="s", summary="coffee"),
           Article(id="n3", title="Also unrelated", url="", source="s", summary="tea")]
    flagged = flag_duplicates(new, existing, embedder=_TopicEmbedder(), threshold=0.9, title_threshold=0.95)
    assert flagged == 2
    assert new[0].possible_duplicate_of == [{"id": "old-solar", "score": 1.0, "title_score": 0.0,
                                             "method": "dense"}]
    assert new[1].possible_duplicate_of == []                # 和库里都不像
    assert [m["id"] for m in new[2].possible_duplicate_of] == ["n2"]   # 同一批里更早那篇
    assert {a["id"] for a in existing} == {"old-solar", "old-rates"}  # 库里的不动


def test_dedup_title_similarity():
    assert title_similarity("Central bank holds interest rates", "Central bank holds interest rates") == 1.0
    assert title_similarity("Central bank holds interest rates", "central bank holds rates steady") > 0.5
    assert title_similarity("Hi", "Hi") == 0.0               # 太短的标题不算


def test_paste_flags_possible_duplicate_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "store", LocalVectorStore(str(tmp_path / "paste_store.json")))
    client = TestClient(M.app)
    text = ("Synthetic toy article: the central bank held interest rates steady this quarter, "
            "and officials said inflation is cooling while wages keep rising slowly.")
    first = client.post("/articles/paste", json={"text": text, "title": "Synthetic rates hold"}).json()
    assert first["article"]["possible_duplicate_of"] == []
    second = client.post("/articles/paste", json={"text": text + " One more sentence.",
                                                  "title": "Synthetic rates hold again"}).json()
    dup = second["article"]["possible_duplicate_of"]
    assert dup and dup[0]["id"] == first["article"]["id"] and dup[0]["method"] == "hash"
    assert dup[0]["score"] >= 0.85
    listed = {a["id"]: a for a in client.get("/articles").json()["articles"]}
    assert listed[second["article"]["id"]]["possible_duplicate_of"][0]["id"] == first["article"]["id"]
    assert len(listed) == 2                                  # 只标记，不丢


def test_ingest_reports_possible_duplicates(tmp_path, monkeypatch):
    from app.services import ingest as ingest_svc
    store = LocalVectorStore(str(tmp_path / "ingest_store.json"))
    store.add_candidates([_article(a) for a in _synthetic_articles()])
    monkeypatch.setattr(state, "store", store)
    copy = _article(_synthetic_articles()[0])
    copy.id, copy.url, copy.source = "syn-solar-copy", "https://example.invalid/copy", "SynCopy"
    monkeypatch.setattr(ingest_svc, "fetch_source_detailed", lambda src: ([copy], None))
    monkeypatch.setattr(ingest_svc, "enrich", lambda a: a)
    result = ingest_svc._perform_ingest([settings_source_name()])
    assert result["ingested"] == 1 and result["possible_duplicates"] == 1
    assert store.get_article("syn-solar-copy")["possible_duplicate_of"][0]["id"] == "syn-solar"


def settings_source_name() -> str:
    from app.config import settings
    return settings.sources[0]["name"]


# ----------------------------------------------------------------- 阈值只和余弦比（bm25 / hybrid 的排序分没有绝对刻度）
def _stub_dense(monkeypatch):
    stub = dense_mod.Embedder("stub-model", _StubModel(), None)
    monkeypatch.setattr(dense_mod, "get_embedder", lambda *a, **kw: stub)
    return stub


def test_hybrid_search_unrelated_query_returns_nothing(article_store, tmp_path, monkeypatch):
    """不相干的查询：RRF 分照样有 0.4 多，但阈值比的是稠密余弦，什么都不该返回。"""
    _stub_dense(monkeypatch)
    monkeypatch.setattr(state, "store", article_store)
    client = TestClient(M.app)
    for mode in ("hash", "bm25", "hybrid"):
        monkeypatch.setenv("RETRIEVAL_MODE", mode)
        body = client.post("/search", json={"keywords": ["quokka", "xylophone"]}).json()
        assert body["count"] == 0, (mode, body)
    line = _log_lines(tmp_path)[-1]
    assert line["mode"] == "hybrid" and line["final"] == []
    assert line["candidates"] and line["candidates"][0]["score"] > 0.15    # 融合分本身并不低
    assert line["extra"]["threshold_on"] == "dense"
    # 相关的查询照样有结果，分数封顶 1.0（字面加成不会把它推到 1 以上）
    body = client.post("/search", json={"keywords": ["coffee", "prices", "cafes"]}).json()
    assert body["candidates"][0]["id"] == "syn-coffee"
    assert all(0 <= c["score"] <= 1.0 for c in body["candidates"])
    assert _log_lines(tmp_path)[-1]["extra"]["threshold_scores"][0] < 1.0


def test_bm25_threshold_uses_hash_cosine(article_store, tmp_path, monkeypatch):
    monkeypatch.setenv("RETRIEVAL_MODE", "bm25")
    final = match(article_store, ["omega"], 5, 0.15)
    line = _log_lines(tmp_path)[-1]
    assert line["extra"]["threshold_on"] == "hash"
    assert all(c["components"]["hash"] is not None for c in line["candidates"])
    # 阈值比的是哈希余弦 + 字面加成，不是“本次最高分 = 1.0”
    assert [round(c.score, 6) for c in final] == line["extra"]["final_scores"]
    assert all(t >= 0.15 for t in line["extra"]["threshold_scores"])


def test_style_confidence_not_saturated_in_bm25_and_hybrid(tmp_path, monkeypatch):
    """风格贴合度按余弦算：bm25 / hybrid 下不相干的文字不会拿到 1.0。"""
    _stub_dense(monkeypatch)
    store = StyleVectorStore(str(tmp_path / "style_small.json"))
    store.add_articles([_article(a) for a in _synthetic_articles()])
    monkeypatch.setattr(state, "style_store", store)
    client = TestClient(M.app)
    # 和样本只沾一点边：bm25 归一化后最高分总是 1.0、RRF 也不低，但余弦很小
    text = "Weekend hiking trip notes: we packed snacks, maps and coffee for the mountain trail."
    fits = {}
    for mode in ("hash", "bm25", "hybrid"):
        monkeypatch.setenv("RETRIEVAL_MODE", mode)
        r = client.post("/brand-voices/test", json={"text": text})
        assert r.status_code == 200
        fits[mode] = r.json()["voice_fit"]
    assert all(f < 1.0 for f in fits.values()), fits
    assert fits["hybrid"] == fits["hash"]       # 桩稠密模型就是哈希向量：余弦一样，贴合度就一样


def test_filter_log_final_matches_response(article_store, tmp_path, monkeypatch):
    monkeypatch.setattr(state, "store", article_store)
    client = TestClient(M.app)
    for mode in ("hash", "hybrid"):
        if mode == "hybrid":
            _stub_dense(monkeypatch)
        monkeypatch.setenv("RETRIEVAL_MODE", mode)
        body = client.post("/filter", json={"query": "solar panel", "source": "SynWire",
                                                      "min_score": 0.0, "top_n": 5}).json()
        line = [x for x in _log_lines(tmp_path) if x["endpoint"] == "/filter"][-1]
        assert line["final"] == [c["id"] for c in body["candidates"]]
        assert line["extra"]["final_scores"] == [round(float(c["score"]), 6) for c in body["candidates"]]
        assert line["extra"]["post_filter"]["dropped"].get("source", 0) > 0   # 别的来源被筛掉，有记录
        assert body["candidates"][0]["id"] == "syn-solar"


# ----------------------------------------------------------------- 重排池子 / 模型只加载一次 / 索引缓存
def test_rerank_pool_is_capped_to_top_n(article_store, monkeypatch):
    seen = []

    class StubCross:
        def rerank(self, query, documents):
            seen.append(len(documents))
            return [5.0 if "coffee" in d.lower() else -5.0 for d in documents]

    monkeypatch.setattr(engine_mod, "get_reranker", lambda *a, **kw: Reranker("stub", StubCross()))
    monkeypatch.setenv("RETRIEVAL_MODE", "bm25")
    monkeypatch.setenv("RERANK_TOP_N", "2")
    plain = article_store.retrieve("prices coffee alpha", 40, endpoint="t")
    monkeypatch.setenv("RERANK", "on")
    result = article_store.retrieve("prices coffee alpha", 40, endpoint="t")
    assert seen == [2]                                       # 只排了 2 篇，不随 k=40 变大
    assert [c.reranked for c in result.candidates[:3]] == [True, True, False]
    # 池子外面的保持原顺序
    assert [c.doc_id for c in result.candidates[2:]] == [c.doc_id for c in plain.candidates[2:]]


def test_get_embedder_loads_each_model_once(tmp_path, monkeypatch):
    made = []

    class FakeTextEmbedding:
        def __init__(self, name, cache_dir=None, local_files_only=False):
            made.append(local_files_only)

        @staticmethod
        def list_supported_models():
            return []

        def embed(self, texts):
            return [emb._local_embed(t) for t in texts]

    monkeypatch.setattr(dense_mod, "_load_fastembed", lambda: FakeTextEmbedding)
    monkeypatch.setenv("EMBED_MODEL_DIR", str(tmp_path / "models"))
    a = dense_mod.get_embedder("stub-model", allow_download=True)     # 检索那边
    b = dense_mod.get_embedder("stub-model", allow_download=False)    # 去重那边
    assert a is b and len(made) == 1


def test_get_embedder_retries_with_download_after_local_only_miss(tmp_path, monkeypatch):
    calls = []

    class FakeTextEmbedding:
        def __init__(self, name, cache_dir=None, local_files_only=False):
            calls.append(local_files_only)
            if local_files_only:
                raise ValueError("synthetic: not cached")

        def embed(self, texts):
            return [emb._local_embed(t) for t in texts]

    monkeypatch.setattr(dense_mod, "_load_fastembed", lambda: FakeTextEmbedding)
    monkeypatch.setenv("EMBED_MODEL_DIR", str(tmp_path / "models"))
    assert dense_mod.get_embedder("stub-model", allow_download=False) is None
    assert dense_mod.get_embedder("stub-model", allow_download=False) is None   # 重试间隔内不再试
    assert dense_mod.get_embedder("stub-model", allow_download=True) is not None
    assert calls == [True, False]


def test_degraded_index_is_cached(article_store, monkeypatch):
    """hybrid 没有模型时退回哈希：索引也缓存，不是每个请求都重建。"""
    def no_fastembed():
        raise ImportError("synthetic: fastembed missing")
    monkeypatch.setattr(dense_mod, "_load_fastembed", no_fastembed)
    monkeypatch.setenv("RETRIEVAL_MODE", "hybrid")
    builds = []
    real = article_store._retrieval_docs
    monkeypatch.setattr(article_store.retrieval, "_records", lambda: builds.append(1) or real())
    for _ in range(3):
        r = article_store.retrieve("solar panel", 5, endpoint="t")
    assert r.effective_mode == "hybrid(hash)" and r.degraded
    assert len(builds) == 1
    # 到了重试间隔就重建一次
    article_store.retrieval._cache.expires = 0
    article_store.retrieve("solar panel", 5, endpoint="t")
    assert len(builds) == 2


def test_requests_do_not_wait_for_index_build(article_store, tmp_path, monkeypatch):
    """别的线程正在建索引时：有上一版用上一版，没有就临时用哈希，不排队。"""
    _stub_dense(monkeypatch)
    monkeypatch.setenv("RETRIEVAL_MODE", "dense")
    engine = article_store.retrieval
    engine._building = True
    try:
        r = article_store.retrieve("solar panel", 3, endpoint="t")
        assert r.index_state == "warming" and r.effective_mode == "hash" and r.degraded
        assert r.hits[0].doc_id == "syn-solar"
        r.commit()
        assert _log_lines(tmp_path)[-1]["index"] == "warming"
    finally:
        engine._building = False
    fresh = article_store.retrieve("solar panel", 3, endpoint="t")
    assert fresh.index_state is None and fresh.effective_mode == "dense"
    article_store.add_candidates([Article(id="syn-new2", title="t", url="u2", source="SynA", chunks=["x"])])
    engine._building = True
    try:
        assert article_store.retrieve("solar panel", 3, endpoint="t").index_state == "stale"
    finally:
        engine._building = False


def test_hash_mode_caches_docs(article_store, monkeypatch):
    builds = []
    real = article_store._retrieval_docs
    monkeypatch.setattr(article_store.retrieval, "_records", lambda: builds.append(1) or real())
    article_store.search("alpha", 3)
    article_store.search("beta", 3)
    assert len(builds) == 1
    article_store.add_candidates([Article(id="syn-new3", title="t", url="u3", source="SynA", chunks=["alpha"])])
    assert any(h["article_id"] == "syn-new3" for h in article_store.search("alpha", 100))
    assert len(builds) == 2


def test_warm_in_background_is_noop_in_hash_mode(article_store, monkeypatch):
    assert engine_mod.warm_in_background([article_store.retrieval]) is None
    _stub_dense(monkeypatch)
    monkeypatch.setenv("RETRIEVAL_MODE", "dense")
    thread = engine_mod.warm_in_background([article_store.retrieval])
    thread.join(10)
    assert article_store.retrieval._cache is not None


# ----------------------------------------------------------------- 去重跟着检索模式 / 向量缓存
def test_dedup_follows_retrieval_mode(monkeypatch):
    monkeypatch.delenv("DEDUP_EMBED", raising=False)        # 用默认的 follow（测试隔离里固定成了 hash）
    existing = [{"id": "old-solar", "title": "Solar subsidy extended for rooftop panels",
                 "summary": "rooftop solar panel subsidy extended"}]
    new = [Article(id="n1", title="Solar subsidy extended for rooftop panels", url="", source="s",
                   summary="rooftop solar panel subsidy extended")]

    def boom(*a, **kw):
        raise AssertionError("hash 模式下去重不该碰稠密模型")
    monkeypatch.setattr(dedup_mod, "get_embedder", boom)
    for mode in ("hash", "bm25"):
        monkeypatch.setenv("RETRIEVAL_MODE", mode)
        flag_duplicates(new, existing)
        assert new[0].possible_duplicate_of[0]["method"] == "hash"

    stub = dense_mod.Embedder("stub-model", _StubModel(), None)
    monkeypatch.setattr(dedup_mod, "get_embedder", lambda *a, **kw: stub)
    monkeypatch.setenv("RETRIEVAL_MODE", "hybrid")
    monkeypatch.setenv("DEDUP_THRESHOLD_DENSE", "0.99")
    flag_duplicates(new, existing)
    assert new[0].possible_duplicate_of[0]["method"] == "dense"
    monkeypatch.setenv("DEDUP_EMBED", "hash")
    flag_duplicates(new, existing)
    assert new[0].possible_duplicate_of[0]["method"] == "hash"


def test_dedup_reuses_library_vectors(monkeypatch):
    calls = []
    real = emb.embed_texts
    monkeypatch.setattr(emb, "embed_texts", lambda texts: calls.append(len(texts)) or real(texts))
    existing = [{"id": f"old-{i}", "title": f"Synthetic library item {i}", "summary": f"toy body {i} alpha"}
                for i in range(30)]
    flag_duplicates([Article(id="n1", title="t1", url="", source="s", summary="new one")], existing)
    flag_duplicates([Article(id="n2", title="t2", url="", source="s", summary="new two")], existing)
    assert calls == [31, 1]                                  # 第二次只给新文章编码
    existing[0]["summary"] = "changed body"
    flag_duplicates([Article(id="n3", title="t3", url="", source="s", summary="new three")], existing)
    assert calls[-1] == 2                                    # 改过的那篇重新编码
