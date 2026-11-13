"""自研文本质量检测引擎（确定性规则层，零依赖、零外部服务）。

设计红线
--------
- 不接 GPTZero / ZeroGPT / Originality 这类第三方检测器，也不复刻它们的分数。
- 不承诺"保证过检测器"。这里做的是**文本质量诊断**：每条判断都必须落到
  具体句子上，说清为什么像 AI，并给出可以直接替换的改写建议。
- 规则层不调用任何 API，因此没有配置写作模型也能跑，`main.py` 里的模型层
  只负责在规则层结论之上补更好的替换句。

九个检测维度（与产品定义一一对应）
--------------------------------
1. uniform_rhythm      句长是否太均匀
2. template_opening    是否有万能开头
3. hollow_summary      是否有空洞总结
4. triadic             是否有三段式 / 排比式 AI 结构
5. buzzword            是否频繁使用套话（彰显、赋能、推动、生态、闭环、总体而言…）
6. prophecy            是否未卜先知
7. wheel_spinning      是否车轱辘话
8. no_facts            是否只有总结没有具体事实
9. unfounded_elevation 是否存在无依据升华

标定（2026-08）
--------------
权重和风险阈值不是拍脑袋定的，是用项目自己的语料量出来的，可用
`python3 tests/calibrate_detector.py` 复现：

- 语料：83 篇真实英文新闻（人写）vs 15 篇模型生成英文短文（构造标签）。
- 结果：均值差 31.5 分；阈值 32 上 AI 命中 80%、人写误报 5%。
- 每条规则按实测判别力（AI 触发率 − 人写触发率）分中英两套权重。英文里
  句长均匀（−13）、车轱辘话（−7）、套话（−2）判别力为负，权重压到很低——
  它们仍作为编辑提示展示，但不再往分数里灌噪音。

必须记住的边界
--------------
这个分数衡量的是**读起来多模板化**，不是**是不是 AI 写的**。标定里能直接
看到：模型写的事实密集稿（带公司名、数字、引述）得 0–8 分，这是正确行为；
人写的"清单体/建议体"专栏会被判中风险，因为它确实写在同一个模板化语域里。
AI 侧样本只有十几条且出自同一个模型，**阈值是临时的**，不能当准确率用。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 基础工具

_SENT_BOUNDARY = "\x00"
# 中文句末标点一律断句；英文 . ! ? 只有后面跟空白/引号/结尾才断，
# 避免切坏 GPT-5.5 / U.S. / 3.14 这类小数点、版本号、缩写。
_CJK_END_RE = re.compile(r"([。！？；])(?![」』”’\"])")
_EN_END_RE = re.compile(r"([.!?])(?=[\s\"'”’)]|$)")
_CJK_RE = re.compile(r"[㐀-鿿]")


def split_sentences(text: str) -> list[str]:
    """按句末标点切句，保留标点。空白/纯换行不单独成句。"""
    out: list[str] = []
    for line in (text or "").replace("\r", "").split("\n"):
        marked = _CJK_END_RE.sub(r"\1" + _SENT_BOUNDARY, line)
        marked = _EN_END_RE.sub(r"\1" + _SENT_BOUNDARY, marked)
        for piece in marked.split(_SENT_BOUNDARY):
            s = piece.strip()
            if s:
                out.append(s)
    return out or ([text.strip()] if (text or "").strip() else [])


def split_paragraph_sentences(text: str) -> list[dict]:
    """切句并记录段落序号 —— 万能开头只在段首成立，需要段落信息。"""
    items: list[dict] = []
    idx = 0
    for para_no, para in enumerate((text or "").replace("\r", "").split("\n")):
        if not para.strip():
            continue
        for pos, sent in enumerate(split_sentences(para)):
            items.append({"index": idx, "para": para_no, "pos_in_para": pos, "text": sent})
            idx += 1
    return items


def is_cjk_text(text: str) -> bool:
    """正文是否以中文为主（决定用中文规则表还是英文规则表）。"""
    cjk = len(_CJK_RE.findall(text or ""))
    letters = len(re.findall(r"[A-Za-z]", text or ""))
    return cjk >= max(10, letters * 0.2)


def _clen(s: str) -> int:
    """有效长度：中文按字，英文按词，两种语言的句长可比。"""
    if is_cjk_text(s):
        return len(re.sub(r"\s", "", s))
    return max(1, len(s.split()))


# ---------------------------------------------------------------- 规则词表

RULES = {
    "uniform_rhythm": ("句长过于均匀", "Uniform sentence rhythm"),
    "template_opening": ("万能开头", "Template opening"),
    "hollow_summary": ("空洞总结", "Hollow summary"),
    "triadic": ("三段式 / 排比结构", "Triadic / parallel structure"),
    "buzzword": ("套话堆砌", "Buzzword stuffing"),
    "prophecy": ("未卜先知", "Unfounded prediction"),
    "wheel_spinning": ("车轱辘话", "Circular repetition"),
    "no_facts": ("只有总结没有具体事实", "Judgement without facts"),
    "unfounded_elevation": ("无依据升华", "Unfounded elevation"),
}

# 每条规则对总分的权重（命中密度 × 权重 = 扣分）。
#
# 权重不是拍脑袋定的，是拿标定语料量出来的：tests/calibrate_detector.py 会算出
# 每条规则在「AI 文本」与「人写文本」上的触发率之差（判别力）。中英两套语料的
# 结论差别很大，所以分开配：英文里句长均匀、套话、车轱辘话判别力为负，
# 权重压到很低——它们仍然作为编辑提示展示，但不再往 AI 腔分数里灌噪音。
RULE_WEIGHTS = {
    "template_opening": 16.0,
    "hollow_summary": 13.0,
    "unfounded_elevation": 13.0,
    "triadic": 11.0,
    "buzzword": 10.0,
    "prophecy": 10.0,
    "wheel_spinning": 12.0,
    "uniform_rhythm": 10.0,
    "no_facts": 18.0,
}

# 英文权重（2026-08 标定：83 篇真实英文报道 vs 15 篇模型生成英文稿，报告见 README）。
# 括号内是实测判别力＝AI 触发率 − 人写触发率。2026-11-12 用 82 vs 14 篇复跑，方向一致。
# 中文侧没有人写语料，RULE_WEIGHTS 还没标定。
RULE_WEIGHTS_EN = {
    "no_facts": 30.0,             # +72  最强信号
    "triadic": 18.0,              # +48
    "hollow_summary": 16.0,       # +29
    "template_opening": 14.0,     # +11
    "unfounded_elevation": 10.0,  # +4
    "buzzword": 4.0,              # −2（收紧成"≥2 个才算"后保留低权重）
    "prophecy": 4.0,              # ≈0   语料里几乎不触发，留低权重
    "uniform_rhythm": 2.0,        # −13  英文句长方差天然小
    "wheel_spinning": 3.0,        # −7   只保留强分支（近乎原样复述）
}

# 万能开头：只在段首/首句成立。命中后建议直接从事件写起。
_OPENING_ZH = [
    r"^在当今[^，。]{0,12}[，,]", r"^当今[^，。]{0,10}[，,]", r"^在这个[^，。]{0,14}[，,]",
    r"^随着[^，。]{0,20}(的)?(发展|推进|普及|深入|到来|兴起|成熟)[^，。]{0,6}[，,]",
    r"^伴随着[^，。]{0,20}[，,]", r"^近年来[，,]?", r"^近段时间以来[，,]?",
    r"^众所周知[，,]", r"^不可否认[，,]", r"^毋庸置疑[，,]", r"^无可否认[，,]",
    r"^放眼(全球|未来|当下|整个)[^，。]{0,12}[，,]",
    r"^在[^，。]{0,18}(背景|大潮|浪潮|时代)下[，,]",
    r"^当我们(谈到|谈及|说起|回顾)[^，。]{0,16}[，,]",
]
_OPENING_EN = [
    r"^in today'?s\b", r"^in the (modern|current|digital) (era|age|world)\b",
    r"^with the rapid (development|growth|rise|advancement)\b",
    r"^in recent years\b", r"^it is (well[- ]known|no secret) that\b",
    r"^in an era (where|of)\b", r"^as we (navigate|move|look)\b",
    r"^in the ever[- ]evolving\b",
    # 下面这些取自实测的模型输出（见 tests/calibrate_detector.py 的语料）
    r"^as \d{4} (unfolds|approaches|begins|draws)\b",
    r"^in an increasingly \w+ (world|market|landscape|environment)\b",
    r"^(today|now)[,，] (more than ever|businesses|companies|organizations)\b",
    r"^the (rise|emergence|advent) of \w+ has\b",
    r"^gone are the days\b", r"^whether you'?re a\b",
    r"^in the world of \w+\b", r"^when it comes to \w+[, ]",
]

# 空洞总结连接词：命中且该句没有任何具体事实时判定为空洞。
_SUMMARY_ZH = ["总体而言", "综上所述", "总而言之", "总的来说", "由此可见", "不难看出",
               "归根结底", "一言以蔽之", "可以说", "换句话说", "简而言之", "总结来说"]
_SUMMARY_EN = ["in conclusion", "overall,", "all in all", "to sum up", "in summary",
               "ultimately,", "in essence", "at the end of the day", "in short",
               "the bottom line is", "taken together"]

# 无依据升华：把事实拔高成意义，且句中没有具体事实支撑。
_ELEVATION_ZH = ["意味着", "标志着", "彰显了", "彰显出", "彰显", "体现了", "折射出", "映射出",
                 "背后是", "本质上是", "预示着", "象征着", "代表着", "见证了", "开启了新",
                 "翻开了新", "具有里程碑意义", "具有深远意义", "重要意义"]
_ELEVATION_EN = ["signals a", "marks a turning point", "underscores the", "highlights the importance",
                 "is a testament to", "speaks volumes", "represents a paradigm",
                 "reflects a broader", "points to a larger", "is more than just",
                 "ushers in", "heralds a new",
                 # 只保留在标定语料的 AI 文本里真实出现过的；其余"听起来很 AI"
                 # 但在人写文本里出现更多的措辞已撤回。
                 "the bottom line", "the key to success is", "is only as good as"]

# 未卜先知：对未来下断言，且没有引用来源。
_PROPHECY_ZH = ["必将", "势必", "终将", "注定", "毫无疑问", "无疑将", "可以预见", "不出意外",
                "必然会", "一定会", "势必会", "大概率", "未来将", "将会彻底", "有望彻底"]
_PROPHECY_EN = ["will undoubtedly", "is bound to", "is set to revolutionize", "will surely",
                "there is no doubt", "is poised to transform", "will inevitably",
                # 注：曾试过再扩一批"听起来很 AI"的措辞（is poised to / will be left
                # behind / in the years ahead …），但在标定语料上它们在 AI 文本里
                # 出现 0 次、在人写文本里出现 2 次——没有证据支持，已撤回。
                ]
# 有出处的预测不算未卜先知（原文本来就在引用别人的判断）。
_ATTRIBUTION_ZH = ["据", "表示", "认为", "预计", "预测", "称", "报告显示", "研究显示", "指出"]
_ATTRIBUTION_EN = ["according to", "said", "says", "expects", "forecast", "estimates", "report"]

# 套话 → 可直接替换的具体说法。值为 (替换词, 为什么要换)。
BUZZWORDS_ZH: dict[str, tuple[str, str]] = {
    "赋能": ("帮", "空动词，没说清是谁让谁能做什么"),
    "彰显": ("说明", "评价性套话，原文通常没有这个判断"),
    "推动": ("带动", "空动词，应写清具体做了什么"),
    "助力": ("帮", "公关腔空动词"),
    "打造": ("做", "公关腔空动词"),
    "引领": ("带头", "评价性套话"),
    "重塑": ("改变", "夸张动词"),
    "闭环": ("完整流程", "行业黑话"),
    "抓手": ("办法", "行业黑话"),
    "沉淀": ("积累", "行业黑话"),
    "生态": ("相关的产品和公司", "抽象黑话，应点名具体对象"),
    "格局": ("局面", "抽象套话"),
    "维度": ("方面", "抽象套话"),
    "全面提升": ("提升", "程度副词灌水，应写提升了多少"),
    "深刻改变": ("改变", "程度副词灌水"),
    "至关重要": ("很重要", "评价性套话"),
    "不可或缺": ("少不了", "评价性套话"),
    "日益": ("越来越", "书面套话"),
    "持续": ("一直", "书面套话"),
    "数字化转型": ("上线新系统", "抽象口号，应写具体做了什么"),
    "降本增效": ("省钱、提效", "公关缩写"),
    "新篇章": ("新阶段", "口号式表达，通常可直接删"),
    "新高度": ("新水平", "口号式表达"),
    "值得注意的是": ("", "填充短语，删掉不影响信息"),
    "众所周知": ("", "填充短语，删掉不影响信息"),
    "总体而言": ("", "总结填充词，删掉不影响信息"),
    "在一定程度上": ("", "模糊限定词，删掉不影响信息"),
    "从某种意义上说": ("", "模糊限定词，删掉不影响信息"),
}
BUZZWORDS_EN: dict[str, tuple[str, str]] = {
    "leverage": ("use", "hollow corporate verb"),
    "empower": ("let", "hollow corporate verb"),
    "unlock": ("open up", "marketing verb"),
    "seamless": ("smooth", "marketing adjective"),
    "robust": ("solid", "marketing adjective"),
    "cutting-edge": ("new", "marketing adjective"),
    "game-changer": ("big change", "marketing cliché"),
    "delve into": ("look at", "AI-typical verb"),
    "navigate": ("handle", "AI-typical verb"),
    "foster": ("build", "AI-typical verb"),
    "landscape": ("market", "abstract noun"),
    "ecosystem": ("the companies and products around it", "abstract noun"),
    "furthermore": ("", "connector stuffing; delete"),
    "moreover": ("", "connector stuffing; delete"),
    "it's worth noting that": ("", "filler phrase; delete"),
    "in the realm of": ("in", "filler phrase"),
    "harness": ("use", "marketing verb"),
    "streamline": ("simplify", "marketing verb"),
    "transformative": ("big", "marketing adjective"),
    "paradigm shift": ("big change", "marketing cliché"),
    "at the forefront of": ("leading", "marketing cliché"),
    "plays a crucial role": ("matters", "evaluative filler"),
    "significantly": ("", "degree filler; say how much instead"),
}

# 机械替换：把命中句直接改成可用的替换句（顺序敏感，先长后短）。
_MECH_SWAPS_ZH: list[tuple[str, str]] = [
    (r"^总体而言[，,]\s*", ""), (r"^综上所述[，,]\s*", ""), (r"^总而言之[，,]\s*", ""),
    (r"^总的来说[，,]\s*", ""), (r"^由此可见[，,]\s*", ""), (r"^不难看出[，,]\s*", ""),
    (r"^值得注意的是[，,]\s*", ""), (r"^众所周知[，,]\s*", ""), (r"^毋庸置疑[，,]\s*", ""),
    (r"^不可否认[，,]\s*", ""), (r"^简而言之[，,]\s*", ""), (r"^归根结底[，,]\s*", ""),
    (r"在一定程度上", ""), (r"从某种意义上说[，,]?", ""),
    (r"必将", "可能"), (r"势必会", "可能"), (r"势必", "可能"), (r"终将", "可能"),
    (r"毫无疑问[，,]?", ""), (r"无疑将", "可能"), (r"一定会", "可能会"), (r"必然会", "可能会"),
    (r"赋能", "帮"), (r"彰显了", "说明"), (r"彰显出", "说明"), (r"彰显", "说明"),
    (r"助力", "帮"), (r"打造", "做"), (r"引领", "带头"), (r"重塑", "改变"),
    (r"抓手", "办法"), (r"闭环", "完整流程"), (r"全面提升", "提升"), (r"深刻改变", "改变"),
    (r"至关重要", "很重要"), (r"不可或缺", "少不了"), (r"日益", "越来越"),
]
_MECH_SWAPS_EN: list[tuple[str, str]] = [
    (r"^In conclusion,\s*", ""), (r"^Overall,\s*", ""), (r"^All in all,\s*", ""),
    (r"^Furthermore,\s*", ""), (r"^Moreover,\s*", ""), (r"^It'?s worth noting that\s*", ""),
    (r"\bwill undoubtedly\b", "may"), (r"\bis bound to\b", "may"), (r"\bwill surely\b", "may"),
    (r"\bleverage\b", "use"), (r"\bempower\b", "let"), (r"\bdelve into\b", "look at"),
    (r"\bseamless\b", "smooth"), (r"\brobust\b", "solid"), (r"\bcutting-edge\b", "new"),
]

# 具体事实信号：数字、百分比、年份、引号、书名号、英文专有名词、货币。
_FACT_RE = re.compile(
    r"\d|[%％]|[「『“\"][^」』”\"]{2,}[」』”\"]|《[^》]{1,40}》|"
    r"(?<![A-Za-z])[A-Z][A-Za-z]{2,}(?![a-z]*\s(?:is|are|the))|[$€£¥￥]|"
    # 中文数字必须带量词/单位才算事实，避免"一些""一直"这类虚指被当成数据
    r"[一二三四五六七八九十百千万亿两半]+\s*"
    r"(?:年|月|日|天|周|季度|小时|分钟|秒|点|个|人|次|家|台|款|轮|成|倍|折|"
    r"元|美元|欧元|万|亿|分之|多岁|周岁)"
)


# 不含专有名词的事实信号：数字、百分比、引述、书名号、货币、中文数字+量词。
_FACT_NO_NAME_RE = re.compile(
    r"\d|[%％]|[「『“\"][^」』”\"]{2,}[」』”\"]|《[^》]{1,40}》|[$€£¥￥]|"
    r"[一二三四五六七八九十百千万亿两半]+\s*"
    r"(?:年|月|日|天|周|季度|小时|分钟|秒|点|个|人|次|家|台|款|轮|成|倍|折|"
    r"元|美元|欧元|万|亿|分之|多岁|周岁)"
)


def _has_fact(sentence: str) -> bool:
    """句子是否携带可核对的具体事实。

    句首大写词不算专有名词——否则每句英文的第一个词都会被误判成事实来源。
    """
    text = sentence or ""
    if not text:
        return False
    # 去掉句首的第一个词再找专有名词，其余信号（数字/引述/货币）在全句上找。
    body = re.sub(r"^[\"'“‘(\[]*\S+\s*", "", text, count=1)
    return bool(_FACT_RE.search(body) or _FACT_NO_NAME_RE.search(text))


def _strip_tail_punct(s: str) -> str:
    return re.sub(r"[。．.!！?？；;，,\s]+$", "", (s or "").strip())


def _short_clause(sentence: str, zh: bool) -> str:
    """从长句里取一个可用作短句的分句：跳过连接词开头，太短就换下一个分句。"""
    parts = [p.strip() for p in re.split(r"[，,；;]", _strip_tail_punct(sentence)) if p.strip()]
    if not parts:
        return _strip_tail_punct(sentence) + ("。" if zh else ".")
    lead = _SUMMARY_ZH + ["首先", "其次", "最后", "此外", "同时", "因此", "然而"] if zh else _SUMMARY_EN
    for part in parts:
        low = part if zh else part.lower()
        if any(low.startswith(x) for x in lead):
            continue
        if _clen(part) >= (6 if zh else 3):
            return part + ("。" if zh else ".")
    return parts[-1] + ("。" if zh else ".")


def _mech_rewrite(sentence: str, zh: bool) -> str:
    """机械改写：套用确定性替换表，得到一句可直接替换的候选。"""
    out = sentence
    for pattern, repl in (_MECH_SWAPS_ZH if zh else _MECH_SWAPS_EN):
        out = re.sub(pattern, repl, out)
    out = re.sub(r"[，,]\s*[，,]", "，" if zh else ", ", out)
    out = re.sub(r"^\s*[，,]\s*", "", out).strip()
    return out


# ---------------------------------------------------------------- 单条规则

def _hit(rule: str, quote: str, why: str, suggestion: str,
         severity: str = "medium", index: int | None = None,
         extra: dict | None = None) -> dict:
    item = {
        "rule": rule,
        "rule_label": RULES[rule][0],
        "rule_label_en": RULES[rule][1],
        "severity": severity,
        "quote": quote,
        "why": why,
        "suggestion": suggestion,
        "sentence_index": index,
    }
    if extra:
        item.update(extra)
    return item


def _check_template_opening(sents: list[dict], zh: bool) -> list[dict]:
    """万能开头：段首（或全文首句）套用与本文无关的通用开场。"""
    hits = []
    patterns = _OPENING_ZH if zh else _OPENING_EN
    for s in sents:
        if s["pos_in_para"] != 0:
            continue
        text = s["text"]
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if not m:
                continue
            rest = text[m.end():].strip(" ，,")
            # 开头从句常常不带逗号地铺陈半句，剩下的部分要再切到第一个逗号才是真正的主句。
            if not re.search(r"[，,]", m.group(0)):
                cut = re.match(r"[^，,]{0,70}[，,]\s*(.+)$", rest, re.S)
                if cut and len(cut.group(1).strip()) >= (8 if zh else 15):
                    rest = cut.group(1).strip()
            if rest and not zh:
                rest = rest[0].upper() + rest[1:]
            suggestion = rest if len(rest) >= 8 else text
            hits.append(_hit(
                "template_opening", text,
                (f"段首用了万能开头「{m.group(0).strip('，, ')}」——这句话换到任何一篇文章都成立，"
                 "读者第一眼就能感觉是模板。" if zh else
                 f"The paragraph opens with the all-purpose lead \"{m.group(0).strip()}\", "
                 "which would fit any article."),
                (f"删掉开头从句，直接从事件写起：{suggestion}" if zh else
                 f"Drop the lead-in and start from the event: {suggestion}"),
                severity="high", index=s["index"]))
            break
    return hits


def _check_uniform_rhythm(sents: list[dict], zh: bool) -> list[dict]:
    """句长过于均匀：连续 3 句以上长度几乎一样，是最容易被感知的机器节奏。"""
    if len(sents) < 3:
        return []
    lens = [_clen(s["text"]) for s in sents]
    hits = []
    # 英文句长按词数算，本来方差就小：实测 83 篇真实英文报道里 73% 会命中
    # 3 句同长这条口径 —— 判别力几乎为零。英文改成"连续 4 句且更紧的容差"。
    min_run = 3 if zh else 4
    tol_ratio = 0.18 if zh else 0.10
    tol_floor = 4 if zh else 2
    i = 0
    while i < len(lens) - (min_run - 1):
        j = i
        while j + 1 < len(lens):
            window = lens[i:j + 2]
            mean = sum(window) / len(window)
            if mean <= 0 or (max(window) - min(window)) > max(tol_floor, mean * tol_ratio):
                break
            j += 1
        run = j - i + 1
        if run >= min_run:
            block = sents[i:j + 1]
            longest = max(block, key=lambda s: _clen(s["text"]))
            head = _short_clause(longest["text"], zh)
            suggestion = (
                f"把这段里的「{longest['text']}」压成一句短判断，例如「{head}」，"
                "再把剩下的内容并进相邻句子，制造长短差。" if zh else
                f"Compress \"{longest['text']}\" into a short judgement such as \"{head}\" "
                "and merge the rest into a neighbouring sentence.")
            hits.append(_hit(
                "uniform_rhythm", block[0]["text"],
                (f"第 {i + 1}–{j + 1} 句连续 {run} 句长度都在 {min(lens[i:j+1])}–{max(lens[i:j+1])} "
                 "之间，几乎没有起伏；真人写作的句长是有突发性的。" if zh else
                 f"Sentences {i + 1}–{j + 1} all fall within {min(lens[i:j+1])}–{max(lens[i:j+1])} units — "
                 "no burstiness, which reads mechanical."),
                suggestion, severity="medium", index=block[0]["index"],
                extra={"run_length": run,
                       "run_sentences": [s["text"] for s in block]}))
            i = j + 1
        else:
            i += 1
    return hits


def _check_hollow_summary(sents: list[dict], zh: bool) -> list[dict]:
    """空洞总结：用总结连接词收尾，但整句没有任何新增事实。"""
    hits = []
    markers = _SUMMARY_ZH if zh else _SUMMARY_EN
    for s in sents:
        text = s["text"]
        low = text.lower()
        hit_marker = next((m for m in markers if (m in text if zh else m in low)), None)
        if not hit_marker or _has_fact(text):
            continue
        stripped = _mech_rewrite(text, zh)
        suggestion = (
            (f"这句没有新信息，直接删掉；确实要保留就写成：{stripped}"
             if len(stripped) >= 10 else "这句没有新信息，直接删掉。") if zh else
            (f"Delete it — it adds nothing. If you must keep it: {stripped}"
             if len(stripped) >= 10 else "Delete it — it adds no new information."))
        hits.append(_hit(
            "hollow_summary", text,
            (f"用了总结词「{hit_marker}」，但整句没有任何数字、时间、主体或引述，"
             "属于只有姿态没有信息的收尾句。" if zh else
             f"Uses the summary marker \"{hit_marker}\" but carries no number, date, name or quote."),
            suggestion, severity="high", index=s["index"]))
    return hits


def _check_triadic(sents: list[dict], zh: bool) -> list[dict]:
    """三段式 / 排比：三项并列与「不仅…更…」是最强的 AI 结构指纹。"""
    hits = []
    for s in sents:
        text = s["text"]
        low = text.lower()
        reason = ""
        suggestion = ""
        if zh:
            m_not_only = re.search(r"不仅(.{2,40}?)[，,]?\s*(而且|更是|更|还)(.{2,40})", text)
            m_but = re.search(r"不是(.{2,30}?)[，,]?\s*而是(.{2,40})", text)
            items = re.findall(r"[^，。；、]{1,14}(?:、[^，。；、]{1,14}){2,}", text)
            if m_not_only:
                reason = "「不仅…更…」是 AI 最高频的对仗句式，两句话被硬拼成一句。"
                suggestion = ("拆成两句：" + _strip_tail_punct(m_not_only.group(1)) + "。"
                              + _strip_tail_punct(m_not_only.group(3)) + "。")
            elif m_but:
                reason = "「不是…而是…」制造对仗，前半句往往是为了对仗才写的。"
                suggestion = "只保留后半句：" + _strip_tail_punct(m_but.group(2)) + "。"
            elif items:
                parts = items[0].split("、")
                reason = f"「{items[0]}」是三项以上并列，排比是最强的 AI 结构指纹。"
                suggestion = text.replace(items[0], "、".join(parts[:2]), 1)
            elif re.search(r"(既.{2,30}又.{2,30})", text):
                reason = "「既…又…」对仗句式，信息密度低。"
                suggestion = re.sub(r"既(.{2,30}?)[，,]?又", r"\1，也", text, count=1)
        else:
            m_not_only = re.search(r"not only (.{2,50}?),? but (also )?(.{2,50})", low)
            items = re.findall(r"(?:\w[\w\- ]{1,20}, ){2,}(?:and |or )\w[\w\- ]{1,20}", low)
            if m_not_only:
                reason = "\"Not only ... but also ...\" is a top AI sentence template."
                suggestion = ("Split into two sentences: " + _strip_tail_punct(m_not_only.group(1))
                              + ". " + _strip_tail_punct(m_not_only.group(3)) + ".")
            elif items:
                reason = f"\"{items[0]}\" is a three-item list — the strongest AI structural fingerprint."
                parts = [p.strip() for p in re.split(r",|\band\b|\bor\b", items[0]) if p.strip()]
                suggestion = text.replace(items[0], " and ".join(parts[:2]), 1)
        if reason:
            hits.append(_hit("triadic", text, reason, suggestion or text,
                             severity="medium", index=s["index"]))
    # 首先/其次/最后 跨句排比
    joined = " ".join(s["text"] for s in sents)
    if zh and re.search(r"首先", joined) and re.search(r"其次", joined) and re.search(r"(最后|再次)", joined):
        hits.append(_hit(
            "triadic", "首先…其次…最后…",
            "全文用「首先 / 其次 / 最后」搭骨架，这是提纲式生成留下的结构痕迹。",
            "去掉这三个序号词，让段落之间靠事实本身衔接。",
            severity="high", index=None))
    return hits


def _check_buzzword(sents: list[dict], zh: bool) -> list[dict]:
    """套话堆砌：彰显 / 赋能 / 推动 / 生态 / 闭环 / 总体而言 等。"""
    table = BUZZWORDS_ZH if zh else BUZZWORDS_EN
    hits = []
    for s in sents:
        text = s["text"]
        target = text if zh else text.lower()
        found = [w for w in table if w in target]
        if not found:
            continue
        # 英文商业报道本来就用 landscape / leverage / robust 这类词，单个不算堆砌；
        # 实测单个即触发时人写误报率 37%、AI 只有 25%，判别力是负的。
        if not zh and len(set(found)) < 2:
            continue
        found = sorted(set(found), key=lambda w: -len(w))[:4]
        detail = "；".join(f"「{w}」{table[w][1]}" for w in found) if zh else \
                 "; ".join(f"\"{w}\": {table[w][1]}" for w in found)
        hits.append(_hit(
            "buzzword", text,
            (f"这句命中 {len(found)} 个套话：{detail}。" if zh else
             f"{len(found)} buzzword(s) in this sentence: {detail}."),
            _mech_rewrite(text, zh),
            severity="high" if len(found) >= 2 else "medium", index=s["index"],
            extra={"words": found}))
    return hits


def _check_prophecy(sents: list[dict], zh: bool) -> list[dict]:
    """未卜先知：对未来下断言，且句子里没有任何出处。"""
    markers = _PROPHECY_ZH if zh else _PROPHECY_EN
    attribution = _ATTRIBUTION_ZH if zh else _ATTRIBUTION_EN
    hits = []
    for s in sents:
        text = s["text"]
        target = text if zh else text.lower()
        hit_marker = next((m for m in markers if m in target), None)
        if not hit_marker:
            continue
        if any(a in target for a in attribution):
            continue  # 有出处的预测是原文的，不是模型编的
        hits.append(_hit(
            "prophecy", text,
            (f"用「{hit_marker}」对未来下了确定性判断，句中没有任何出处，"
             "属于原文没有、模型自己加的预测。" if zh else
             f"\"{hit_marker}\" asserts a certain future with no source in the sentence."),
            _mech_rewrite(text, zh) if zh else _mech_rewrite(text, zh),
            severity="high", index=s["index"]))
    return hits


def _bigrams(text: str, zh: bool) -> set[str]:
    if zh:
        chars = re.sub(r"[^㐀-鿿A-Za-z0-9]", "", text)
        return {chars[i:i + 2] for i in range(len(chars) - 1)} or {chars}
    words = re.findall(r"[a-z]+", text.lower())
    return {" ".join(words[i:i + 2]) for i in range(len(words) - 1)} or set(words)


# 弱分支的相似度下限，见 _check_wheel_spinning 里的说明。
_WEAK_SIM_FLOOR = 0.09


def _shared_terms(a: str, b: str, zh: bool) -> list[str]:
    """两句共有的实词片段。中文取共同出现的 3-4 字串，英文取共同实词。"""
    if not zh:
        stop = {"the", "and", "for", "with", "that", "this", "from", "have", "has",
                "are", "was", "were", "will", "into", "their", "its", "but", "not",
                # 下面这些是实测里造成假阳性的高频泛词
                "your", "you", "when", "what", "which", "there", "here", "they", "them",
                "need", "needs", "want", "make", "makes", "take", "takes", "come", "comes",
                "more", "most", "much", "many", "some", "than", "then", "also", "just",
                "only", "even", "over", "about", "after", "before", "because", "while",
                "would", "could", "should", "often", "always", "never", "still", "very",
                "business", "company", "companies", "people", "time", "work", "years",
                "results", "success", "things", "something", "anything", "everything"}
        wa = {w for w in re.findall(r"[a-z]{4,}", a.lower()) if w not in stop}
        wb = {w for w in re.findall(r"[a-z]{4,}", b.lower()) if w not in stop}
        return sorted(wa & wb)
    ca = re.sub(r"[^㐀-鿿]", "", a)
    cb = re.sub(r"[^㐀-鿿]", "", b)
    grams_a = {ca[i:i + 3] for i in range(len(ca) - 2)}
    shared = sorted({g for g in grams_a if g in cb})
    # 去掉互相包含的碎片，只留代表性词块
    out: list[str] = []
    for g in shared:
        if not any(g != o and g in o for o in shared):
            out.append(g)
    return out


def _check_wheel_spinning(sents: list[dict], zh: bool) -> list[dict]:
    """车轱辘话：同一意思换个说法再说一遍。

    两层判定：
      强 —— 字符二元组重合度高（几乎原样复述）；
      弱 —— 共享多个实词块、长度相近，且两句都没有具体事实（换词重说一遍判断）。
    """
    hits = []
    grams = [_bigrams(s["text"], zh) for s in sents]
    flagged: set[int] = set()
    for i in range(len(sents)):
        if _clen(sents[i]["text"]) < 8:
            continue
        for j in range(i + 1, min(i + 7, len(sents))):
            if j in flagged or _clen(sents[j]["text"]) < 8:
                continue
            a, b = grams[i], grams[j]
            if not a or not b:
                continue
            sim = len(a & b) / len(a | b)
            terms = _shared_terms(sents[i]["text"], sents[j]["text"], zh)
            la, lb = _clen(sents[i]["text"]), _clen(sents[j]["text"])
            ratio = min(la, lb) / max(la, lb)
            strong = sim >= 0.5
            # 弱分支必须过一条相似度下限。实测：中文真实的"换词复述"重合度
            # 0.10–0.13，而英文新闻里靠 your/when/often 这类功能词凑出来的
            # 假阳性重合度是 0.00–0.09 —— 不设这条线，英文侧只误报不命中。
            # 弱分支只对中文开放。英文实测：AI 文本 0% 触发、人写新闻 16% 触发，
            # 判别力是负的——英文里反复出现同一批词是正常写法，不是车轱辘话。
            weak = (zh and sim >= _WEAK_SIM_FLOOR and len(terms) >= 2 and ratio >= 0.6
                    and not _has_fact(sents[i]["text"]) and not _has_fact(sents[j]["text"]))
            if not (strong or weak):
                continue
            shown = "、".join(terms[:4]) if zh else ", ".join(terms[:4])
            hits.append(_hit(
                "wheel_spinning", sents[j]["text"],
                ((f"和第 {i + 1} 句「{sents[i]['text']}」重合度 {round(sim * 100)}%，几乎是原样复述。"
                  if strong else
                  f"和第 {i + 1} 句「{sents[i]['text']}」共用「{shown}」，长度也接近，"
                  "两句都没有新事实——同一个判断换了个说法再说一遍。") if zh else
                 (f"{round(sim * 100)}% overlap with sentence {i + 1} \"{sents[i]['text']}\"."
                  if strong else
                  f"Shares \"{shown}\" with sentence {i + 1} at a similar length, and neither "
                  "adds a new fact — the same judgement restated.")),
                (f"删掉这句，信息已经在第 {i + 1} 句说过了；确实要保留就补上这句独有的事实。" if zh else
                 f"Delete it — sentence {i + 1} already says it, unless you can add a distinct fact."),
                severity="high" if strong else "medium", index=sents[j]["index"],
                extra={"duplicate_of": i + 1, "similarity": round(sim, 3),
                       "shared_terms": terms[:6]}))
            flagged.add(j)
            break
    return hits


def _check_unfounded_elevation(sents: list[dict], zh: bool) -> list[dict]:
    """无依据升华：把事实拔高成"意义"，但句中没有事实支撑。"""
    markers = _ELEVATION_ZH if zh else _ELEVATION_EN
    hits = []
    for s in sents:
        text = s["text"]
        target = text if zh else text.lower()
        hit_marker = next((m for m in markers if m in target), None)
        if not hit_marker or _has_fact(text):
            continue
        hits.append(_hit(
            "unfounded_elevation", text,
            (f"用「{hit_marker}」把内容拔高成意义，但这句里没有任何数字、时间、主体或引述做支撑，"
             "原文通常并没有下这个判断。" if zh else
             f"\"{hit_marker}\" elevates the material into significance with no fact in the sentence."),
            (f"删掉这句升华；要保留就改回原文事实，例如把「{hit_marker}」后面的评价换成原文写过的具体动作。"
             if zh else
             "Delete the elevation, or replace it with the concrete action the source actually reports."),
            severity="high", index=s["index"]))
    return hits


def _check_no_facts(sents: list[dict], zh: bool) -> list[dict]:
    """只有总结没有具体事实：全篇携带事实的句子占比过低。"""
    if len(sents) < 4:
        return []
    fact_sents = [s for s in sents if _has_fact(s["text"])]
    ratio = len(fact_sents) / len(sents)
    if ratio >= 0.25:
        return []
    abstract = [s for s in sents if not _has_fact(s["text"])]
    abstract.sort(key=lambda s: -_clen(s["text"]))
    samples = [s["text"] for s in abstract[:3]]
    return [_hit(
        "no_facts", samples[0] if samples else "",
        (f"全文 {len(sents)} 句里只有 {len(fact_sents)} 句带具体事实（数字/时间/主体/引述），"
         f"占比 {round(ratio * 100)}%。通篇是判断和评价，没有可核对的内容。" if zh else
         f"Only {len(fact_sents)} of {len(sents)} sentences carry a concrete fact "
         f"({round(ratio * 100)}%). The piece is judgement without checkable content."),
        ("把原文里的数字、时间、公司名、原话补回这些句子；补不上的就删掉，"
         "宁可短也不要留只有判断的段落。" if zh else
         "Put the source's numbers, dates, names and quotes back into these sentences; "
         "delete what you cannot ground."),
        severity="high", index=None,
        extra={"fact_ratio": round(ratio, 3),
               "fact_sentences": len(fact_sents),
               "abstract_samples": samples})]


# ---------------------------------------------------------------- 汇总打分

def _signals(text: str, sents: list[dict], zh: bool) -> dict:
    """基础文本信号：句长突发性、事实密度、连接词密度、词汇多样性。"""
    lens = [_clen(s["text"]) for s in sents]
    if len(lens) >= 2:
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        burstiness = round((var ** 0.5) / mean, 3) if mean else 0.0
        avg_len = round(mean, 1)
    else:
        burstiness, avg_len = 0.0, float(lens[0]) if lens else 0.0
    n_chars = max(1, len(re.sub(r"\s", "", text)))
    connectors = (["因此", "所以", "然而", "但是", "而且", "并且", "此外", "同时", "总之",
                   "综上", "首先", "其次", "再次", "最后", "从而", "进而", "于是"] if zh else
                  ["however", "therefore", "moreover", "furthermore", "meanwhile",
                   "overall", "thus", "additionally"])
    target = text if zh else text.lower()
    conn_hits = sum(target.count(c) for c in connectors)
    tokens = list(re.sub(r"[^㐀-鿿]", "", text)) if zh else re.findall(r"[a-z]+", text.lower())
    fact_sents = sum(1 for s in sents if _has_fact(s["text"]))
    return {
        "sentence_count": len(sents),
        "char_count": n_chars,
        "avg_sentence_length": avg_len,
        "burstiness": burstiness,
        "connector_density": round(conn_hits / n_chars * 100, 2),
        "ttr": round(len(set(tokens)) / max(1, len(tokens)), 3),
        "fact_sentence_ratio": round(fact_sents / max(1, len(sents)), 3),
    }


def _confidence(signals: dict) -> tuple[str, str]:
    """可信度：样本越短，规则统计越不稳，必须如实降级。"""
    chars, sents = signals["char_count"], signals["sentence_count"]
    if chars >= 400 and sents >= 8:
        return "high", "文本长度和句数足够，规则统计稳定"
    if chars >= 150 and sents >= 4:
        return "medium", "文本偏短，句长类信号参考价值有限"
    return "low", "文本太短，只有词表类信号可靠，节奏与事实密度不可信"


def scan(text: str, lang: str | None = None) -> dict:
    """跑完九条规则，返回 AI 腔指纹分、自然度、风险等级、可信度和逐句证据。"""
    text = (text or "").strip()
    zh = is_cjk_text(text) if lang is None else (lang != "en")
    sents = split_paragraph_sentences(text)
    signals = _signals(text, sents, zh)

    hits: list[dict] = []
    hits += _check_template_opening(sents, zh)
    hits += _check_uniform_rhythm(sents, zh)
    hits += _check_hollow_summary(sents, zh)
    hits += _check_triadic(sents, zh)
    hits += _check_buzzword(sents, zh)
    hits += _check_prophecy(sents, zh)
    hits += _check_wheel_spinning(sents, zh)
    hits += _check_unfounded_elevation(sents, zh)
    hits += _check_no_facts(sents, zh)

    # 扣分 = 每条规则的命中密度 × 权重。密度按句数归一，长文不会因为句多被重复罚。
    n = max(1, len(sents))
    by_rule: dict[str, int] = {}
    for h in hits:
        by_rule[h["rule"]] = by_rule.get(h["rule"], 0) + 1
    weights = RULE_WEIGHTS if zh else RULE_WEIGHTS_EN
    penalty = 0.0
    for rule, count in by_rule.items():
        if rule == "no_facts":                 # 文档级规则：命中即满额扣分
            penalty += weights[rule]
            continue
        density = min(1.0, count / max(2.0, n * 0.35))
        penalty += weights[rule] * density
    # 节奏辅助信号：突发性过低单独加罚（即使没触发连续均匀段）。
    # 英文句长按词数算、方差天然小，这条辅助罚在英文上只会抬高人写文本的分，
    # 所以只对中文生效。
    if zh and signals["sentence_count"] >= 4 and signals["burstiness"] < 0.22:
        penalty += (0.22 - signals["burstiness"]) / 0.22 * 8.0

    ai_pattern_score = int(max(0, min(100, round(penalty))))
    naturalness_pct = 100 - ai_pattern_score
    # 风险档按语言分。英文的分数天然比中文低（英文规则里只有四条有判别力），
    # 用中文的 60 分门槛时 high 档在英文上永远触发不了。
    # 依据（tests/calibrate_detector.py，2026-08）：人写英文 n=83 最高 45 分，
    # 模型生成英文 n=15 均值 36.9、最高 54。所以英文 high 取 50、medium 取 32。
    # 样本量小，这两个数是**临时阈值**，语料变多后要重标。
    high_cut, mid_cut = (60, 32) if zh else (50, 32)
    risk_level = "high" if ai_pattern_score >= high_cut else ("medium" if ai_pattern_score >= mid_cut else "low")
    confidence, confidence_reason = _confidence(signals)

    order = {"high": 0, "medium": 1, "low": 2}
    hits.sort(key=lambda h: (order.get(h["severity"], 3), h["sentence_index"] if h["sentence_index"] is not None else 999))

    return {
        "engine": "renhua-rules-v1",
        "lang": "zh" if zh else "en",
        "ai_pattern_score": ai_pattern_score,
        "naturalness_pct": naturalness_pct,
        "risk_level": risk_level,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "signals": signals,
        "rule_hits": by_rule,
        "dimensions": [
            {"rule": rule, "label": RULES[rule][0], "label_en": RULES[rule][1],
             "hits": by_rule.get(rule, 0), "weight": RULE_WEIGHTS[rule]}
            for rule in RULES
        ],
        "hits": hits,
    }
