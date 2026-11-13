"""纯函数测试：数字核对、平台计数 / 检查 / 自动修复、Markdown 转 HTML、X 加权长度。

    cd backend && .venv/bin/python -m pytest tests/test_transforms.py -q
"""
import pytest

from app import fact_check, platforms as P
from app.publishers.base import md_to_html


# ----------------------------------------------------------------- fact_check.compare

def test_compare_catches_new_number():
    r = fact_check.compare("营收 7 亿美元，增长 18%。", "营收 7 亿美元，增长 18%，利润 3.2 亿。")
    assert r["new"] == ["3.2 亿"]
    assert r["dropped"] == []
    assert r["source_count"] == 2 and r["rewritten_count"] == 3


@pytest.mark.parametrize("src, dst", [
    ("营收 7 亿美元", "营收 700 百万美元"),           # 单位换算
    ("Revenue hit $1.5 billion", "营收 15 亿美元"),   # 跨语言
    ("增长 4.2%", "增长 4.2 个百分点"),               # 百分比和裸数互认
    ("卖了 1,200 件", "卖了 1200 件"),                # 千分位
])
def test_compare_equivalent_numbers_not_flagged(src, dst):
    r = fact_check.compare(src, dst)
    assert r["new"] == [] and r["dropped"] == []


def test_compare_reports_dropped_and_dedupes():
    r = fact_check.compare("卖了 1200 件，花了 3 天，又花了 3 天", "卖了 1200 件")
    assert r["new"] == []
    assert r["dropped"] == ["3"]


def test_compare_no_numbers():
    assert fact_check.compare("没有数字", "也没有") == {
        "source_count": 0, "rewritten_count": 0, "new": [], "dropped": []}


# ----------------------------------------------------------------- platforms.measure / x_weighted

@pytest.mark.parametrize("unit, text, want", [
    ("chars", "你好ab", 4),
    ("cjk_chars", "你好ab", 3),          # 汉字 1，其他 0.5 向上取整
    ("cjk_chars", "你好a", 3),
    ("cjk2", "你好ab", 6),               # 汉字 2，其他 1
    ("bytes", "你好ab", 8),              # UTF-8
    ("x_weighted", "你好ab", 6),
    ("words", "hello world 你好", 4),    # 英文按词，中文 1.5 字一个词
    ("chars", "", 0),
    ("bytes", None, 0),
])
def test_measure(unit, text, want):
    assert P.measure(unit, text) == want


@pytest.mark.parametrize("text, want", [
    ("a" * 10, 10),
    ("中" * 10, 20),
    ("看 https://example.com/very/long/path?x=1 吧", 2 + 1 + 23 + 1 + 2),  # 链接固定 23
    ("见 example.com", 2 + 1 + 23),                                        # 无协议域名也算链接
    ("https://example.com.", 23 + 1),                                      # 结尾标点不算进链接
    ("👍🏽", 2),                                                             # emoji + 肤色
    ("👨‍👩‍👧", 2),                                                             # ZWJ 组合
    ("🇲🇾", 2),                                                              # 国旗
    ("1️⃣", 2),                                                              # 键帽
    ("", 0),
])
def test_x_weighted(text, want):
    assert P.x_weighted(text) == want


# ----------------------------------------------------------------- platforms.check

def test_check_x_boundary():
    assert P.check("x", "", "中" * 140, [])["ok"] is True
    r = P.check("x", "", "中" * 141, [])
    assert r["ok"] is False
    assert r["limits"][0] == {"field": "body", "value": 282, "max": 280, "unit": "x_weighted", "ok": False}
    assert r["issues"][0]["type"] == "length"


def test_check_hashtag_range():
    ok = P.check("xiaohongshu", "标题", "正文", ["a", "b", "c"])
    assert ok["ok"] is True
    few = P.check("xiaohongshu", "标题", "正文", ["a"])
    assert few["ok"] is False and few["issues"][0]["type"] == "hashtags"


def test_check_does_not_modify_input():
    body = "全网最低价，绝对安全。"
    P.check("xiaohongshu", "t", body, [])
    assert body == "全网最低价，绝对安全。"


def test_check_unknown_platform_raises():
    with pytest.raises(KeyError):
        P.check("myspace", "", "x")


# ----------------------------------------------------------------- platforms.autofix

def test_autofix_softens_absolutes_and_normalizes_tags():
    title, body, tags, fixes = P.autofix("xiaohongshu", "全网最低价", "全网最低价，而且最好用。", ["#a", "b", "b"])
    assert title == "价格实惠"
    assert body == "价格实惠，而且很好用。"
    assert tags == ["#a", "#b"]
    kinds = [f["type"] for f in fixes]
    assert kinds.count("absolute") == 3 and "hashtags" in kinds


def test_autofix_keeps_legit_usage():
    text = "第一季度营收增长，最近发布了最新版本。你最好带伞出门。"
    _, body, _, fixes = P.autofix("xiaohongshu", "", text, [])
    assert body == text and fixes == []


def test_autofix_trims_hard_hashtag_limit():
    spec = P.PLATFORMS["xiaohongshu"]
    hi = spec["hashtags"][1]
    _, _, tags, fixes = P.autofix("xiaohongshu", "", "正文", [f"t{i}" for i in range(hi + 3)])
    assert len(tags) == hi
    assert any(f["type"] == "hashtags" and f["after"] == "" for f in fixes)


def test_autofix_drops_tags_where_platform_has_none():
    no_tags = next(k for k, s in P.PLATFORMS.items() if not s["hashtags"])
    _, _, tags, _ = P.autofix(no_tags, "", "正文", ["a", "b"])
    assert tags == []


def test_autofix_all_never_shortens_overlong_text():
    body = "中" * 500
    r = P.autofix_all("x", "", body)
    assert r["body"] == body  # 超长只报不删


# ----------------------------------------------------------------- md_to_html

def test_md_to_html_structure():
    md = "# 标题\n\n第一段 **加粗**\n第二行\n\n- 甲\n- 乙\n1. 丙\n\n### 小节"
    assert md_to_html(md) == (
        "<h2>标题</h2>\n"
        "<p>第一段 <strong>加粗</strong><br>第二行</p>\n"
        "<ul><li>甲</li><li>乙</li><li>丙</li></ul>\n"
        "<h3>小节</h3>")


def test_md_to_html_escapes_html():
    out = md_to_html("<script>alert(1)</script> & a")
    assert "<script>" not in out
    assert out == "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; a</p>"


@pytest.mark.parametrize("text", ["", None, "\n\n  \n"])
def test_md_to_html_empty(text):
    assert md_to_html(text) == ""


def test_md_to_html_list_then_paragraph():
    assert md_to_html("- 甲\n正文") == "<ul><li>甲</li></ul>\n<p>正文</p>"


def test_source_capacity_english_to_english_counts_words():
    """英文原文改写成英文稿：篇幅上限按词数，不按字符数（168 词的原文不能要求写 250 词）。"""
    from app.services.rewrite_parse import _length_violation, _source_capacity
    src = " ".join(["word"] * 168)
    assert _source_capacity(src, target_is_cjk=False) == int(168 * 1.2)
    assert _length_violation(src, "250-450 words", src) is None


def test_rss_summary_entities_are_decoded():
    from app.ingest import _strip_html
    assert _strip_html("<p>KUALA LUMPUR, Nov 12 &mdash; Revenue rose [&#8230;]</p>") == "KUALA LUMPUR, Nov 12 — Revenue rose […]"


def test_dateline_from_publish_date_is_not_an_invented_figure():
    """模型用提示词里的发布日期写电头（Nov 12），不算编造数字；日期不对照样拦。"""
    from app.fact_check import compare
    from app.services.rewrite_parse import published_date_words
    src = "The ringgit fell 0.22% to RM4.0817 against the US dollar."
    draft = "KUALA LUMPUR, Nov 12 — The ringgit fell 0.22% to RM4.0817 against the US dollar."
    assert compare(src, draft)["new"]                       # 只拿正文比：Nov、12 都算新增
    ref = src + "\n" + published_date_words("2026-11-12T10:30:00+00:00")
    assert compare(ref, draft)["new"] == []                 # 带上发布日期：通过
    assert compare(ref, draft.replace("Nov 12", "Nov 15"))["new"] == ["15"]  # 写错日期：照样拦
    assert published_date_words("") == "" and published_date_words("garbage") == ""


def test_publish_date_does_not_count_as_dropped_figure():
    """发布日期只用来判断有没有编造，不能让「原文数字漏写」的提示多出年份和日期。"""
    import json
    from app.services.rewrite_parse import ARTICLE_STRICT_KEYS, _parse_article_rewrite_json, published_date_words
    src = ("The ringgit fell 0.22% to RM4.0817 against the US dollar on Thursday, " * 6).strip()
    raw = json.dumps({"suggested_title": "Ringgit falls", "rewritten_text": src, "fact_anchors": ["fell 0.22%"],
                      "omitted_facts": [], "editorial_review_notes": "",
                      "strict_self_check": {k: True for k in ARTICLE_STRICT_KEYS}})
    out = _parse_article_rewrite_json(raw, src, "", reference_extra=published_date_words("2026-11-12T10:30:00Z"))
    assert out["number_check"]["new"] == [] and out["number_check"]["dropped"] == []
