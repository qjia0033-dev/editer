"""离线自检：不调用任何模型，验证规则引擎与后端硬校验的行为。

    python3 tests/test_offline.py

覆盖数字事实与文章改写校验。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolation import isolate  # noqa: E402

isolate()  # 导入 app 前先把落盘路径指到临时目录，不碰真实 data/

from app import fact_check

failures = []


def check(name, cond, detail=""):
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# ----------------------------------------------------------------- B
print("\nB) 数字事实校验")
cases = [
    ("$1 billion / Nov 2025", "Kohl's raised $1 billion in Nov 2025.",
     "Kohl's 在 2025 年 11 月融资 10 亿美元。", [], True),
    ("编造数字要抓到", "Sales fell 4.2% last quarter.",
     "上季度销售下滑 4.2%，公司还亏损 3.2 亿美元。", ["3.2 亿"], False),
    ("千分位与单位", "Revenue was $24,950 per unit.", "每台收入 24,950 美元。", [], True),
    ("压缩改写丢数字算提示不算编造", "Hired 120 in 2024 and 18 in 2025.", "2024 年招了 120 人。", [], True),
]
for name, src, dst, want_new, want_clean in cases:
    r = fact_check.compare(src, dst)
    check(name, r["new"] == want_new, f"new={r['new']}")
check("行首列表序号不算事实数字",
      [x["raw"] for x in fact_check.extract_numbers("1. 第一点\n2. 第二点\n营收 300 万")] == ["300 万"])

# ----------------------------------------------------------------- C
print("\nC) 文章改写硬校验")
from app.main import RewriteValidationError, _parse_article_rewrite_json  # noqa: E402  (导入会连数据库)

SRC = ("Slate Auto said its $24,950 electric pickup will be profitable. "
       "The company has raised $700 million and plans to build 150,000 vehicles a year "
       "at a converted plant in Warsaw, Indiana, starting in late 2026.")
TEXT = ("Slate Auto 把一台电动皮卡的起售价定在 24,950 美元，并说这个价格能盈利。"
        "公司累计融资 7 亿美元，计划在印第安纳州 Warsaw 一座改造过的工厂投产，时间是 2026 年底，"
        "满产后年产 15 万台。")
STRICT = ["is_full_article_not_summary", "no_new_facts", "no_new_numbers",
          "no_added_analysis", "no_hollow_conclusions", "length_not_padded"]


def payload(**over):
    d = {"suggested_title": "Slate Auto 的电动皮卡",
         "fact_anchors": ["起售价 24,950 美元", "融资 7 亿美元", "年产 15 万台"],
         "rewritten_text": TEXT, "omitted_facts": [],
         "editorial_review_notes": "盈利说法出自公司自述，需核实。",
         "strict_self_check": {k: True for k in STRICT}}
    d.update(over)
    return json.dumps(d, ensure_ascii=False)


def drop(key):
    d = json.loads(payload())
    d.pop(key)
    return json.dumps(d, ensure_ascii=False)


rules = [
    ("合法输出通过", payload(), None),
    ("非 JSON 被拦", "这不是 JSON", "没有返回合法 JSON"),
    ("代码块包裹能解析", "```json\n" + payload() + "\n```", None),
    ("缺 rewritten_text 被拦", drop("rewritten_text"), "缺少字段"),
    ("空 rewritten_text 被拦", payload(rewritten_text=" "), "rewritten_text 为空"),
    ("空 fact_anchors 被拦", payload(fact_anchors=[]), "fact_anchors 为空"),
    ("缺 strict_self_check 被拦", drop("strict_self_check"), "缺少字段"),
    ("strict_self_check 不通过被拦",
     payload(strict_self_check={**{k: True for k in STRICT}, "no_new_facts": False}), "未通过"),
    ("strict_self_check 缺项被拦", payload(strict_self_check={"no_new_facts": True}), "缺少字段"),
    ("编造数字被拦", payload(rewritten_text=TEXT + "该公司去年亏损 3.2 亿美元。"), "原文没有的数字"),
    ("摘要/转述口吻被拦", payload(rewritten_text="本文指出，" + TEXT), "转述/总结口吻"),
    ("跨语言数字换算不误报", payload(rewritten_text=TEXT.replace("7 亿美元", "700 百万美元")), None),
]
for name, raw, want in rules:
    try:
        _parse_article_rewrite_json(raw, SRC, "")
        got = None
    except RewriteValidationError as e:
        got = str(e)
    check(name, (want is None and got is None) or (want and got and want in got), got or "通过")

print()
if failures:
    print(f"✗ {len(failures)} 项未通过：" + "、".join(failures))
    sys.exit(1)
print("✓ 全部通过")
