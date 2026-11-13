"""平台规格与硬规则：文案矩阵用。纯函数，不调用模型，可单测。

- 规格数据在 platforms_data.py；这里是逻辑与对外接口。
- PLATFORMS：每个平台的分类、字段、限制（硬上限/建议）、禁忌、写法要点、出处。
- check()：只检查、不改动，给出逐项上限与问题清单。只有 hard=True 的限制会报问题。
- autofix()：只做确定性修复（删引流、删链接、绝对化/促销用词换软、去 emoji 与非法字符）；
  超长不会自动截断——截断会砍掉意思，必须交给模型重写。
- limits_confidence：硬限制（不含话题个数）里最低的可信度，low 时界面显示“规则待核实”。
"""
from __future__ import annotations

import math

from .platforms_data import SPECS as _SPECS

import re

# 引流关键词：小红书等平台禁止的联系方式/站外导流说法。
_CONTACT_WORDS = (
    r"微信号|微信|V信|v信|加\s*[vV微]|(?<![A-Za-z])(?:vx|wx|VX|WX|Vx|Wx)(?=[^A-Za-z]|[A-Za-z]*\d|$)"
    r"|手机号|电话|邮箱|QQ|qq(?![A-Za-z])|私信我|戳我主页|淘宝|抖音|公众号|二维码"
)
_CONTACT_WORD_RE = re.compile(_CONTACT_WORDS)
_PHONE_CN_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_PHONE_MY_RE = re.compile(r"(?<!\d)01\d-?\d{7,8}(?!\d)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s，。！？、）)\]】」]+"
    r"|(?<![\w@.-])[A-Za-z0-9-]+\.(?:com|cn|net|org|io|co|my|app)\b(?:/[^\s，。！？、）)\]】」]*)?",
    re.I,
)

# 绝对化用词 → 软化说法。顺序即优先级（长的在前）。
# 每项：(正则, 替换)。用 lookahead/lookbehind 避开合法用法。
_ABSOLUTE_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"全网最低价?"), "价格实惠"),
    (re.compile(r"最低价"), "实惠"),
    (re.compile(r"第一品牌"), "知名品牌"),
    (re.compile(r"(?:全网|全国|全球|行业)第一(?![季次步天章个时名位期代])"), "领先"),
    (re.compile(r"最好用"), "很好用"),
    # "你最好带伞"里的最好是建议语气，不是绝对化
    (re.compile(r"最好(?![是先别不要能带提前还去来试做看用])"), "很好"),
    (re.compile(r"最强"), "很强"),
    (re.compile(r"最便宜"), "很实惠"),
    (re.compile(r"顶级"), "高端"),
    (re.compile(r"(?:100\s*[%％]|百分之百|百分百)(?=保证|有效|安全|放心|正品|成功|满意|治愈|无副作用)"), "尽量"),
    (re.compile(r"绝对(?![值不零路数])"), "很"),
    (re.compile(r"唯一的"), "少有的"),
    (re.compile(r"唯一(?![标识IDid性码键])"), "少有的"),
    (re.compile(r"国家级"), ""),
    (re.compile(r"万能"), "多用途"),
    (re.compile(r"(?:销量|品质|口碑|质量)第一"), "表现出色"),
    (re.compile(r"最佳(?![实化阵位拍档])"), "优选"),
    (re.compile(r"极致"), "出色"),
]

# 小红书正文里允许的话题标签格式
_TAG_CLEAN_RE = re.compile(r"^[#＃\s]+|\s+")



# 英文引流：WhatsApp 等
_CONTACT_EN_RE = re.compile(r"\bwhats\s?app\b|\bwa\.me\b|\btelegram\b|\bwechat\b|\bline\s?id\b", re.I)
# 英文促销/最高级（Amazon、Lazada、TikTok Shop 禁标题促销）
_PROMO_EN_RE = re.compile(
    r"\b(?:best[\s-]?sell(?:er|ing)|no\.?\s?1|cheapest|hot\s?sales?|free\s+shipping"
    r"|100\s?%\s*quality\s+guarantee[d]?|top[\s-]?rated|trending|\d{1,3}\s?%\s*off)\b|(?<!\w)#1(?!\d)",
    re.I,
)
# 医疗用语（《广告法》第十七条）
_MEDICAL_RE = re.compile(r"治疗|消炎|降血压|根治|祛痘|治愈|抗癌|退烧")
# 马来西亚：疗效宣称与清真字样（只检查，不自动改）
_MY_HEALTH_RE = re.compile(r"治愈|根治|疗效|\bcures?\b|\bcured\b|\bheals?\b|\bhealing\b", re.I)
_MY_HALAL_RE = re.compile(r"清真|\bhalal\b", re.I)
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍]")
_CJK_RE = re.compile(r"[㐀-鿿]")
_WIDE_RE = re.compile("[ᄀ-ᅟ⺀-鿿가-힯豈-﫿＀-｠￠-￦"
                      "\U0001F000-\U0001FAFF☀-➿⬀-⯿]")

_TAG_CLEAN_RE = re.compile(r"\s+")
_BULLET_LEAD_RE = re.compile(r"^[\s•·\-\*–—]+")

CHECKABLE = {"title", "body", "digest", "seo_title", "seo_description", "bullets", "bullets_each",
             "hashtags", "links"}
_CONF_RANK = {"low": 0, "medium": 1, "high": 2}
_FIELD_LABEL = {"title": "标题", "body": "正文", "digest": "摘要", "seo_title": "SEO 标题",
                "seo_description": "SEO 描述", "bullets": "卖点条数", "bullets_each": "单条卖点",
                "hashtags": "话题标签", "links": "链接数"}
_UNIT_LABEL = {"chars": "字", "cjk_chars": "字", "cjk2": "字符（汉字算 2）", "bytes": "字节",
               "x_weighted": "加权字符（中文算 2）", "words": "词", "items": "个"}


def measure(unit: str, text: str) -> int:
    """按平台口径数长度。"""
    text = text or ""
    if unit == "bytes":
        return len(text.encode("utf-8"))
    if unit == "cjk_chars":  # 汉字 1，其他 0.5，向上取整
        wide = len(_WIDE_RE.findall(text))
        return math.ceil(wide + (len(text) - wide) * 0.5)
    if unit == "cjk2":  # 汉字 2，其他 1（“60 字节 = 30 汉字”口径）
        wide = len(_WIDE_RE.findall(text))
        return len(text) - wide + wide * 2
    if unit == "x_weighted":
        return x_weighted(text)
    if unit == "words":
        cjk = len(_CJK_RE.findall(text))
        return len(re.findall(r"[A-Za-z0-9']+", _CJK_RE.sub(" ", text))) + math.ceil(cjk / 1.5)
    return len(text)


# X 计数（twitter-text v3）：只有这几段码位算 1，其余都算 2；一个 emoji 序列整体算 2；链接算 23
_X_LIGHT = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))
_X_EMOJI_ATOM = "[\u2600-\u27BF\u2B00-\u2BFF\U0001F000-\U0001FAFF](?:[\uFE0F\U0001F3FB-\U0001F3FF])*"
_X_EMOJI_RE = re.compile(
    "[\U0001F1E6-\U0001F1FF]{2}"                 # 国旗
    "|[0-9#*]\uFE0F?\u20E3"                      # 键帽 1️⃣
    f"|{_X_EMOJI_ATOM}(?:\u200D{_X_EMOJI_ATOM})*"  # ZWJ 组合、肤色、VS16
)
# X 的链接在第一个非 ASCII 字符处结束（中文紧贴链接时不会被吞进链接）
_X_URL_RE = re.compile(
    r"(?:https?://|www\.)[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+"
    r"|(?<![\w@.-])[A-Za-z0-9-]+\.(?:com|cn|net|org|io|co|my|app)\b(?:/[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*)?",
    re.I,
)
_X_URL_TAIL = ".,;:!?'\")]"


def _x_char_weight(ch: str) -> int:
    cp = ord(ch)
    return 1 if any(a <= cp <= b for a, b in _X_LIGHT) else 2


def x_weighted(text: str) -> int:
    """按 twitter-text v3 规则算 X 的加权长度。"""
    total, pos = 0, 0
    for m in _X_URL_RE.finditer(text):
        url = m.group(0)
        trimmed = url.rstrip(_X_URL_TAIL)
        if not trimmed:
            continue
        total += _x_plain_weight(text[pos:m.start()]) + 23
        pos = m.start() + len(trimmed)
    return total + _x_plain_weight(text[pos:])


def _x_plain_weight(text: str) -> int:
    total, pos = 0, 0
    for m in _X_EMOJI_RE.finditer(text):
        total += sum(_x_char_weight(c) for c in text[pos:m.start()]) + 2
        pos = m.end()
    return total + sum(_x_char_weight(c) for c in text[pos:])


# LinkedIn Little Text Format 保留字符，正文里要转义，否则帖子会被截断
_LI_RESERVED_RE = re.compile(r"([\\|{}@\[\]()<>#*_~])")


def _li_escape(text: str) -> str:
    return _LI_RESERVED_RE.sub(r"\\\1", text)


def linkedin_commentary(body: str, bullets=None, tags=None) -> str:
    """LinkedIn 实际发出去的 commentary：正文 + • 卖点 + {hashtag} 模板，长度按这个算。"""
    text = _li_escape((body or "").strip())
    blist = _clean_bullets(bullets or [])
    if blist:
        text += "\n\n" + "\n".join("• " + _li_escape(b) for b in blist)
    names = [t.lstrip("#") for t in _clean_tags(tags or [], "hash")]
    if names:
        text += "\n\n" + " ".join("{hashtag|\\#|" + _li_escape(t) + "}" for t in names)
    return text


# 正文上限按发出去的全文算的平台（话题/卖点会拼进正文）
_BODY_FULL_LEN = {"linkedin": lambda body, blist, tags: len(linkedin_commentary(body, blist, tags))}


def _finalize(raw: dict) -> dict:
    spec = dict(raw)
    lim = {}
    for x in spec["limits"]:
        lim.setdefault(x["field"], x)
    spec["limit_map"] = lim
    fields = spec["fields"]

    def _max(field):
        x = lim.get(field)
        return int(x["max"]) if x and x["max"] and x["hard"] and field in fields else 0
    spec["title_max"] = _max("title")
    spec["digest_max"] = _max("digest")
    spec["body_max"] = _max("body")
    h = lim.get("hashtags")
    spec["hashtags"] = (int(h["min"] or 0), int(h["max"])) if h and "hashtags" in fields and h["max"] else None
    spec["tags_hard"] = bool(h and h["hard"])
    hard = [x for x in spec["limits"] if x["hard"] and x["field"] in CHECKABLE and x["field"] != "hashtags"]
    spec["limits_confidence"] = (min((x["confidence"] for x in hard), key=lambda c: _CONF_RANK.get(c, 0))
                                 if hard else "low")
    src, seen = [], set()
    for x in spec["limits"]:
        if x["source_url"] and (x["field"], x["source_url"]) not in seen:
            seen.add((x["field"], x["source_url"]))
            src.append({"field": x["field"], "url": x["source_url"], "confidence": x["confidence"]})
    for f in spec["forbid_rules"]:
        if f["source_url"] and ("forbid", f["source_url"]) not in seen:
            seen.add(("forbid", f["source_url"]))
            src.append({"field": "forbid", "url": f["source_url"], "confidence": f["confidence"]})
    spec["sources"] = src
    rules = []
    for x in spec["limits"]:
        if not x["hard"] or x["field"] not in CHECKABLE or not x["max"]:
            continue
        lab = _FIELD_LABEL[x["field"]]
        rng = f"{x['min']}–{x['max']}" if x["enforce_min"] and x["min"] else f"≤ {x['max']}"
        rules.append(f"{lab} {rng} {_UNIT_LABEL.get(x['unit'], x['unit'])}")
    if spec["forbid_contact"]:
        rules.append("不放微信/电话/邮箱/WhatsApp 等引流")
    if spec["forbid_links"]:
        rules.append("不放链接和二维码")
    if spec["forbid_absolute"]:
        rules.append("不用绝对化用词")
    if spec["forbid_promo"]:
        rules.append("不写 best seller / No.1 等促销最高级")
    spec["rules_public"] = rules
    return spec


PLATFORMS: dict[str, dict] = {s["key"]: _finalize(s) for s in _SPECS}


def get_spec(key: str) -> dict | None:
    return PLATFORMS.get(key)


def public_specs() -> list[dict]:
    """给前端展示的平台列表（按固定顺序）。"""
    out = []
    for spec in PLATFORMS.values():
        tags = spec["hashtags"]
        out.append({
            "key": spec["key"], "name": spec["name"], "category": spec["category"],
            "fields": list(spec["fields"]),
            "title_max": spec["title_max"], "digest_max": spec["digest_max"],
            "body_max": spec["body_max"], "body_target": list(spec["body_target"]),
            "hashtags": {"min": tags[0], "max": tags[1], "hard": spec["tags_hard"]} if tags else None,
            "lang_default": spec["lang_default"],
            "forbid_contact": spec["forbid_contact"], "forbid_links": spec["forbid_links"],
            "forbid_absolute": spec["forbid_absolute"],
            "limits": [{"field": x["field"], "max": x["max"], "min": x["min"], "unit": x["unit"],
                        "hard": x["hard"], "confidence": x["confidence"],
                        "recommended": x["recommended"], "note": x["note"]} for x in spec["limits"]],
            "limits_confidence": spec["limits_confidence"],
            "sources": [dict(s) for s in spec["sources"]],
            "rules": list(spec["rules_public"]),
            "publish": spec["publish"],
        })
    return out


def _clean_tags(tags, style: str = "hash") -> list[str]:
    """话题标签统一格式：hash "#话题"、double "#话题#"（微博）、plain "话题"（B站）。去空格、去重、丢空项。"""
    if isinstance(tags, str):
        tags = re.split(r"[\s,，、]+", tags)
    out: list[str] = []
    for t in tags or []:
        core = _TAG_CLEAN_RE.sub("", str(t)).strip("#＃")
        if not core:
            continue
        item = {"double": f"#{core}#", "plain": core}.get(style, f"#{core}")
        if item not in out:
            out.append(item)
    return out


def _clean_bullets(bullets) -> list[str]:
    if isinstance(bullets, str):
        bullets = bullets.splitlines()
    out = []
    for b in bullets or []:
        s = _BULLET_LEAD_RE.sub("", str(b)).strip()
        if s:
            out.append(s)
    return out


def _contact_hits(text: str, skip=()) -> list[str]:
    hits = [m.group(0) for rx in (_PHONE_CN_RE, _PHONE_MY_RE, _EMAIL_RE, _CONTACT_EN_RE) for m in rx.finditer(text)]
    hits += [m.group(0) for m in _CONTACT_WORD_RE.finditer(text)]
    return [h for h in hits if h not in skip]


def _has_contact(text: str, skip=()) -> bool:
    return bool(_contact_hits(text, skip))


def _absolute_hits(text: str) -> list[str]:
    return [m.group(0) for rx, _ in _ABSOLUTE_RULES for m in rx.finditer(text)]


def _all_text(title, body, digest, bullets, seo_title, seo_description) -> str:
    return "\n".join([title or "", body or "", digest or "", *(bullets or []), seo_title or "", seo_description or ""])


def check(platform_key: str, title: str, body: str, hashtags=None, digest: str | None = None,
          bullets=None, seo_title: str | None = None, seo_description: str | None = None) -> dict:
    """只检查不改动。长度按平台口径（见 measure），只对 hard 限制报问题。"""
    spec = PLATFORMS[platform_key]
    title, body = title or "", body or ""
    tags = _clean_tags(hashtags, spec["tags_style"])
    blist = _clean_bullets(bullets) if bullets is not None else None
    limits, issues = [], []
    texts = {"title": title, "body": body, "digest": digest, "seo_title": seo_title,
             "seo_description": seo_description}
    full = _all_text(title, body, digest, blist, seo_title, seo_description)

    def _record(f, value, lim, label=None):
        label = label or _FIELD_LABEL[f]
        mx, mn = lim["max"], lim["min"] if lim["enforce_min"] else None
        over = bool(mx) and value > mx
        under = mn is not None and value < mn
        ok = not over and not under
        entry = {"field": f, "value": value, "max": mx or 0, "unit": lim["unit"], "ok": ok}
        if mn is not None:
            entry["min"] = mn
        limits.append(entry)
        if not ok:
            ul = _UNIT_LABEL.get(lim["unit"], lim["unit"])
            if f == "hashtags":
                rng = f"{mn}–{mx}" if mn is not None else f"至多 {mx}"
                issues.append({"type": "hashtags", "text": str(value), "message": f"话题标签 {value} 个，需要 {rng} 个"})
            elif over:
                issues.append({"type": "length", "text": f"{value}/{mx}",
                               "message": f"{label}{value} {ul}，超过 {spec['name']}上限 {mx} {ul}，需要压缩"})
            else:
                issues.append({"type": "length", "text": f"{value}/{mn}",
                               "message": f"{label}{value} {ul}，低于 {spec['name']}下限 {mn} {ul}，需要补充"})

    for lim in spec["limits"]:
        f = lim["field"]
        if not lim["hard"] or f not in CHECKABLE or f not in spec["fields"] + ["bullets_each", "links"]:
            continue
        if f in ("title", "body", "digest", "seo_title", "seo_description"):
            if texts[f] is None:
                continue
            full_len = _BODY_FULL_LEN.get(platform_key) if f == "body" else None
            value = full_len(body, blist, tags) if full_len else measure(lim["unit"], texts[f])
            _record(f, value, lim)
        elif f == "bullets":
            if blist is not None:
                _record(f, len(blist), lim)
        elif f == "bullets_each":
            if blist:
                lens = [measure(lim["unit"], b) for b in blist]
                _record(f, max(lens), lim)
        elif f == "hashtags":
            _record(f, len(tags), lim)
        elif f == "links":
            _record(f, len(_URL_RE.findall(full)), lim)

    if spec["forbid_contact"]:
        for hit in dict.fromkeys(_contact_hits(full, spec["contact_skip"])):
            issues.append({"type": "contact", "text": hit,
                           "message": f"{spec['name']}不允许引流/联系方式：「{hit}」"})
    if spec["forbid_links"]:
        for m in dict.fromkeys(x.group(0) for x in _URL_RE.finditer(full)):
            issues.append({"type": "link", "text": m, "message": f"{spec['name']}不允许放链接：「{m}」"})
    if spec["forbid_absolute"]:
        for hit in dict.fromkeys(_absolute_hits(full)):
            issues.append({"type": "absolute", "text": hit,
                           "message": f"绝对化用词容易违规，建议改软：「{hit}」"})
    if spec["forbid_promo"]:
        for hit in dict.fromkeys(m.group(0) for m in _PROMO_EN_RE.finditer(full)):
            issues.append({"type": "promo", "text": hit,
                           "message": f"{spec['name']}不允许促销/最高级用语：「{hit}」"})
    if spec["forbid_medical"]:
        for hit in dict.fromkeys(m.group(0) for m in _MEDICAL_RE.finditer(full)):
            issues.append({"type": "medical", "text": hit,
                           "message": f"普通商品/内容不能用医疗用语（《广告法》第十七条）：「{hit}」"})
    if spec["forbid_my_legal"]:
        for hit in dict.fromkeys(m.group(0) for m in _MY_HEALTH_RE.finditer(full)):
            issues.append({"type": "my_legal", "text": hit,
                           "message": f"马来西亚保健/医疗广告需 MAB 批准，不能写疗效：「{hit}」（素材明确写了批准编号才能保留）"})
        for hit in dict.fromkeys(m.group(0) for m in _MY_HALAL_RE.finditer(full)):
            issues.append({"type": "my_legal", "text": hit,
                           "message": f"没有 JAKIM 认证不能写清真/Halal：「{hit}」（素材明确写了认证才能保留）"})
    if spec["no_emoji"]:
        emo = _EMOJI_RE.findall(_all_text(title, "", digest, blist, seo_title, seo_description))
        if emo:
            issues.append({"type": "emoji", "text": "".join(dict.fromkeys(emo)),
                           "message": f"{spec['name']}标题/卖点不要用 emoji"})
    if spec["no_cjk_body"] and _CJK_RE.search(body):
        issues.append({"type": "language", "text": "", "message": f"{spec['name']}描述必须是英文或马来文，不能含中文"})
    for fld, chars in spec["bad_chars"].items():
        val = title if fld == "title" else body
        bad = [c for c in dict.fromkeys(val) if c in chars]
        if bad:
            issues.append({"type": "chars", "text": "".join(bad),
                           "message": f"{_FIELD_LABEL[fld]}不能包含字符：{' '.join(bad)}"})
    return {"ok": not issues, "limits": limits, "issues": issues}


def _drop_clauses(text: str, pred, fixes: list, fix_type: str, url_mode: bool = False) -> str:
    """按句、再按逗号切分，删掉命中 pred 的小句。url_mode：链接只抠掉链接本身，
    抠完还有实质内容就留着，只剩引导语（"详情见"）才整句删。"""
    parts = re.split(r"([。！？!?\n；;]|(?<=[A-Za-z0-9)])\.(?=\s))", text)
    out: list[str] = []
    for i in range(0, len(parts), 2):
        sent = parts[i]
        term = parts[i + 1] if i + 1 < len(parts) else ""
        if not pred(sent):
            out.append(sent + term)
            continue
        pieces = re.split(r"([，,])", sent)
        kept: list[tuple[str, str]] = []
        for j in range(0, len(pieces), 2):
            clause = pieces[j]
            sep = pieces[j + 1] if j + 1 < len(pieces) else ""
            if not pred(clause):
                kept.append((clause, sep))
                continue
            if url_mode:
                rest = _URL_RE.sub("", clause)
                rest = re.sub(r"[（(\[【「]\s*[）)\]】」]", "", rest).strip()
                lead = re.sub(r"[\s:：]", "", rest)
                if len(lead) >= 8 and not re.search(r"(?:见|访问|点击|查看|链接|网址|官网|戳|see|visit|at|on)$", lead, re.I):
                    fixes.append({"type": fix_type, "before": clause.strip(), "after": rest})
                    kept.append((rest, sep))
                    continue
            fixes.append({"type": fix_type, "before": clause.strip(), "after": ""})
        if not any(c.strip() for c, _ in kept):
            # 整句都是引流，连同句末标点一起删；清掉遗留的空行
            continue
        text_out = ""
        for k, (c, s) in enumerate(kept):
            text_out += c + (s if k < len(kept) - 1 else "")
        out.append(text_out + term)
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip("\n ") if out else ""


def _fix_text(spec: dict, text: str, fixes: list, kind: str = "body") -> str:
    """kind：title / body / bullet / digest / seo。"""
    if not text:
        return text
    chars = spec["bad_chars"].get("title" if kind == "title" else "body", "")
    if chars:
        new = "".join(c for c in text if c not in chars)
        if new != text:
            fixes.append({"type": "chars", "before": text, "after": new})
            text = new
    if spec["no_emoji"] and kind in ("title", "bullet", "digest", "seo"):
        new = _EMOJI_RE.sub("", text).strip()
        if new != text:
            fixes.append({"type": "emoji", "before": text, "after": new})
            text = new
    if spec["forbid_contact"]:
        skip = spec["contact_skip"]
        text = _drop_clauses(text, lambda s: _has_contact(s, skip), fixes, "contact")
    if spec["forbid_links"]:
        text = _drop_clauses(text, lambda s: bool(_URL_RE.search(s)), fixes, "link", url_mode=True)
    if spec["forbid_absolute"]:
        for rx, repl in _ABSOLUTE_RULES:
            def _sub(m, repl=repl):
                fixes.append({"type": "absolute", "before": m.group(0), "after": repl})
                return repl
            text = rx.sub(_sub, text)
    if spec["forbid_promo"]:
        def _promo(m):
            fixes.append({"type": "promo", "before": m.group(0), "after": ""})
            return ""
        new = _PROMO_EN_RE.sub(_promo, text)
        if new != text:
            text = re.sub(r"[ \t]{2,}", " ", new).strip()
    return text


def autofix_all(platform_key: str, title: str = "", body: str = "", hashtags=None, digest=None,
                bullets=None, seo_title=None, seo_description=None) -> dict:
    """确定性修复全部字段。返回 dict：title/body/hashtags/digest/bullets/seo_title/seo_description/fixes。超长不动。"""
    spec = PLATFORMS[platform_key]
    fixes: list[dict] = []
    new_title = _fix_text(spec, (title or "").strip(), fixes, "title")
    new_body = _fix_text(spec, body or "", fixes, "body")
    new_digest = _fix_text(spec, (digest or "").strip(), fixes, "digest")
    new_seo_t = _fix_text(spec, (seo_title or "").strip(), fixes, "seo")
    new_seo_d = _fix_text(spec, (seo_description or "").strip(), fixes, "seo")
    new_bullets = [x for x in (_fix_text(spec, b, fixes, "bullet") for b in _clean_bullets(bullets)) if x]
    tags = _clean_tags(hashtags, spec["tags_style"])
    if spec["hashtags"]:
        if tags != [str(t) for t in (hashtags or [])] and tags:
            fixes.append({"type": "hashtags", "before": " ".join(map(str, hashtags or [])), "after": " ".join(tags)})
        hi = spec["hashtags"][1]
        if spec["tags_hard"] and len(tags) > hi:
            fixes.append({"type": "hashtags", "before": " ".join(tags[hi:]), "after": ""})
            tags = tags[:hi]
    else:
        tags = []
    return {"title": new_title, "body": new_body, "hashtags": tags, "digest": new_digest,
            "bullets": new_bullets, "seo_title": new_seo_t, "seo_description": new_seo_d, "fixes": fixes}


def autofix(platform_key: str, title: str, body: str, hashtags=None):
    """兼容旧接口：返回 (title, body, hashtags, fixes)。"""
    r = autofix_all(platform_key, title, body, hashtags)
    return r["title"], r["body"], r["hashtags"], r["fixes"]
