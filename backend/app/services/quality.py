"""自然度信号、数字事实锚点（去 AI 味和文案矩阵共用）。"""
from __future__ import annotations
import re

from .. import fact_check, self_detector as detect_engine
from ..services.translate import _split_sentences


_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")


def _fact_anchor_warnings(original: str, rewritten: str, lang: str) -> list[str]:
    """本地事实锚点校验：原文出现过的数字必须以相同数值保留在改写稿里。

    按数值而不是字符串比对（见 app/fact_check.py），所以"1 billion → 10 亿"
    这种正常的跨语言写法不会被误报，编造出来的新数字才会被点名。
    """
    result = fact_check.compare(original, rewritten)
    out: list[str] = []
    for raw in result["dropped"]:
        out.append(f"Number from the original is missing in the rewrite: {raw}" if lang == "en"
                   else f"原文中的数字在改写稿里丢失或被改动：{raw}")
    for raw in result["new"]:
        out.append(f"The rewrite introduces a number not in the original: {raw}" if lang == "en"
                   else f"改写稿出现了原文没有的数字：{raw}")
    return out


def _findings_for_prompt(text: str, lang: str) -> list[dict]:
    """把自研检测的命中项做成提示词材料——改写时直接照着这张清单改。"""
    engine = detect_engine.scan(text, lang)
    out = []
    for hit in engine["hits"][:12]:
        if not hit.get("quote"):
            continue
        out.append({
            "sentence": hit["quote"],
            "problem": hit["rule_label"] if lang == "zh" else hit["rule_label_en"],
            "why": hit["why"],
            "suggested_fix": hit.get("suggestion_rule") or hit.get("suggestion") or "",
        })
    return out


# ------- 本地启发式自然度评分（零依赖，中英通用，用于改写前后量化对比）-------
# AI 腔套话黑名单：命中越多，套话密度越高。来自 research 结论 + Fable 蒸馏。
_AI_CLICHES_ZH = [
    "在当今", "在这个", "快速发展", "数字化时代", "值得注意的是", "众所周知",
    "不仅", "更是", "更", "赋能", "助力", "打造", "深刻地", "深刻改变", "重塑",
    "引领", "浪潮", "格局", "总体而言", "综上所述", "首先", "其次", "最后",
    "与此同时", "进一步", "从而", "因此", "随着", "为…提供", "在…过程中",
    "至关重要", "不可或缺", "日益", "持续", "全面提升", "有效", "显著",
    "为…注入", "开启…新篇章", "迈向", "构建", "生态", "闭环", "抓手", "维度",
]


_AI_CLICHES_EN = [
    "in today's", "in the ever-evolving", "rapidly evolving", "leverage", "unlock",
    "empower", "seamless", "delve", "furthermore", "moreover", "in conclusion",
    "it's worth noting", "landscape", "game-changer", "harness", "robust",
    "cutting-edge", "navigate", "tapestry", "realm", "testament", "foster",
]


_CONNECTORS_ZH = ["因此", "所以", "然而", "但是", "而且", "并且", "此外", "同时",
                  "总之", "综上", "首先", "其次", "再次", "最后", "从而", "进而", "于是"]


def _naturalness_signals(text: str, lang: str) -> dict:
    """零依赖启发式自然度信号。不是 AI 检测器，是给人看的改写前后对比刻度。

    - burstiness：句长标准差/均值（越高越像人：句子有长有短）
    - cliche_density：每百字命中 AI 套话数（越低越好）
    - connector_density：每百字连接词数（越低越好，AI 爱堆连接词）
    - ttr：词汇多样性 type-token ratio（越高越好）
    综合成 0-100 的 local_score，仅供参考，不承诺任何检测器结论。
    """
    stripped = re.sub(r"\s", "", text)
    n_chars = max(1, len(stripped))
    sentences = _split_sentences(text)
    lens = [len(re.sub(r"\s", "", s)) for s in sentences if s.strip()]
    if len(lens) >= 2:
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        burstiness = round((var ** 0.5) / mean, 3) if mean else 0.0
    else:
        burstiness = 0.0

    low = text.lower()
    cliches = _AI_CLICHES_ZH if lang == "zh" else _AI_CLICHES_EN
    cliche_hits = sum(low.count(c.lower()) for c in cliches)
    cliche_density = round(cliche_hits / n_chars * 100, 2)

    if lang == "zh":
        conn_hits = sum(text.count(c) for c in _CONNECTORS_ZH)
        tokens = list(re.sub(r"[^一-鿿]", "", text))  # 中文按字近似
    else:
        conn_hits = len(re.findall(r"\b(and|but|however|therefore|thus|moreover|furthermore|meanwhile|overall)\b", low))
        tokens = re.findall(r"[a-z]+", low)
    connector_density = round(conn_hits / n_chars * 100, 2)
    ttr = round(len(set(tokens)) / max(1, len(tokens)), 3)

    # 合成分：各信号归一后加权。刻度是启发式的，用来看"改了之后有没有变好"。
    burst_s = min(1.0, burstiness / 0.6)                 # 0.6 左右已是不错的突发性
    cliche_s = max(0.0, 1.0 - cliche_density / 4.0)      # 每百字 4 处套话即封顶扣分
    conn_s = max(0.0, 1.0 - connector_density / 5.0)
    ttr_s = min(1.0, ttr / (0.5 if lang == "zh" else 0.45))
    local_score = round((0.35 * burst_s + 0.3 * cliche_s + 0.2 * conn_s + 0.15 * ttr_s) * 100)
    return {
        "local_score": local_score,
        "burstiness": burstiness,
        "cliche_density": cliche_density,
        "cliche_hits": cliche_hits,
        "connector_density": connector_density,
        "ttr": ttr,
        "sentence_count": len(lens),
        "char_count": n_chars,
    }
