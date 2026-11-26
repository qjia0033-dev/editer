"""建本地评测语料：旧选文库导入 + 公开 RSS 新抓，统一成 evaluation/data/corpus.jsonl。

用法（在仓库根目录）：
    backend/.venv/bin/python evaluation/build_corpus.py            # 导入旧库 + 抓新文章
    backend/.venv/bin/python evaluation/build_corpus.py --no-fetch # 只导入旧库

规矩：
- 第三方文章全文只落在 evaluation/data/（已 gitignore），永远不进仓库。
- 用自己的 UA（newsroom-eval-corpus/1.0，不冒充浏览器，不带个人联系方式）请求 robots.txt、RSS 和正文。
- 只抓 robots.txt 允许的地址：通配规则、本工具的 UA、Claude 系爬虫（ClaudeBot / anthropic-ai /
  Claude-User）任何一个被禁就跳过；robots.txt 里写明禁止数据挖掘的整站跳过。
- 不自动跟跳转：每一跳（含跨域名跳转）都重新过 robots.txt 和节流。
- 同一域名两次请求至少隔 1 秒；robots.txt 写了 Crawl-delay（通配、本工具、Claude 系里取最大）就按它。
- 重跑是合并：已有的记录（和它们的 id）保留不动，只追加新文章，标注过的 id 不会失效。
- 这里只建语料，不产生任何标注。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.robotparser
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
DATA_DIR = ROOT / "evaluation" / "data"
DEFAULT_OUT = DATA_DIR / "corpus.jsonl"
DEFAULT_REPORT = DATA_DIR / "feeds_report.json"
DEFAULT_FEEDS = ROOT / "evaluation" / "feeds.yaml"
# 旧选文库 store.json 的位置因机器而异：用 --store 或环境变量 EVAL_STORE_PATH 给，都没有就跳过导入
DEFAULT_STORE = Path(os.environ["EVAL_STORE_PATH"]) if os.environ.get("EVAL_STORE_PATH") else None
# 本工具自己的 UA：如实说明是谁，不冒充浏览器
CORPUS_UA = "newsroom-eval-corpus/1.0"
MAX_REDIRECTS = 5

# 不读开发者的 .env：建语料用不到任何密钥
os.environ.setdefault("ENV_FILE", os.devnull)
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 旧库里产品自己的 RSS 源名 → 媒体名；其他来源（粘贴导入、AI 写作……）是用户自己的稿子，不算语料
STORE_OUTLETS = {
    "cnbc-business": "CNBC",
    "marketwatch-top": "MarketWatch",
    "entrepreneur": "Entrepreneur",
    "forbes-business": "Forbes",
}
FULL_TEXT_MIN_CHARS = 400  # 短于这个多半是 RSS 摘要，不是正文
ROBOT_AGENTS = ("ClaudeBot", "anthropic-ai", "Claude-User")


# ----------------------------------------------------------------- 纯函数（有单测）

_TRACKING_PARAMS = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|cmpid$|__twitter)", re.I)


def normalize_url(url: str) -> str:
    """去重用的规范地址：小写协议和域名、去掉跟踪参数和 #片段、去掉末尾斜杠。"""
    parts = urlsplit((url or "").strip())
    if not parts.scheme or not parts.netloc:
        return (url or "").strip()
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not _TRACKING_PARAMS.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def doc_id(url: str) -> str:
    return "doc-" + hashlib.sha1(normalize_url(url).encode("utf-8")).hexdigest()[:16]


_CJK = re.compile("[㐀-鿿豈-﫿]")
_LATIN_WORD = re.compile(r"[a-zA-Z]+")
_MS_WORDS = frozenset(
    "yang dan di untuk dengan ini itu dalam tidak akan kepada oleh pada telah bagi juga ialah adalah "
    "daripada kerana mereka kami lebih boleh sebagai selepas berkata bahawa tahun sebanyak masih "
    "menerusi terhadap antara iaitu ketika sudah serta tersebut perlu negara rakyat kerajaan".split())
_EN_WORDS = frozenset(
    "the and of to in is for that with on said was are as by it from at has have this be its "
    "will which an were their year but not or more than after also had".split())


def detect_language(text: str) -> str:
    """粗判语种：zh / ms / en / unknown。中文看汉字占比，马来文和英文比高频虚词。"""
    text = text or ""
    cjk = len(_CJK.findall(text))
    words = [w.lower() for w in _LATIN_WORD.findall(text)]
    latin = sum(len(w) for w in words)
    if cjk and cjk / (cjk + latin) > 0.3:
        return "zh"
    ms = sum(1 for w in words if w in _MS_WORDS)
    en = sum(1 for w in words if w in _EN_WORDS)
    if ms >= 3 and ms > en * 1.2:
        return "ms"
    if en:
        return "en"
    return "ms" if ms else "unknown"


_BOILERPLATE = re.compile(
    r"^\W*("
    r"read more|read also|also read|related( articles?| stories| news)?|advertisement|subscribe\b|"
    r"sign up\b|follow us|click here|download (our|the) app|share this|copyright|all rights reserved|©|"
    r"this (article|story) (first )?appeared|join our (telegram|whatsapp)|get the latest|see also|"
    r"further reading|.{0,60}(whatsapp|telegram) channel|"
    r"baca juga|ikuti (kami|saluran)|langgan|iklan\b|sertai saluran|"
    r"相关新闻|相關新聞|延伸阅读|延伸閱讀|推荐阅读|推薦閱讀|点击|點擊|订阅|訂閱|下载|下載|责任编辑|責任編輯|"
    r"广告|廣告|版权|版權|欢迎关注|歡迎關注|热门新闻|熱門新聞|要看最快"
    r")",
    re.I,
)


def strip_boilerplate(text: str, title: str = "") -> str:
    """去掉“阅读更多 / 订阅 / 版权”这类短行、重复行和与标题相同的行，保留段落换行。"""
    title_key = " ".join((title or "").split()).lower()
    seen: set[str] = set()
    out: list[str] = []
    for raw in (text or "").splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        key = line.lower()
        if key in seen or (title_key and key == title_key):
            continue
        if len(line) < 200 and _BOILERPLATE.match(line):
            continue
        seen.add(key)
        out.append(line)
    return "\n".join(out)


def make_record(*, url: str, title: str, text: str, outlet: str, feed: str, source_tag: str,
                published_at: str | None, text_kind: str, fetched_at: str | None = None,
                extra: dict | None = None) -> dict | None:
    """统一成一条语料记录；没有地址或没有任何文字的返回 None。"""
    title = " ".join((title or "").split())
    body = strip_boilerplate(text, title)
    if not url or not (body or title):
        return None
    if text_kind == "full" and len(body) < FULL_TEXT_MIN_CHARS:
        text_kind = "summary"
    rec = {
        "id": doc_id(url),
        "url": url,
        "title": title,
        "text": body,
        "language": detect_language(f"{title}\n{body}"),
        "outlet": outlet,
        "feed": feed,
        "source_tag": source_tag,
        "published_at": published_at,
        "fetched_at": fetched_at,
        "text_kind": text_kind,
        "chars": len(body),
    }
    if extra:
        rec.update(extra)
    return rec


def reclean(rec: dict) -> dict:
    """按当前清洗规则重洗一条已有记录（规则改了也不用重抓）；id 不变。"""
    body = strip_boilerplate(rec.get("text", ""), rec.get("title", ""))
    rec.update(text=body, chars=len(body), language=detect_language(f"{rec.get('title', '')}\n{body}"))
    return rec


def merge_records(existing: list[dict], new: list[dict]) -> tuple[list[dict], int]:
    """按规范地址去重合并：已有的在前且不被覆盖。返回 (合并结果, 新增条数)。"""
    out, seen = [], set()
    for rec in existing:
        key = normalize_url(rec.get("url", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(rec)
    added = 0
    for rec in new:
        key = normalize_url(rec.get("url", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(rec)
        added += 1
    return out, added


def import_store(store: dict) -> tuple[list[dict], Counter]:
    """旧选文库 → 语料记录。只收产品 RSS 源抓来的文章；返回 (记录, 跳过原因计数)。"""
    skipped: Counter = Counter()
    records = []
    arts = store.get("articles") or []
    if isinstance(arts, dict):  # 旧库按 id 存成字典
        arts = list(arts.values())
    for art in arts:
        src = art.get("source", "")
        url = art.get("url", "")
        if src not in STORE_OUTLETS:
            skipped["非 RSS 来源（用户自己的稿子）"] += 1
            continue
        if not url.startswith(("http://", "https://")):
            skipped["没有网址"] += 1
            continue
        full = art.get("full_text") or ""
        summary = art.get("summary") or ""
        is_full = bool(full) and full.strip() != summary.strip()
        rec = make_record(
            url=url, title=art.get("title", ""), text=full or summary,
            outlet=STORE_OUTLETS[src], feed=src, source_tag="rss-curator-store",
            published_at=art.get("published_at"), text_kind="full" if is_full else "summary",
            extra={"store_id": art.get("id")},
        )
        if rec is None:
            skipped["没有文字"] += 1
            continue
        records.append(rec)
    return records, skipped


_TDM_OPT_OUT = re.compile(r"(data[ -]?min(e|ing)|text and data mining)", re.I)


def robots_says_no_tdm(robots_text: str) -> bool:
    """robots.txt 注释里写明禁止数据挖掘（如 The Star）就整站不抓。"""
    return bool(_TDM_OPT_OUT.search(robots_text or "")) and "prohibit" in (robots_text or "").lower()


class RobotsGate:
    """按域名缓存 robots.txt，判断一个地址能不能抓。fetch(robots_url) -> (状态码, 文本)，可注入假的做单测。"""

    def __init__(self, user_agent: str, fetch, agents=ROBOT_AGENTS):
        self.user_agent = user_agent
        self.agents = (user_agent, *agents)
        self._fetch = fetch
        self._cache: dict[str, tuple[urllib.robotparser.RobotFileParser | None, str | None, float]] = {}
        self._lock = threading.Lock()

    def _load(self, base: str):
        try:
            status, text = self._fetch(base + "/robots.txt")
        except Exception as e:  # 拿不到 robots.txt 就保守地不抓
            return None, f"robots.txt 读取失败：{type(e).__name__}", 0.0
        rp = urllib.robotparser.RobotFileParser()
        if status in (401, 403):
            return None, f"robots.txt 返回 {status}", 0.0
        if status >= 500:
            return None, f"robots.txt 返回 {status}", 0.0
        if status >= 400:  # 404 等：没有 robots.txt，视为全部允许
            rp.parse([])
            return rp, None, 0.0
        if robots_says_no_tdm(text):
            return None, "robots.txt 声明禁止数据挖掘", 0.0
        rp.parse(text.splitlines())
        # 通配、本工具、Claude 系里谁写的 Crawl-delay 最长就按谁
        delays = [rp.crawl_delay(agent) for agent in ("*", *self.agents)]
        return rp, None, float(max((float(d) for d in delays if d), default=0.0))

    def check(self, url: str) -> tuple[bool, str | None, float]:
        """返回 (能否抓, 不能抓的原因, 该域名的 Crawl-delay 秒数)。"""
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        with self._lock:
            if base not in self._cache:
                self._cache[base] = self._load(base)
            rp, err, delay = self._cache[base]
        if rp is None:
            return False, err, delay
        for agent in self.agents:
            if not rp.can_fetch(agent, url):
                name = "通配规则 / 本工具 UA" if agent == self.user_agent else agent
                return False, f"robots.txt 禁止 {name}", delay
        return True, None, delay


class HostThrottle:
    """同一域名请求排队：两次之间至少隔 delay 秒。不同域名互不影响，可并行。"""

    def __init__(self, min_delay: float):
        self.min_delay = float(min_delay)
        self._next: dict[str, float] = defaultdict(float)
        self._delay: dict[str, float] = {}
        self._lock = threading.Lock()

    def set_delay(self, host: str, delay: float):
        with self._lock:
            self._delay[host] = max(self.min_delay, float(delay or 0))

    def wait(self, url: str):
        host = urlsplit(url).netloc.lower()
        with self._lock:
            delay = self._delay.get(host, self.min_delay)
            now = time.monotonic()
            slot = max(now, self._next[host])
            self._next[host] = slot + delay
        if slot > now:
            time.sleep(slot - now)


# ----------------------------------------------------------------- 联网部分

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_sources(feeds_path: Path, include_backend: bool | None = None) -> tuple[list[dict], dict]:
    import yaml

    cfg = yaml.safe_load(feeds_path.read_text(encoding="utf-8")) or {}
    defaults = cfg.get("defaults") or {}
    sources = []
    use_backend = cfg.get("include_backend_sources", True) if include_backend is None else include_backend
    if use_backend:
        backend_cfg = yaml.safe_load((BACKEND / "config" / "clients.yaml").read_text(encoding="utf-8")) or {}
        for s in backend_cfg.get("sources") or []:
            sources.append({"name": s["name"], "url": s["url"],
                            "outlet": STORE_OUTLETS.get(s["name"], s["name"])})
    sources.extend(cfg.get("sources") or [])
    # 同一个地址只抓一次：产品订阅的源和 feeds.yaml 里的重复时，用 feeds.yaml 那条（带媒体名）
    by_url: dict[str, dict] = {}
    for s in sources:
        by_url[s["url"]] = s
    sources = list(by_url.values())
    for s in sources:
        s.setdefault("max_results", defaults.get("max_results", 60))
    return sources, defaults


def _robots_fetcher(user_agent: str, throttle: HostThrottle):
    from app.download import bounded_get

    def fetch(robots_url: str):
        throttle.wait(robots_url)
        resp, content = bounded_get(robots_url, headers={"User-Agent": user_agent}, timeout=15,
                                    max_bytes=2 * 1024 * 1024)
        return resp.status_code, content.decode("utf-8", "replace")
    return fetch


class Blocked(Exception):
    """robots.txt 不许抓（含跳转后的地址）。"""


def gated_get(url: str, gate: RobotsGate, throttle: HostThrottle, *, user_agent: str, timeout: float,
              max_bytes: int, get=None):
    """GET 一个地址，自己跟跳转：每一跳都先过 robots.txt 和该域名的节流。

    返回 (最终地址, 状态码, 响应头, 正文 bytes)；某一跳被 robots.txt 禁止就抛 Blocked。
    get(url, headers, timeout, max_bytes) -> (resp, bytes) 可注入假的做单测。
    """
    from urllib.parse import urljoin

    if get is None:
        from app.download import bounded_get

        def get(u, headers, timeout, max_bytes):
            return bounded_get(u, headers=headers, timeout=timeout, max_bytes=max_bytes, allow_redirects=False)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        ok, why, delay = gate.check(current)
        if not ok:
            raise Blocked(why if current == url else f"跳转到 {urlsplit(current).netloc}：{why}")
        throttle.set_delay(urlsplit(current).netloc.lower(), delay)
        throttle.wait(current)
        resp, content = get(current, {"User-Agent": user_agent}, timeout, max_bytes)
        location = (getattr(resp, "headers", None) or {}).get("Location")
        if 300 <= resp.status_code < 400 and location:
            current = urljoin(current, location)
            continue
        return current, resp.status_code, dict(getattr(resp, "headers", None) or {}), content
    raise Blocked(f"跳转超过 {MAX_REDIRECTS} 次")


def _fetch_feed(src: dict, gate: RobotsGate, throttle: HostThrottle, timeout: int):
    """下载并解析 RSS，返回 (文章列表, 错误信息)。被 robots.txt 禁止抛 Blocked。"""
    import feedparser
    from app.ingest import _MAX_FEED_BYTES, articles_from_feed

    try:
        final, status, headers, content = gated_get(src["url"], gate, throttle, user_agent=CORPUS_UA,
                                                    timeout=max(timeout, 20), max_bytes=_MAX_FEED_BYTES)
    except Blocked:
        raise
    except Exception as e:
        return [], f"抓取异常：{e}"
    if status >= 400:
        return [], f"抓取异常：HTTP {status}"
    headers = {k.lower(): v for k, v in headers.items()}
    headers["content-location"] = final  # 相对链接按最终地址解析
    feed = feedparser.parse(content, response_headers=headers)
    return articles_from_feed(feed, src["name"], int(src.get("max_results", 60)))


def _fetch_body(url: str, gate: RobotsGate, throttle: HostThrottle, timeout: int) -> str | None:
    """抓一篇正文；被 robots.txt 禁止抛 Blocked，其他失败返回 None（回退摘要）。"""
    from app.fetch import _MAX_BYTES, extract_text

    try:
        final, status, _, content = gated_get(url, gate, throttle, user_agent=CORPUS_UA, timeout=timeout,
                                              max_bytes=_MAX_BYTES)
    except Blocked:
        raise
    except Exception:
        return None
    if status != 200 or not content:
        return None
    return extract_text(content, final)


def crawl_source(src: dict, gate: RobotsGate, throttle: HostThrottle, known: set[str],
                 timeout: int) -> tuple[list[dict], dict]:
    """抓一个源：robots 判定 → 拉 RSS → 逐篇抓正文（失败回退摘要）。返回 (记录, 本源报告)。"""
    name, url = src["name"], src["url"]
    report = {"name": name, "outlet": src.get("outlet", name), "url": url, "status": "ok",
              "reason": None, "entries": 0, "new": 0, "already_in_corpus": 0, "full_text": 0,
              "summary_only": 0, "robots_blocked_articles": 0, "languages": {}}
    try:
        articles, err = _fetch_feed(src, gate, throttle, timeout)
    except Blocked as e:
        report.update(status="skipped", reason=str(e))
        return [], report
    if err:
        report.update(status="failed", reason=err)
        return [], report
    report["entries"] = len(articles)
    records, langs = [], Counter()
    for art in articles:
        key = normalize_url(art.url)
        if key in known:
            report["already_in_corpus"] += 1
            continue
        try:
            body = _fetch_body(art.url, gate, throttle, timeout)
        except Blocked:
            report["robots_blocked_articles"] += 1
            continue
        kind = "full" if body and len(body) >= FULL_TEXT_MIN_CHARS else "summary"
        rec = make_record(url=art.url, title=art.title, text=body if kind == "full" else art.summary,
                          outlet=src.get("outlet", name), feed=name, source_tag="rss-fresh",
                          published_at=art.published_at, text_kind=kind, fetched_at=_now())
        if rec is None:
            continue
        known.add(key)
        records.append(rec)
        langs[rec["language"]] += 1
        report["full_text" if rec["text_kind"] == "full" else "summary_only"] += 1
    report["new"] = len(records)
    report["languages"] = dict(langs)
    return records, report


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, records: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _check_gitignored(path: Path):
    """语料目录必须被 git 忽略，否则拒绝写入。"""
    import subprocess

    try:
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", str(path)],
                           capture_output=True, timeout=10)
    except Exception:
        return  # 没有 git 的环境（如 Docker）不拦
    if r.returncode == 1:
        sys.exit(f"✗ {path} 没被 .gitignore 忽略。第三方文章不能进仓库，先把 evaluation/data/ 加进 .gitignore。")


def _merge_feed_reports(report_path: Path, fresh: list[dict]) -> list[dict]:
    """本次没跑的源沿用上次报告里的记录（--no-fetch / --only 不会把旧的抹掉）。"""
    by_name = {}
    try:
        for rep in json.loads(report_path.read_text(encoding="utf-8")).get("feeds") or []:
            by_name[rep["name"]] = rep
    except (OSError, ValueError, KeyError):
        pass
    for rep in fresh:
        rep["checked_at"] = _now()
        by_name[rep["name"]] = rep
    return sorted(by_name.values(), key=lambda r: r["name"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="建本地评测语料（evaluation/data/corpus.jsonl）")
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE,
                    help="旧选文库 store.json（只读）；也可以设环境变量 EVAL_STORE_PATH")
    ap.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    ap.add_argument("--no-fetch", action="store_true", help="不联网，只导入旧库")
    ap.add_argument("--only", action="append", default=[], help="只抓这些源（可重复）")
    ap.add_argument("--max-per-feed", type=int, default=None)
    ap.add_argument("--timeout", type=int, default=15, help="单篇正文下载总时长（秒）")
    args = ap.parse_args(argv)

    _check_gitignored(args.out)
    existing = [reclean(r) for r in read_jsonl(args.out)]
    print(f"已有语料 {len(existing)} 篇（{args.out}）")

    # 1 旧库导入
    store_records, store_skipped = [], Counter()
    if args.store and args.store.exists():
        store = json.loads(args.store.read_text(encoding="utf-8"))
        store_records, store_skipped = import_store(store)
        print(f"旧库：可导入 {len(store_records)} 篇；跳过 {dict(store_skipped) or 0}")
    elif args.store:
        print(f"旧库不存在，跳过：{args.store}")
    else:
        print("没给旧库位置（--store 或 EVAL_STORE_PATH），跳过导入；已有语料照常保留")
    merged, added_store = merge_records(existing, store_records)

    # 2 RSS 新抓
    feed_reports = []
    if not args.no_fetch:
        sources, defaults = load_sources(args.feeds)
        if args.only:
            sources = [s for s in sources if s["name"] in set(args.only)]
        if args.max_per_feed:
            for s in sources:
                s["max_results"] = min(int(s["max_results"]), args.max_per_feed)
        throttle = HostThrottle(float(defaults.get("min_delay_seconds", 1)))
        gate = RobotsGate(CORPUS_UA, _robots_fetcher(CORPUS_UA, throttle))
        known = {normalize_url(r["url"]) for r in merged}
        known_lock = threading.Lock()

        # 同一域名的源放一组顺序跑（共用节流），不同域名并行
        groups: dict[str, list[dict]] = defaultdict(list)
        for s in sources:
            groups[urlsplit(s["url"]).netloc.lower()].append(s)

        def run_group(group):
            out = []
            for s in group:
                with known_lock:
                    snapshot = set(known)
                recs, rep = crawl_source(s, gate, throttle, snapshot, args.timeout)
                with known_lock:
                    known.update(normalize_url(r["url"]) for r in recs)
                print(f"  {rep['name']:24s} {rep['status']:8s} 条目 {rep['entries']:3d} 新增 {rep['new']:3d}"
                      f"（正文 {rep['full_text']}，仅摘要 {rep['summary_only']}）"
                      + (f" — {rep['reason']}" if rep["reason"] else ""), flush=True)
                out.append((recs, rep))
            return out

        print(f"抓取 {len(sources)} 个源……")
        with ThreadPoolExecutor(max_workers=8) as ex:
            for result in ex.map(run_group, groups.values()):
                for recs, rep in result:
                    merged, n = merge_records(merged, recs)
                    rep["new"] = n
                    feed_reports.append(rep)

    write_jsonl(args.out, merged)

    by_tag = Counter(r["source_tag"] for r in merged)
    by_outlet = Counter(r["outlet"] for r in merged)
    by_lang = Counter(r["language"] for r in merged)
    by_kind = Counter(r["text_kind"] for r in merged)
    report = {
        "built_at": _now(),
        "total": len(merged),
        "added_this_run": len(merged) - len(existing),
        "added_from_store": added_store,
        "store_skipped": dict(store_skipped),
        "by_source_tag": dict(by_tag),
        "by_outlet": dict(by_outlet.most_common()),
        "by_language": dict(by_lang),
        "by_text_kind": dict(by_kind),
        "feeds": _merge_feed_reports(args.report, feed_reports),
    }
    in_corpus = Counter(r["feed"] for r in merged)
    for rep in report["feeds"]:
        rep["in_corpus"] = in_corpus.get(rep["name"], 0)  # 语料里来自该源的总数（含往次）
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n✓ 语料共 {len(merged)} 篇，本次新增 {report['added_this_run']} 篇 → {args.out}")
    print(f"  来源：{dict(by_tag)}")
    print(f"  语种：{dict(by_lang)}")
    print(f"  正文/摘要：{dict(by_kind)}")
    print(f"  媒体：{dict(by_outlet.most_common())}")
    print(f"  报告：{args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
