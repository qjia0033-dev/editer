"""Regression cases from the newsroom: check the headline and the current edit separately."""
import json
import pytest

from app import fact_check
from app.errors import RewriteValidationError
from app.services.rewrite_parse import ARTICLE_STRICT_KEYS, _parse_article_rewrite_json, published_date_words

SOURCE = "The retailer opened 12 stores in the third quarter. Revenue rose 18% and costs rose 9%."


def parse(title, body=SOURCE, *, date=None, source=SOURCE):
    raw = json.dumps({"suggested_title": title, "rewritten_text": body, "fact_anchors": ["12 stores"],
                      "omitted_facts": [], "editorial_review_notes": "",
                      "strict_self_check": dict.fromkeys(ARTICLE_STRICT_KEYS, True)})
    return _parse_article_rewrite_json(raw, source, reference_extra=published_date_words(date))


@pytest.mark.parametrize("title", ["Retailer opens 120 stores", "Revenue up 12%", "添了 18 家新店",
                                   "第四季度新开 12 家店"])
def test_wrong_headline_is_not_hidden_by_valid_body(title):
    with pytest.raises(RewriteValidationError, match="标题"):
        parse(title)


@pytest.mark.parametrize("title", ["Q3 sees 12 stores open", "第三季度新开 12 家店", "Revenue up 18 percent"])
def test_supported_headlines(title):
    assert not parse(title)["number_check"]["new"]


def test_headline_can_retain_a_fact_missing_in_body():
    check = parse("12 stores", "In the third quarter revenue rose 18% and costs rose 9%.")["number_check"]
    assert "12" not in check["dropped"]


@pytest.mark.parametrize("src, dst", [
    ("新开 12 家店", "增幅 12%"),
    ("增长 18%", "设立 18 家分店"),
    ("1,000,000,000", "1,000,000,001"),
    ("12,580.25", "12,580.26"),
    ("-3.2%", "3.2%"),
    ("利润率下降 8 个百分点", "新增 8 家店"),
])
def test_distinct_quantities(src, dst):
    result = fact_check.compare(src, dst)
    assert result["new"] and result["dropped"]


def test_separate_missing_quantities():
    assert fact_check.compare("12 stores, costs up 12%", "")["dropped"] == ["12", "12%"]


def test_date_only_justifies_a_date():
    date = "2026-11-15T00:00:00Z"
    for draft in ["KUALA LUMPUR, Nov 15 — ", "15 November 2026 — ", "2026年11月15日，", "2026-11-15 "]:
        assert not parse("Earnings", draft + SOURCE, date=date)["number_check"]["new"]
    for extra in ["Opened 15 stores.", "Nov 15 — Added 15 stores.", "Revenue grew 11%.", "Nov 16 — "]:
        with pytest.raises(RewriteValidationError):
            parse("Earnings", extra + SOURCE, date=date)


def test_exact_decimal_conversion():
    assert not fact_check.compare("1,234.50 million", "12.345 亿")["new"]


def test_month_as_modal_is_not_evidence():
    assert fact_check.compare("They may open stores", "They opened 5 stores")["new"] == ["5"]
