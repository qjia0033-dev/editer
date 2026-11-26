"""evaluation/build_corpus.py 的纯函数单测。全部用合成数据，不联网、不读真实语料。"""
import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "evaluation" / "build_corpus.py"
_spec = importlib.util.spec_from_file_location("build_corpus", _PATH)
bc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bc)


def test_normalize_url_drops_tracking_and_fragment():
    a = bc.normalize_url("HTTPS://Example.COM/news/1/?utm_source=x&id=7#top")
    b = bc.normalize_url("https://example.com/news/1?id=7")
    assert a == b
    assert bc.doc_id("https://example.com/news/1?id=7&fbclid=abc") == bc.doc_id(b)


@pytest.mark.parametrize("text,lang", [
    ("合成样例：本地企业第三季净利增长，董事会宣布派息。", "zh"),
    ("Syarikat itu berkata keuntungan bersih meningkat kepada RM10 juta bagi tahun ini dan akan "
     "terus berkembang dengan sokongan kerajaan.", "ms"),
    ("The synthetic company said its net profit rose in the third quarter and it will pay a dividend.", "en"),
    ("", "unknown"),
])
def test_detect_language(text, lang):
    assert bc.detect_language(text) == lang


def test_strip_boilerplate_keeps_body_drops_noise():
    raw = ("Synthetic Title\n\nFirst real paragraph.\nRead more: other story\nFirst real paragraph.\n"
           "Baca juga: berita lain\n相关新闻：别的\n要看最快最熱資訊，請來Follow我們《合成日報》WhatsApp Channel.\nSecond real paragraph.\n© 2026 Synthetic Media")
    out = bc.strip_boilerplate(raw, "Synthetic Title")
    assert out == "First real paragraph.\nSecond real paragraph."


def test_make_record_downgrades_short_full_text():
    rec = bc.make_record(url="https://example.com/a", title="t", text="short body", outlet="O",
                         feed="f", source_tag="rss-fresh", published_at=None, text_kind="full")
    assert rec["text_kind"] == "summary"
    assert bc.make_record(url="", title="t", text="x", outlet="O", feed="f", source_tag="s",
                          published_at=None, text_kind="full") is None


def test_merge_keeps_existing_and_dedupes_by_url():
    old = [{"id": "keep", "url": "https://example.com/a"}]
    new = [{"id": "dup", "url": "https://example.com/a/?utm_medium=rss"},
           {"id": "fresh", "url": "https://example.com/b"}]
    merged, added = bc.merge_records(old, new)
    assert [r["id"] for r in merged] == ["keep", "fresh"]
    assert added == 1


def test_import_store_only_takes_rss_sources():
    synthetic_store = {"articles": [
        {"id": "s1", "title": "Synthetic A", "url": "https://example.com/a", "source": "cnbc-business",
         "published_at": "2026-01-01T00:00:00+00:00", "summary": "sum", "full_text": "body " * 200},
        {"id": "s2", "title": "用户自己的稿子", "url": "", "source": "粘贴导入", "full_text": "x"},
        {"id": "s3", "title": "Synthetic C", "url": "https://example.com/c", "source": "forbes-business",
         "summary": "only summary", "full_text": "only summary"},
    ]}
    recs, skipped = bc.import_store(synthetic_store)
    assert [r["store_id"] for r in recs] == ["s1", "s3"]
    assert recs[0]["text_kind"] == "full" and recs[1]["text_kind"] == "summary"
    assert recs[0]["outlet"] == "CNBC" and recs[0]["source_tag"] == "rss-curator-store"
    assert sum(skipped.values()) == 1


def test_robots_gate_rules():
    robots = {
        "https://open.example": (200, "User-agent: *\nDisallow: /private/\n"),
        "https://noclaude.example": (200, "User-agent: ClaudeBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
        "https://tdm.example": (200, "# Text and data mining is strictly prohibited\nUser-agent: *\nAllow: /\n"),
        "https://missing.example": (404, ""),
        "https://slow.example": (200, "User-agent: *\nCrawl-delay: 7\n"),
    }
    gate = bc.RobotsGate("Mozilla/5.0 synthetic", lambda u: robots[u.rsplit("/robots.txt", 1)[0]])
    assert gate.check("https://open.example/news/1")[0] is True
    assert gate.check("https://open.example/private/1")[0] is False
    ok, why, _ = gate.check("https://noclaude.example/x")
    assert not ok and "ClaudeBot" in why
    ok, why, _ = gate.check("https://tdm.example/x")
    assert not ok and "数据挖掘" in why
    assert gate.check("https://missing.example/x")[0] is True
    assert gate.check("https://slow.example/x")[2] == 7


def test_robots_gate_unreachable_is_conservative():
    def boom(_):
        raise OSError("synthetic")
    ok, why, _ = bc.RobotsGate("UA", boom).check("https://down.example/x")
    assert not ok and "读取失败" in why


def test_robots_gate_takes_longest_crawl_delay():
    robots = {
        "https://claude-slow.example": (200, "User-agent: *\nCrawl-delay: 2\n\nUser-agent: ClaudeBot\nCrawl-delay: 9\n"),
        "https://ua-slow.example": (200, "User-agent: newsroom-eval-corpus\nCrawl-delay: 5\n\nUser-agent: *\nCrawl-delay: 1\n"),
    }
    gate = bc.RobotsGate(bc.CORPUS_UA, lambda u: robots[u.rsplit("/robots.txt", 1)[0]])
    assert gate.check("https://claude-slow.example/x")[2] == 9
    assert gate.check("https://ua-slow.example/x")[2] == 5


class _Resp:
    def __init__(self, status, location=None):
        self.status_code = status
        self.headers = {"Location": location} if location else {}


def test_gated_get_checks_robots_on_every_redirect_hop():
    robots = {
        "https://feeds.example": (200, "User-agent: *\nAllow: /\n"),
        "https://open.example": (200, "User-agent: *\nAllow: /\n"),
        "https://closed.example": (200, "User-agent: ClaudeBot\nDisallow: /\n"),
    }
    gate = bc.RobotsGate(bc.CORPUS_UA, lambda u: robots[u.rsplit("/robots.txt", 1)[0]])
    throttle = bc.HostThrottle(0)
    routes = {
        "https://feeds.example/rss": _Resp(301, "https://open.example/rss.xml"),
        "https://open.example/rss.xml": _Resp(200),
        "https://feeds.example/to-closed": _Resp(302, "https://closed.example/a"),
        "https://feeds.example/loop": _Resp(302, "/loop"),
    }
    fetched = []

    def get(url, headers, timeout, max_bytes):
        fetched.append((url, headers["User-Agent"]))
        return routes[url], b"body" if routes[url].status_code == 200 else b""

    final, status, _, body = bc.gated_get("https://feeds.example/rss", gate, throttle, user_agent=bc.CORPUS_UA,
                                          timeout=5, max_bytes=100, get=get)
    assert (final, status, body) == ("https://open.example/rss.xml", 200, b"body")
    assert {ua for _, ua in fetched} == {"newsroom-eval-corpus/1.0"}       # 不冒充浏览器
    fetched.clear()
    with pytest.raises(bc.Blocked) as e:
        bc.gated_get("https://feeds.example/to-closed", gate, throttle, user_agent=bc.CORPUS_UA, timeout=5,
                     max_bytes=100, get=get)
    assert "closed.example" in str(e.value) and "ClaudeBot" in str(e.value)
    assert [u for u, _ in fetched] == ["https://feeds.example/to-closed"]   # 被禁的那一跳根本没请求
    with pytest.raises(bc.Blocked):
        bc.gated_get("https://feeds.example/loop", gate, throttle, user_agent=bc.CORPUS_UA, timeout=5,
                     max_bytes=100, get=get)


def test_no_personal_default_store_path():
    """旧库位置只从 --store / EVAL_STORE_PATH 来，脚本里不写本机绝对路径。"""
    assert "/Users/" not in _PATH.read_text(encoding="utf-8")
