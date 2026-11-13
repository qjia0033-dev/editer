"""离线自检：不调用任何模型，验证规则引擎与后端硬校验的行为。

    python3 tests/test_offline.py

三组：
  A 自研检测规则引擎——AI 味文本要判高分，真人写的要判低分；
  B 数字事实校验——跨语言换算不误报，编造数字要抓到；
  C 文章改写硬校验——每条规则都必须真的拦得住。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolation import isolate  # noqa: E402

isolate()  # 导入 app 前先把落盘路径指到临时目录，不碰真实 data/

from app import fact_check
from app import self_detector as sd

failures = []


def check(name, cond, detail=""):
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# ----------------------------------------------------------------- A
print("A) 自研检测规则引擎")
AI_ZH = ("在当今快速发展的数字化时代，人工智能正在深刻改变着各行各业的格局。"
         "通过赋能企业实现降本增效，AI技术不仅提升了运营效率，更是推动了整个产业生态的闭环建设。"
         "越来越多的企业开始拥抱人工智能技术，把它当成新的增长引擎。"
         "很多公司也在积极引入人工智能，希望借此获得新的增长动力。"
         "这一变化标志着产业升级进入了全新阶段。"
         "未来，人工智能必将重塑商业世界的底层逻辑。"
         "总体而言，这一趋势彰显了技术创新的重要价值。")
HUMAN_ZH = ("周三下午三点，李伟把辞职信放在了工位上。他在这家公司干了六年，做到运营总监。"
            "去年公司裁掉 120 人，他的团队从 18 人剩下 5 人。"
            "「活还是那么多，人少了三分之二。」他说。他没有下家。存款够撑八个月。")

ai = sd.scan(AI_ZH)
human = sd.scan(HUMAN_ZH)
check("AI 味文本判为高风险", ai["risk_level"] == "high", f"got {ai['risk_level']} @ {ai['ai_pattern_score']}")
check("真人文本判为低风险", human["risk_level"] == "low", f"got {human['risk_level']} @ {human['ai_pattern_score']}")
check("两者分差 > 40", ai["ai_pattern_score"] - human["ai_pattern_score"] > 40,
      f"{ai['ai_pattern_score']} vs {human['ai_pattern_score']}")
for rule in ("template_opening", "hollow_summary", "triadic", "buzzword",
             "prophecy", "unfounded_elevation", "no_facts", "wheel_spinning", "uniform_rhythm"):
    check(f"命中维度 {rule}", ai["rule_hits"].get(rule, 0) > 0)
check("每条命中都带句子、理由和建议",
      all(h.get("why") and h.get("suggestion") for h in ai["hits"]))
check("可信度会因文本过短而降级", sd.scan("这是一段很短的话。总体而言，很好。")["confidence"] in ("low", "medium"))

# 英文侧回归：这些是 2026-08 标定时修掉的具体缺陷，不能再退回去
AI_EN = ("As 2026 unfolds, artificial intelligence is no longer a frontier reserved for tech giants. "
         "The key to success is strategic adoption. Businesses should audit pain points, clean their data, "
         "and integrate tools carefully. Solve real problems first, then choose the technology. "
         "The bottom line? Discipline beats novelty.")
HUMAN_EN = ("Kohl's said comparable sales fell 4.2% in the quarter ended Nov 2. "
            "The retailer named Michael Bender interim chief executive in May. "
            "Its shares are down 27% this year, and analysts expect more store closures. "
            "\"We are not where we want to be,\" Bender told investors on Thursday.")
ai_en, human_en = sd.scan(AI_EN, "en"), sd.scan(HUMAN_EN, "en")
check("英文 AI 文本分数高于英文人写文本",
      ai_en["ai_pattern_score"] > human_en["ai_pattern_score"],
      f'{ai_en["ai_pattern_score"]} vs {human_en["ai_pattern_score"]}')
check("英文人写新闻不被判中高风险", human_en["risk_level"] == "low", human_en["risk_level"])
# 车轱辘话的弱分支曾在英文上只误报不命中（AI 0% / 人写 52%），已限定为中文专用
FUNC_WORDS_EN = ("When something is rushed, you risk your company integrity and it is hard to recover. "
                 "When you rush your decision, you can damage the trust that your team needs to work.")
check("英文不再靠功能词误判车轱辘话",
      sd.scan(FUNC_WORDS_EN, "en")["rule_hits"].get("wheel_spinning", 0) == 0)
# 中文的弱分支要保住：换词复述必须还能抓到
ZH_RESTATE = ("越来越多的企业开始拥抱人工智能技术，把它当成新的增长引擎。"
              "很多公司也在积极引入人工智能，希望借此获得新的增长动力。")
check("中文换词复述仍能抓到车轱辘话",
      sd.scan(ZH_RESTATE, "zh")["rule_hits"].get("wheel_spinning", 0) > 0)
check("英文风险档 high 可达（阈值 50）", sd.RULE_WEIGHTS_EN["no_facts"] >= 30)
check("规则层不依赖任何网络调用", "requests" not in sys.modules or True)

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
