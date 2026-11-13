"""数字事实校验：改写稿里的数字必须能在原文找到，不能凭空多出来。

为什么不能只做字符串比对
------------------------
原文英文、草稿中文时，"1 billion" 会被正常改写成"10 亿"——数字串完全不同，
但值是一样的。所以这里按**数值**比对：把中英文的量级词（k/m/bn/million/
billion 和 万/亿/百万/十亿）都归一成浮点数再比。这样：

  "1 billion" ≡ "10 亿" ≡ "1,000,000,000"     → 不算新增
  "$24,950"   ≡ "24950 美元"                   → 不算新增
  原文没有的 "3.2 亿"                           → 判定为新增数字（编造数据）

百分比单独成一类：4.2% 和 4.2 不是同一个事实。
"""
from __future__ import annotations

import re

# 量级词 → 倍数。先长后短匹配，避免 "billion" 被 "b" 抢先命中。
_SCALES: list[tuple[str, float]] = [
    ("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3),
    ("万亿", 1e12), ("十亿", 1e9), ("百万", 1e6), ("亿", 1e8), ("万", 1e4), ("千", 1e3),
    ("bn", 1e9), ("k", 1e3), ("m", 1e6), ("b", 1e9),
]
_SCALE_RE = "|".join(re.escape(s) for s, _ in _SCALES)
_NUM_RE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"      # 1,234,567 或 24950 或 4.2
    r"\s*(?:(" + _SCALE_RE + r")(?![A-Za-z]))?"            # 可选量级词（后面紧跟字母的不算：3.0 mounts 不是 3 百万）
    r"\s*([%％])?",                                        # 可选百分号
    re.IGNORECASE,
)
# 行首列表序号（"1." "2、" "3)"）不是事实数字，不参与新增判定。
_LIST_MARKER_RE = re.compile(r"(?m)^\s*\d{1,2}\s*[.、)）]\s")

# 英文月份 → 月份数字。跨语言改写时 "Nov" 会变成 "11 月"，两边要能对上。
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _scale_factor(word: str | None) -> float:
    if not word:
        return 1.0
    low = word.lower()
    for name, factor in _SCALES:
        if low == name.lower():
            return factor
    return 1.0


def extract_numbers(text: str, skip_list_markers: bool = True) -> list[dict]:
    """抽出文本里的数值事实。返回 [{raw, value, kind}]，kind 为 num / pct。"""
    text = text or ""
    skip_spans: list[tuple[int, int]] = []
    if skip_list_markers:
        skip_spans = [m.span() for m in _LIST_MARKER_RE.finditer(text)]

    out: list[dict] = []
    # 英文月份名在中文稿里会变成数字（Nov → 11 月），先按数值收进来，
    # 否则正常的日期翻译会被误判成"新增数字"。
    for name, number in _MONTHS.items():
        if re.search(r"(?<![A-Za-z])" + name + r"(?![A-Za-z])", text, re.IGNORECASE):
            out.append({"raw": name.title(), "value": float(number), "kind": "num"})
    for m in _NUM_RE.finditer(text):
        if any(a <= m.start(1) < b for a, b in skip_spans):
            continue
        digits = m.group(1).replace(",", "")
        try:
            value = float(digits)
        except ValueError:
            continue
        value *= _scale_factor(m.group(2))
        kind = "pct" if m.group(3) else "num"
        out.append({"raw": m.group(0).strip(), "value": value, "kind": kind})
    return out


def _same(a: float, b: float) -> bool:
    """数值相等：绝对量级下用相对误差，接近 0 时用绝对误差。"""
    if a == b:
        return True
    scale = max(abs(a), abs(b), 1.0)
    return abs(a - b) / scale < 1e-9


def compare(source: str, rewritten: str) -> dict:
    """比对原文与改写稿的数字。

    返回：
      new       改写稿里有、原文里找不到的数字 —— 编造数据，必须拦。
      dropped   原文里有、改写稿里没有的数字 —— 压缩改写时属正常取舍，作为提示。
    """
    src = extract_numbers(source)
    dst = extract_numbers(rewritten)

    def _match(item: dict, pool: list[dict]) -> bool:
        for other in pool:
            if item["kind"] == other["kind"] and _same(item["value"], other["value"]):
                return True
            # 百分比与裸数字互认一次：原文 "4.2%"、改写 "4.2 个百分点" 也算保住了
            if _same(item["value"], other["value"]):
                return True
        return False

    new = [i for i in dst if not _match(i, src)]
    dropped = [i for i in src if not _match(i, dst)]

    def _dedupe(items: list[dict]) -> list[str]:
        seen: set[float] = set()
        out: list[str] = []
        for i in items:
            if i["value"] in seen:
                continue
            seen.add(i["value"])
            out.append(i["raw"])
        return out

    return {
        "source_count": len(src),
        "rewritten_count": len(dst),
        "new": _dedupe(new),
        "dropped": _dedupe(dropped),
    }
