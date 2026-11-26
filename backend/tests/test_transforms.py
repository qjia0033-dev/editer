"""纯函数测试：数字核对、Markdown 转 HTML 和新闻稿字段。

    cd backend && .venv/bin/python -m pytest tests/test_transforms.py -q
"""
import pytest

from app import fact_check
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
