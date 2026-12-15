"""比对数值及其类型，提供原始写法供编辑回查。不会推断数字的主语或事件。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import re

# 量级以十进制位数表示。移动小数点不经过浮点或相对误差判断。
_POWERS = {
    "trillion": 12, "billion": 9, "million": 6, "thousand": 3,
    "万亿": 12, "十亿": 9, "百万": 6, "亿": 8, "万": 4, "千": 3,
    "bn": 9, "k": 3, "m": 6, "b": 9,
}
_SCALES = "|".join(_POWERS)
# 兼容既有规则：百分数和百分点归入比率组，不能拿门店数等裸数字作证据。
_PERCENT = r"[%％]|(?:个\s*)?百分点|percent(?:age)?(?:\s+points?)?\b|per\s+cent\b"
_NUM_RE = re.compile(
    r"(?<![\d.])(?P<digits>[−+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    rf"(?:[ \t]*(?P<scale>{_SCALES})(?![A-Za-z]))?"
    rf"(?:[ \t]*(?P<pct>{_PERCENT}))?", re.I,
)
_LIST_MARKER_RE = re.compile(r"(?m)^[ \t]*\d{1,2}[ \t]*[.、)）][ \t]+")
_QUARTER_RE = re.compile(
    r"(?<![a-z])Q([1-4])(?!\d)|第([一二三四1-4])季度|"
    r"\b(first|second|third|fourth)[ -]quarter\b|\b([1-4])(?:st|nd|rd|th)[ -]quarter\b", re.I
)
_ORDINALS = dict(zip(("first", "second", "third", "fourth", "一", "二", "三", "四"), "12341234"))
_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")
_MONTH_VALUE = {label.lower(): i for i, month in enumerate(_MONTHS, 1) for label in (month, month[:3])}
_MONTH_VALUE["sept"] = 9
_MONTH_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(_MONTH_VALUE) + r")(?![A-Za-z])", re.I
)


def _scaled_value(digits: str, scale: str | None) -> Decimal:
    value = Decimal(digits.replace(",", "").replace("−", "-"))
    if not scale:
        return value
    sign, coefficient, exponent = value.as_tuple()
    return Decimal((sign, coefficient, exponent + _POWERS[scale.lower()]))


def extract_numbers(text: str, skip_list_markers: bool = True) -> list[dict]:
    """按出现次序提取可核对的数字。只在有日期上下文时把英文月份算作数字。"""
    text = text or ""
    if skip_list_markers:
        text = _LIST_MARKER_RE.sub(lambda m: " " * len(m.group()), text)
    items = []
    for m in _MONTH_RE.finditer(text):
        if re.match(r"\.?\s+\d", text[m.end():m.end()+12]) or re.search(r"\d\s+$", text[max(0,m.start()-8):m.start()]):
            items.append((m.start(), m.group(), Decimal(_MONTH_VALUE[m.group().lower()]), "month"))
    for m in _QUARTER_RE.finditer(text):
        word = next(g for g in m.groups() if g).lower()
        items.append((m.start(), m.group(), Decimal(_ORDINALS.get(word, word)), "quarter"))
    text = _QUARTER_RE.sub(lambda m: " " * len(m.group()), text)
    for m in _NUM_RE.finditer(text):
        value = _scaled_value(m["digits"], m["scale"])
        kind = "pct" if m["pct"] else "num"
        if kind == "num" and re.match(r"[ \t]*月", text[m.end():m.end()+5]):
            kind = "month"
        items.append((m.start(), m.group(), value, kind))
    return [{"raw": raw, "value": value, "kind": kind, "offset": at} for at, raw, value, kind in sorted(items)]


def _key(item: dict):
    return item["kind"], item["value"]


def _missing(items, known) -> list[str]:
    missing = {}
    for item in items:
        key = _key(item)
        if key not in known:
            missing.setdefault(key, item["raw"])
    return list(missing.values())


def _publication_dates(text: str, published: date) -> list[tuple[int, int]]:
    """只豁免与发布日期相符的日期表达，不能用日、月、年来证明任意业务数字。"""
    y, m, d = published.year, published.month, published.day
    month = _MONTHS[m-1]
    name = rf"(?:{month}|{month[:3]}{'|Sept' if m == 9 else ''})\.?"
    # 年份显式出现时也必须匹配，不能把带错年份的日期部分吞掉。
    forms = (
        rf"{y}[-/]0?{m}[-/]0?{d}",
        rf"(?:{y}年)?0?{m}月0?{d}日",
        rf"{name}\s+0?{d}(?:,?\s+{y})?",
        rf"0?{d}\s+{name}(?:,?\s+{y})?",
    )
    return [m.span() for m in re.finditer(r"(?<![\dA-Za-z])(?:" + "|".join(forms) + r")(?![\dA-Za-z%％])", text, re.I)]


def check_article(source: str, title: str, body: str, published: date | None = None, *, evidence: bool = False) -> dict:
    """标题与正文分别标记新增值，合并评估遗漏。单次提取原文，按类型与精确值建立索引。"""
    src = _article_numbers(source, published)
    known = {_key(i) for i in src}
    headline = _article_numbers(title, published, headline=True)
    article = _article_numbers(body, published)
    # Only the body can use the publication date for a dateline absent from the source.
    filtered = [i for i in article if i["kind"] != "publication"]
    dst = headline + article
    result = {
        "source_count": len(src),
        "rewritten_count": len(dst),
        "new": _missing(headline + filtered, known),
        "title_new": _missing(headline, known),
        "body_new": _missing(filtered, known),
        "dropped": _missing(src, {_key(i) for i in dst}),
    }
    if evidence:
        result["evidence"] = _evidence(source, title, body, src, headline, article)
    return result


def compare(source: str, rewritten: str) -> dict:
    """保留既有正文比较接口。"""
    result = check_article(source, "", rewritten)
    return {k: result[k] for k in ("source_count", "rewritten_count", "new", "dropped")}


def _article_numbers(text, published, *, headline=False):
    """Keep a full date together so its day cannot match a store count in either direction."""
    spans = _publication_dates(text, published) if published else []
    if not spans:
        return extract_numbers(text, skip_list_markers=not headline)
    masked = list(text)
    dates = []
    for start, end in spans:
        masked[start:end] = " " * (end - start)
        dates.append({"kind": "publication", "value": published.isoformat(),
                      "raw": text[start:end], "offset": start})
    items = extract_numbers("".join(masked), skip_list_markers=not headline)
    return sorted(items + dates, key=lambda i: i["offset"])


def _evidence(source, title, body, src, headline, article):
    """Index every occurrence once. Offsets address the exact revision in UTF-16 code units."""
    from bisect import bisect_left

    groups = {}

    def add(field, text, items):
        # Browser slices count an astral character as two UTF-16 units.
        astral = [i for i, char in enumerate(text) if ord(char) > 0xFFFF]

        def span(start, end):
            return [start + bisect_left(astral, start), end + bisect_left(astral, end)]

        for item in items:
            raw, at = item["raw"], item["offset"]
            group = groups.setdefault(_key(item), {"label": raw, "kind": item["kind"],
                                                    "headline": [], "body": [], "source": []})
            group[field].append(span(at, at + len(raw)))
            if field == "body" and item["kind"] == "publication":
                group["published"] = item["value"]

    add("headline", title, headline)
    add("body", body, article)
    add("source", source, src)
    return {"source_text": source, "groups": list(groups.values())}
