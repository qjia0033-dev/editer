"""自研检测的标定报告：用项目自己的语料量每条规则的判别力。

    python3 tests/calibrate_detector.py            # 用项目现有数据
    python3 tests/calibrate_detector.py --generate # 先用配置的模型补一批 AI 样本（慢）

语料从哪来（全部来自项目自身，不需要外部标注集）
------------------------------------------------
- **人写英文**：`data/store.json` 里采集到的真实新闻正文（Forbes / CNBC /
  Entrepreneur / MarketWatch），标签可靠——它们是已发表的记者稿。
- **AI 英文**：两个来源。①`data/draft_store.json` 里模型生成的英文草稿；
  ②`--generate` 让配置的写作模型现写一批商业短文。后者是**构造标签**：
  我们确知它出自模型，这比人工标注更硬。
- 中文侧目前没有可用的人写语料（采集源都是英文站），所以只跑回归不做标定。

这份报告能说明什么、不能说明什么
--------------------------------
能：某条规则在人写文本上的**误报率**（n=83，够用）；某条规则的判别力方向
    （AI 触发率 − 人写触发率）是正是负——负的说明这条规则在帮倒忙。
不能：宣称检测准确率、ROC 或"已校准"。AI 侧样本量只有十几条，且都出自同一个
    模型。`research/ai-humanizer-tests/claude-basic-ai-risk-logic.md` 里划的
    边界依然有效：**这个分数衡量的是"读起来多模板化"，不是"是不是 AI 写的"。**

一个必须记住的区别
------------------
检测器量的是 **AI 腔**，不是 **AI 出处**。标定时能看到：模型写的事实密集稿
（带公司名、数字、引述）得分接近 0，这是**正确行为**不是漏检；而人写的
"清单体/建议体"专栏（Use These 5 Steps…）会被判中风险，因为它们确实写在
和 AI 一样的模板化语域里。
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import self_detector as sd  # noqa: E402

MIN_HUMAN_CHARS = 900
MIN_AI_CHARS = 300


def _is_english(text: str) -> bool:
    body = re.sub(r"\s", "", text or "")
    if not body:
        return False
    return len(re.findall(r"[A-Za-z]", text)) > 0.5 * len(body)


def _load(path: str):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return json.load(f)


def build_corpus() -> dict:
    """从项目自身的数据里拼出带标签的英文语料。"""
    human, ai = [], []

    store = _load("data/store.json")
    for a in store.get("articles", {}).values():
        text = (a.get("full_text") or "").strip()
        if len(text) >= MIN_HUMAN_CHARS and _is_english(text):
            human.append({"id": a.get("id", ""), "title": a.get("title"), "text": text})

    for d in _load("data/draft_store.json").get("drafts", {}).values():
        text = (d.get("content") or "").strip()
        if len(text) >= MIN_AI_CHARS and _is_english(text):
            ai.append({"id": d.get("id", ""), "title": d.get("title"), "text": text})

    # 研究目录里的两条固定样本（作者自标，n=1，仅作参照）
    try:
        for x in _load("research/ai-humanizer-tests/samples.json")["samples"]:
            if x.get("lang") != "en":
                continue
            (ai if "ai_style" in x.get("type", "") else human).append(
                {"id": x["id"], "title": x.get("type"), "text": x["text"]})
    except (FileNotFoundError, KeyError):
        pass

    cache = os.path.join(ROOT, "data", "calibration_ai_en.json")
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            ai += json.load(f)
    return {"human": human, "ai": ai}


TOPICS = [
    "how small businesses should think about AI adoption",
    "why remote work is reshaping commercial real estate",
    "the state of electric vehicle price competition",
    "what rising interest rates mean for startup funding",
    "how retailers use data to personalise shopping",
    "why customer retention matters more than acquisition",
    "how fintech is changing small business lending",
    "the role of sustainability in corporate strategy",
]


def generate_ai_samples() -> int:
    """让配置的写作模型现写一批商业短文，作为构造标签的 AI 语料。

    刻意不加任何"写得像人"的要求——要的就是模型的默认腔调。
    """
    import time
    from app import main as M  # 延迟导入：只有 --generate 才需要模型配置

    out, path = [], os.path.join(ROOT, "data", "calibration_ai_en.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            out = json.load(f)
    have = {x["id"] for x in out}

    for i, topic in enumerate(TOPICS):
        sid = f"gen_en_{i}"
        if sid in have:
            continue
        messages = [
            {"role": "system", "content": "You are a business content writer. Write a short article."},
            {"role": "user", "content": f"Write a 250-word business article about {topic}. "
                                        "Return ONE JSON object: {\"article\": \"...\"} and nothing else."},
        ]
        text = ""
        for attempt in range(3):
            try:
                text = str(M._loads_model_json(
                    M._call_rewrite_api(messages, usage_type="calibration")).get("article") or "").strip()
                break
            except Exception as e:  # 限流/超时都退避重试，不中断整批
                print(f"  [{i}] {type(e).__name__}: {str(e)[:60]} — 退避重试", flush=True)
                time.sleep(20 * (attempt + 1))
        if len(text) < 400:
            continue
        out.append({"id": sid, "title": topic, "text": text})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"  [{i}] ✓ {len(text)} 字符 | {topic[:44]}", flush=True)
    return len(out)


def report(corpus: dict) -> None:
    def scan_all(items):
        return [{"id": x["id"], "title": x.get("title"), **sd.scan(x["text"], "en")} for x in items]

    human, ai = scan_all(corpus["human"]), scan_all(corpus["ai"])
    if not human or not ai:
        print("语料不足：人写 %d 篇 / AI %d 篇。先跑 --generate 补 AI 样本。"
              % (len(human), len(ai)))
        return

    def dist(rows, name):
        xs = sorted(r["ai_pattern_score"] for r in rows)
        print(f"{name} n={len(xs):3d}  均值 {statistics.mean(xs):5.1f}  中位 {statistics.median(xs):5.1f}  "
              f"范围 {xs[0]}–{xs[-1]}   风险分布 {dict(Counter(r['risk_level'] for r in rows))}")
        return xs

    print("=" * 80)
    h = dist(human, "人写英文")
    a = dist(ai, "AI 英文  ")
    print(f"\n   均值差 {statistics.mean(a) - statistics.mean(h):.1f} 分")
    # 英文的风险档在 self_detector.scan 里是 (50, 32)，这里跟着报同一组数
    for thr, band in ((32, "medium 起点"), (50, "high 起点，英文")):
        tp = sum(1 for x in a if x >= thr) / len(a)
        fp = sum(1 for x in h if x >= thr) / len(h)
        print(f"   阈值 {thr}（{band}）: AI 命中 {tp*100:3.0f}%  人写误报 {fp*100:3.0f}%")

    print("\n" + "=" * 80)
    print("每条规则的判别力 = AI 触发率 − 人写触发率（负数 = 在帮倒忙）")
    print(f"{'规则':28s} {'AI':>7s} {'人写':>7s} {'判别力':>8s} {'当前权重':>9s}")
    for rule in sd.RULES:
        ar = sum(1 for r in ai if r["rule_hits"].get(rule)) / len(ai)
        hr = sum(1 for r in human if r["rule_hits"].get(rule)) / len(human)
        w = sd.RULE_WEIGHTS_EN.get(rule, 0)
        flag = "  ← 负判别力" if ar - hr < -0.05 else ""
        print(f"{sd.RULES[rule][0]:28s} {ar*100:6.0f}% {hr*100:6.0f}% {(ar-hr)*100:7.0f} {w:8.1f}{flag}")

    print("\n人写英文里分数最高的（已知误报类型：清单体 / 建议体专栏）")
    for r in sorted(human, key=lambda x: -x["ai_pattern_score"])[:4]:
        print(f"   {r['ai_pattern_score']:3d} {r['risk_level']:6s} 《{str(r['title'])[:56]}》")
    print("\nAI 英文里分数最低的（多为事实密集型模型输出——低分是正确行为）")
    for r in sorted(ai, key=lambda x: x["ai_pattern_score"])[:3]:
        print(f"   {r['ai_pattern_score']:3d} 事实句占比 {r['signals']['fact_sentence_ratio']:.2f} "
              f"《{str(r['title'])[:52]}》")
    print("\n提醒：AI 侧样本量小且出自同一模型。本报告只能说明误报率与判别力方向，"
          "\n不能当作检测准确率——见文件头的说明。")


if __name__ == "__main__":
    if "--generate" in sys.argv:
        print("正在用配置的写作模型生成 AI 语料（慢，可 Ctrl-C 中断，已生成的会留下）…")
        print("共", generate_ai_samples(), "条")
    report(build_corpus())
