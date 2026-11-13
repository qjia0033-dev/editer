"""评测脚本共用的东西：路径、语料、检索方法登记、打分、标注读取和“够不够数”的闸门。

make_pools / label_server / run_eval / failure_cases 都从这里拿，保证用的是同一套方法和同一套 id。
这里不产生任何标注；标注只能由人在 label_server 页面上点出来。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
EVAL_DIR = ROOT / "evaluation"
DATA_DIR = EVAL_DIR / "data"
RESULTS_DIR = EVAL_DIR / "results"
SYNTH_DIR = EVAL_DIR / "tests" / "fixtures"
MODEL_DIR = BACKEND / "data" / "models"

CORPUS_PATH = DATA_DIR / "corpus.jsonl"
POOLS_PATH = DATA_DIR / "pools.json"
LABELS_PATH = DATA_DIR / "labels.json"
QUERIES_PATH = EVAL_DIR / "queries.json"

SYNTH_CORPUS = SYNTH_DIR / "synthetic_corpus.jsonl"
SYNTH_QUERIES = SYNTH_DIR / "synthetic_queries.json"
SYNTH_LABELS = SYNTH_DIR / "synthetic_labels.json"
SYNTH_OUT = RESULTS_DIR / "synthetic"
SYNTH_BANNER = "SYNTHETIC（合成玩具数据，只证明代码能跑通；数字没有任何意义，不能写进文档）"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 每个任务的三种答案（页面按钮顺序 = 快捷键 1/2/3）
LABELS = {
    "dup": ("same", "different", "unsure"),
    "topic": ("relevant", "not_relevant", "unsure"),
    "style": ("similar", "not_similar", "unsure"),
}
POSITIVE = {"dup": "same", "topic": "relevant", "style": "similar"}
UNSURE = "unsure"

# 标一条大概要几秒（估时用；页面上标够 5 条后改用本人实际速度）
SECONDS_PER_ITEM = {"dup": 13, "topic": 6, "style": 10}

# 本机可用的模型（只用已下载的，不联网下载）。short 名出现在方法名里，如 dense:e5
EMBED_MODELS = [
    ("minilm", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "多语"),
    ("e5", "intfloat/multilingual-e5-small", "多语"),
    ("bge-en", "BAAI/bge-small-en-v1.5", "仅英文"),
]
RERANK_MODELS = [
    ("jina-tiny-en", "jinaai/jina-reranker-v1-tiny-en", "仅英文"),
    ("bge-reranker", "BAAI/bge-reranker-base", "多语"),
]
RERANK_TOP_N = 20
QUERY_DOC_CHARS = 1000      # 拿文章当查询时只取开头这么多字（标题 + 正文）
PAIR_DOC_CHARS = 2000       # 去重比较时每篇取的字数（和 app.retrieval.dedup 一致）


def configure_env(cache_path: Path | None = None) -> None:
    """脚本入口调用：只用本机模型、不写检索日志、不读开发者 .env。测试里不调用（不污染环境）。"""
    os.environ.setdefault("ENV_FILE", os.devnull)
    os.environ["EMBED_MODEL_DIR"] = str(MODEL_DIR)
    os.environ["EMBED_LOCAL_ONLY"] = "on"
    os.environ["EMBED_CACHE_PATH"] = str(cache_path or (DATA_DIR / "embed_cache.sqlite3"))
    os.environ["RETRIEVAL_LOG"] = "off"


def check_gitignored(path: Path) -> bool:
    """path 是否被 git 忽略（不是 git 仓库时返回 True：没东西会被提交）。"""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", str(path)],
                           capture_output=True, timeout=10)
    except Exception:
        return True
    return r.returncode == 0 or r.returncode == 128


# ----------------------------------------------------------------- 语料
def load_corpus(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"找不到语料：{path}\n先运行 backend/.venv/bin/python evaluation/build_corpus.py")
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def file_sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def full_text(rec: dict) -> str:
    return f"{rec.get('title') or ''}\n{rec.get('text') or ''}".strip()


def query_text(rec: dict) -> str:
    return full_text(rec)[:QUERY_DOC_CHARS]


def pair_text(rec: dict) -> str:
    return f"{rec.get('title') or ''}\n{(rec.get('text') or '')[:PAIR_DOC_CHARS]}".strip()


def doc_card(rec: dict, snippet_chars: int = 400, more_chars: int = 1500) -> dict:
    """标注页显示用：标题、媒体、日期、语种、开头 400 字（可展开到 1500 字）、原文链接。"""
    text = (rec.get("text") or "").strip()
    return {
        "title": rec.get("title") or "",
        "outlet": rec.get("outlet") or "",
        "date": (rec.get("published_at") or "")[:10],
        "language": rec.get("language") or "unknown",
        "url": rec.get("url") or "",
        "text_kind": rec.get("text_kind") or "",
        "snippet": text[:snippet_chars],
        "more": text[snippet_chars:more_chars],
    }


# ----------------------------------------------------------------- id
def pair_id(a: str, b: str) -> str:
    x, y = sorted((a, b))
    return f"dup|{x}|{y}"


def item_id(query_id: str, doc_id: str) -> str:
    return f"{query_id}|{doc_id}"


def split_item_id(iid: str) -> tuple[str, str]:
    q, _, d = iid.partition("|")
    return q, d


def split_pair_id(pid: str) -> tuple[str, str]:
    parts = pid.split("|")
    return parts[1], parts[2]


# ----------------------------------------------------------------- 模型
@dataclass
class Models:
    embedders: dict = field(default_factory=dict)     # short -> Embedder
    rerankers: dict = field(default_factory=dict)     # short -> Reranker
    skipped: list = field(default_factory=list)       # 本机没有 / 加载失败的模型（写进结果里）

    def first_multilingual(self) -> str | None:
        for short, _, kind in EMBED_MODELS:
            if short in self.embedders and kind == "多语":
                return short
        return next(iter(self.embedders), None)


def load_models(embed: bool = True, rerank: bool = True) -> Models:
    """只加载本机已下载的模型；缺的记进 skipped，不联网。"""
    models = Models()
    if embed:
        from app.retrieval.dense import get_embedder
        for short, name, _ in EMBED_MODELS:
            e = get_embedder(name, allow_download=False)
            if e is None:
                models.skipped.append(name)
            else:
                models.embedders[short] = e
    if rerank:
        from app.retrieval import rerank as rr
        for short, name, _ in RERANK_MODELS:
            r = rr.get_reranker(name)
            if r is None:
                models.skipped.append(name)
            else:
                models.rerankers[short] = r
    return models


# ----------------------------------------------------------------- 方法
@dataclass(frozen=True)
class Method:
    kind: str                 # hash | bm25 | dense | hybrid | hybrid-w | title | rerank
    model: str | None = None  # 向量模型 short 名
    rerank: str | None = None  # 重排模型 short 名

    @property
    def name(self) -> str:
        base = self.kind if not self.model else f"{self.kind}:{self.model}"
        return f"{base}+rerank:{self.rerank}" if self.rerank else base

    @staticmethod
    def parse(name: str) -> "Method":
        base, _, rr = name.partition("+rerank:")
        kind, _, model = base.partition(":")
        return Method(kind, model or None, rr or None)


def pool_methods(models: Models) -> list[Method]:
    """建池子用的方法：每种都出候选，谁也不偏袒。"""
    out = [Method("hash"), Method("bm25")]
    out += [Method("dense", m) for m in models.embedders]
    out += [Method("hybrid", m) for m, (_, _, kind) in _embed_kinds(models).items() if kind == "多语"]
    default = models.first_multilingual()
    if default:
        out += [Method("hybrid", default, r) for r in models.rerankers]
    return out


def _embed_kinds(models: Models) -> dict:
    meta = {short: (short, name, kind) for short, name, kind in EMBED_MODELS}
    return {m: meta.get(m, (m, m, "多语")) for m in models.embedders}


# ----------------------------------------------------------------- 检索（查询 -> 文章排名）
CHUNKINGS = {
    "whole": {},
    "fixed": {"size": 800, "overlap": 100},
    "sentence_window": {"window": 3, "stride": 2},
}


def build_docs(records: list[dict], chunking: str, with_hash_vectors: bool = True):
    from app import embedding as emb
    from app.retrieval.base import Doc
    from app.retrieval.chunking import chunk
    docs = []
    for rec in records:
        pieces = chunk(full_text(rec), chunking, **CHUNKINGS[chunking]) or [rec.get("title") or ""]
        for i, piece in enumerate(pieces):
            docs.append(Doc(id=f"{rec['id']}::{i}", text=piece, doc_id=rec["id"],
                            meta={"source": rec.get("outlet"), "language": rec.get("language"),
                                  "published_at": rec.get("published_at"), "title": rec.get("title")}))
    if with_hash_vectors and docs:
        vecs = emb.embed_texts([d.text for d in docs])
        for d, v in zip(docs, vecs):
            d.vector = v
    return docs


def make_retriever(method: Method, models: Models):
    from app.retrieval.bm25 import BM25Retriever
    from app.retrieval.dense import DenseRetriever
    from app.retrieval.hash import HashRetriever
    from app.retrieval.hybrid import HybridRetriever
    if method.kind == "hash":
        return HashRetriever()
    if method.kind == "bm25":
        return BM25Retriever()
    if method.kind == "dense":
        return DenseRetriever(embedder=models.embedders[method.model])
    if method.kind in ("hybrid", "hybrid-w"):
        fusion = "weighted" if method.kind == "hybrid-w" else "rrf"
        return HybridRetriever(BM25Retriever(), DenseRetriever(embedder=models.embedders[method.model]),
                               fusion=fusion)
    raise ValueError(f"这个方法不能做查询检索：{method.name}")


class RerankCache:
    """(重排模型, 查询, 文本) -> 原始分。同一块文本在多个配置里会被重排很多次。"""

    def __init__(self):
        self._cache: dict = {}

    def score(self, reranker, short: str, query: str, texts: list[str]) -> list[float]:
        keys = [(short, query, t) for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in self._cache]
        if missing:
            fresh = reranker.score(query, [texts[i] for i in missing])
            for i, s in zip(missing, fresh):
                self._cache[keys[i]] = float(s)
        return [self._cache[k] for k in keys]


class QueryIndex:
    """一种（检索方法，分块）建一次索引，多次查询。search 返回文章级 [(doc_id, score)]。"""

    def __init__(self, method: Method, chunking: str, records: list[dict], models: Models,
                 docs: list | None = None):
        self.method = method
        self.chunking = chunking
        self.models = models
        self.docs = docs if docs is not None else build_docs(records, chunking)
        self._text = {d.id: d.text for d in self.docs}
        base = Method(method.kind, method.model)
        t0 = time.perf_counter()
        self.retriever = make_retriever(base, models)
        self.retriever.index(self.docs)
        self.index_seconds = time.perf_counter() - t0

    def search(self, query: str, n: int = 50, exclude: str | None = None, aggregation: str = "max",
               rerank_cache: RerankCache | None = None) -> list[tuple[str, float]]:
        from app.retrieval.chunking import aggregate
        from app.retrieval.rerank import sigmoid
        hits = self.retriever.search(query, None, None)
        cands = [c for c in aggregate(hits, aggregation) if c.doc_id != exclude]
        if self.method.rerank:
            reranker = self.models.rerankers[self.method.rerank]
            pool, rest = cands[:RERANK_TOP_N], cands[RERANK_TOP_N:]
            texts = [self._text.get(c.chunk_id, "") for c in pool]
            cache = rerank_cache or RerankCache()
            raw = cache.score(reranker, self.method.rerank, query[:QUERY_DOC_CHARS], texts)
            for c, s in zip(pool, raw):
                c.score = sigmoid(s)
            pool.sort(key=lambda c: c.score, reverse=True)
            cands = pool + rest
        return [(c.doc_id, float(c.score)) for c in cands[:n]]


class Indexes:
    """按（方法，分块）缓存索引；带重排的方法和不带重排的共用同一个底层索引。"""

    def __init__(self, records, models: Models, log=None):
        self.records = records
        self.models = models
        self.log = log or (lambda msg: None)
        self._idx: dict = {}
        self._docs: dict = {}
        self.rerank_cache = RerankCache()

    def docs(self, chunking: str) -> list:
        if chunking not in self._docs:
            self._docs[chunking] = build_docs(self.records, chunking)
        return self._docs[chunking]

    def get(self, method: Method, chunking: str) -> QueryIndex:
        base = Method(method.kind, method.model)
        key = (base, chunking)
        if key not in self._idx:
            idx = QueryIndex(base, chunking, self.records, self.models, docs=self.docs(chunking))
            self._idx[key] = idx
            self.log(f"  索引 {base.name}/{chunking}: {idx.index_seconds:.1f}s")
        idx = self._idx[key]
        if method.rerank:
            view = QueryIndex.__new__(QueryIndex)
            view.__dict__.update(idx.__dict__)
            view.method = method
            return view
        return idx

    def ranking(self, method, chunking, query, depth, exclude=None) -> list[str]:
        hits = self.get(method, chunking).search(query, n=depth, exclude=exclude,
                                                 rerank_cache=self.rerank_cache)
        return [d for d, _ in hits]


class no_query_cache:
    """量延迟时关掉向量缓存，免得后面的配置吃前面算好的查询向量、显得更快。"""

    def __init__(self, models: Models):
        self.models = models
        self._saved: dict = {}

    def __enter__(self):
        for short, e in self.models.embedders.items():
            self._saved[short] = getattr(e, "cache", None)
            e.cache = None
        return self

    def __exit__(self, *exc):
        for short, e in self.models.embedders.items():
            e.cache = self._saved.get(short)
        return False


# ----------------------------------------------------------------- 两两相似度（去重）
def pair_matrix(method: Method, records: list[dict], models: Models, cache: dict | None = None):
    """全语料两两相似度矩阵（对称，对角线为 -inf）。rerank 方法不在这里算（太贵），见 rerank_pairs。"""
    import numpy as np
    cache = cache if cache is not None else {}
    key = method.name
    if key in cache:
        return cache[key]
    texts = [pair_text(r) for r in records]
    n = len(records)
    if method.kind == "hash":
        from app import embedding as emb
        v = np.stack(emb.embed_texts(texts)) if n else np.zeros((0, 1))
        s = v @ v.T
    elif method.kind == "dense":
        e = models.embedders[method.model].embed_passages(texts)
        s = e @ e.T
    elif method.kind == "title":
        from app.retrieval.dedup import _jaccard, _title_tokens
        toks = [_title_tokens(r.get("title") or "") for r in records]
        s = np.zeros((n, n))
        for i in range(n):
            for j in range(i + 1, n):
                s[i, j] = s[j, i] = _jaccard(toks[i], toks[j])
    elif method.kind == "bm25":
        from app.retrieval.base import Doc
        from app.retrieval.bm25 import BM25Retriever
        r = BM25Retriever()
        r.index([Doc(id=rec["id"], text=t) for rec, t in zip(records, texts)])
        s = np.zeros((n, n))
        for i, rec in enumerate(records):
            raw = r.raw_scores(query_text(rec))
            self_score = raw.get(i, 0.0) or max(raw.values(), default=1.0) or 1.0
            for j, v in raw.items():
                s[i, j] = v / self_score
        s = (s + s.T) / 2          # 两个方向取平均，变成对称
    elif method.kind in ("hybrid", "hybrid-w"):
        a = pair_matrix(Method("bm25"), records, models, cache).copy()
        b = pair_matrix(Method("dense", method.model), records, models, cache).copy()
        if method.kind == "hybrid-w":
            s = 0.5 * _minmax_rows(a) + 0.5 * _minmax_rows(b)
        else:
            s = (_rrf_rows(a) + _rrf_rows(b)) * (61 / 2)   # 两路都排第一 = 1.0
        s = (s + s.T) / 2
    else:
        raise ValueError(f"不支持的去重方法：{method.name}")
    s = np.array(s, dtype=float)
    np.fill_diagonal(s, -np.inf)
    cache[key] = s
    return s


def _rrf_rows(s, k: int = 60):
    import numpy as np
    m = s.copy()
    np.fill_diagonal(m, -np.inf)
    order = np.argsort(-m, axis=1, kind="stable")
    ranks = np.empty_like(order)
    rows = np.arange(m.shape[0])[:, None]
    ranks[rows, order] = np.arange(1, m.shape[1] + 1)[None, :]
    return 1.0 / (k + ranks)


def _minmax_rows(s):
    import numpy as np
    m = s.copy()
    np.fill_diagonal(m, np.nan)
    lo = np.nanmin(m, axis=1, keepdims=True)
    hi = np.nanmax(m, axis=1, keepdims=True)
    span = np.where(hi - lo > 1e-12, hi - lo, 1.0)
    out = (m - lo) / span
    return np.nan_to_num(out, nan=0.0)


def rerank_pairs(short: str, pairs: list[tuple[int, int]], records: list[dict], models: Models,
                 cache: RerankCache | None = None) -> list[float]:
    """交叉编码器给文章对打分：两个方向各当一次查询，sigmoid 后取平均。"""
    from app.retrieval.rerank import sigmoid
    reranker = models.rerankers[short]
    cache = cache or RerankCache()
    out = []
    for i, j in pairs:
        a = cache.score(reranker, short, query_text(records[i]), [pair_text(records[j])])[0]
        b = cache.score(reranker, short, query_text(records[j]), [pair_text(records[i])])[0]
        out.append((sigmoid(a) + sigmoid(b)) / 2)
    return out


# ----------------------------------------------------------------- 标注
def load_labels(path: Path) -> dict:
    """读标注文件；没有就是空的。只读，不创建文件。"""
    empty = {"version": 1, "labels": {t: {} for t in LABELS}}
    if not path.exists():
        return empty
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("labels", {})
    for t in LABELS:
        data["labels"].setdefault(t, {})
    return data


def label_value(entry) -> str | None:
    if isinstance(entry, dict):
        return entry.get("label")
    return entry if isinstance(entry, str) else None


def task_labels(labels: dict, task: str) -> dict[str, str]:
    """{item_id: 答案}，只留合法答案。"""
    allowed = set(LABELS[task])
    out = {}
    for iid, entry in (labels.get("labels", {}).get(task) or {}).items():
        v = label_value(entry)
        if v in allowed:
            out[iid] = v
    return out


@dataclass
class Readiness:
    ok: bool
    dup_judged: int          # 去掉“说不准”后的去重对数
    dup_pos: int
    dup_unsure: int
    topic_ready: list        # 标够的查询 id
    style_ready: list
    message: str


MIN_DUP_PAIRS = 40
MIN_TOPIC_QUERIES = 6
MIN_STYLE_QUERIES = 3
QUERY_DONE_SHARE = 0.9       # 一个查询的池子标完九成才算数


def readiness(pools: dict, labels: dict, min_dup: int = MIN_DUP_PAIRS,
              min_topic: int = MIN_TOPIC_QUERIES, min_style: int = MIN_STYLE_QUERIES,
              done_share: float = QUERY_DONE_SHARE) -> Readiness:
    dup = task_labels(labels, "dup")
    judged = [v for v in dup.values() if v != UNSURE]
    pos = sum(1 for v in judged if v == POSITIVE["dup"])

    def ready_queries(task: str) -> list:
        done = task_labels(labels, task)
        out = []
        for q in pools.get("tasks", {}).get(task, {}).get("queries", []):
            ids = [it["id"] for it in q["items"]]
            n = sum(1 for i in ids if i in done)
            if ids and n >= max(1.0, done_share * len(ids)):
                out.append(q["id"])
        return out

    topic_ready = ready_queries("topic")
    style_ready = ready_queries("style")
    problems = []
    if len(judged) < min_dup:
        problems.append(f"去重：已标 {len(judged)} 对（不算「说不准」），至少要 {min_dup} 对")
    elif pos == 0 or pos == len(judged):
        problems.append("去重：标注里要同时有「是同一件事」和「不是」，现在只有一种")
    if len(topic_ready) < min_topic:
        problems.append(f"主题检索：标完的查询 {len(topic_ready)} 个，至少要 {min_topic} 个"
                        f"（一个查询下的文章标完 {done_share:.0%} 才算标完）")
    ok = not problems
    if ok:
        msg = "标注够数了。"
    else:
        msg = ("标注还不够，先不出结果（不够数时算出来的数字不可信）。\n  - " + "\n  - ".join(problems) +
               "\n\n去标注：backend/.venv/bin/python evaluation/label_server.py ，"
               "浏览器打开 http://127.0.0.1:8765\n只想看流程能不能跑通：加 --synthetic（合成数据，不出真结果）")
    return Readiness(ok, len(judged), pos, len(dup) - len(judged), topic_ready, style_ready, msg)


def write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
