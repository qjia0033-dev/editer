"""清洗配对并转成 mlx-lm 的训练格式。

为什么要清洗（每条都是实际发现的问题）
--------------------------------------
1. `uniform_rhythm` 的规则建议是**指令**不是改写句（"Compress X into a short
   judgement…"）。直接拿去训，学生会学成输出指令。整条规则排除。
2. 有些规则建议带指令前缀（"拆成两句：X。Y。"、"删掉开头从句，直接从事件写起：X"），
   真正的改写在冒号之后。剥掉前缀再用。
3. 改写和原句几乎一样的没有学习信号，丢掉。
4. `triadic` 一条规则就占了 158/199，压到上限，避免学生只会拆排比。
"""
from __future__ import annotations

import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "train", "data")

SYSTEM_ZH = ("你是资深中文编辑。给你一句读起来像 AI 写的句子和它的问题类型，"
             "你只输出一句可以直接替换它的改写句：保留全部事实，不新增任何信息，不解释。")
SYSTEM_EN = ("You are a senior line editor. Given one sentence that reads machine-written and "
             "the problem with it, output ONLY a drop-in replacement sentence: keep every fact, "
             "add nothing, no explanation.")

# 建议里的指令前缀——冒号后面才是真正的改写句
PREFIXES = [
    r"^拆成两句[：:]\s*", r"^只保留后半句[：:]\s*", r"^删掉开头从句，直接从事件写起[：:]\s*",
    r"^这句没有新信息，直接删掉；确实要保留就写成[：:]\s*",
    r"^Split into two sentences[：:]\s*", r"^Drop the lead-in and start from the event[：:]\s*",
    r"^Delete it — it adds nothing\. If you must keep it[：:]\s*",
]
# 这两条规则**只有规则层**的建议是指令（"Compress X into…"、"把原文里的数字补回"），
# 老师模型给的是真正的改写句，不能一起排除——否则白丢十几条高质量配对。
INSTRUCTION_RULES = {"uniform_rhythm", "no_facts"}
INSTRUCTION_HEAD = re.compile(
    r"^\s*(把这段里的|删掉这句|删掉|请|建议|把原文里的|Compress|Delete|Put the source)")

MAX_PER_RULE = 60          # 单条规则的样本上限，防止一类压倒全部


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def clean(rows: list[dict]) -> tuple[list[dict], dict]:
    kept, drop = [], {"instruction_rule": 0, "instruction_text": 0, "too_similar": 0,
                      "too_short": 0, "dup": 0, "over_cap": 0}
    seen, per_rule = set(), {}
    for r in rows:
        if r["source"] == "rule_engine" and r["rule"] in INSTRUCTION_RULES:
            drop["instruction_rule"] += 1; continue
        fix = r["rewrite"]
        for pat in PREFIXES:
            fix = re.sub(pat, "", fix)
        fix = fix.strip()
        if INSTRUCTION_HEAD.match(fix):
            drop["instruction_text"] += 1; continue
        if len(fix) < 8:
            drop["too_short"] += 1; continue
        if _norm(fix) == _norm(r["quote"]):
            drop["too_similar"] += 1; continue
        key = _norm(r["quote"])[:80]
        if key in seen:
            drop["dup"] += 1; continue
        # 上限只压规则层：老师配对更值钱，不砍
        if r["source"] == "rule_engine":
            n = per_rule.get(r["rule"], 0)
            if n >= MAX_PER_RULE:
                drop["over_cap"] += 1; continue
            per_rule[r["rule"]] = n + 1
        seen.add(key)
        kept.append({**r, "rewrite": fix})
    return kept, drop


def to_chat(r: dict) -> dict:
    system = SYSTEM_EN if r["lang"] == "en" else SYSTEM_ZH
    label = r.get("rule_label", "")
    why = (r.get("why") or "").strip()
    if r["lang"] == "en":
        user = f"Problem: {label}\nWhy: {why}\nSentence: {r['quote']}"
    else:
        user = f"问题类型：{label}\n为什么像 AI：{why}\n原句：{r['quote']}"
    return {"messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": r["rewrite"]},
    ]}


def main():
    rows = []
    for name in ("rules.jsonl", "teacher.jsonl", "humanize.jsonl", "human.jsonl"):
        p = os.path.join(DATA, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                got = [json.loads(x) for x in f if x.strip()]
            rows += got
            print(f"  读入 {name}: {len(got)} 条")
    if not rows:
        print("没有数据，先跑 build_dataset.py"); return

    kept, drop = clean(rows)
    print(f"\n清洗：{len(rows)} → {len(kept)} 条")
    for k, v in drop.items():
        if v: print(f"    丢弃 {k}: {v}")

    import collections
    print("  来源:", dict(collections.Counter(r["source"] for r in kept)))
    print("  语言:", dict(collections.Counter(r["lang"] for r in kept)))
    print("  规则:", dict(collections.Counter(r["rule"] for r in kept)))

    # 划分：valid/test **只用老师数据**。
    # 原因：规则层配对的"参考答案"就是规则自己的机械改写，拿它当测试集等于让
    # 规则引擎考自己，`fixed` 必然 100%，比较毫无意义（实测踩过这个坑）。
    random.seed(13)
    teacher = [r for r in kept if r["source"] != "rule_engine"]
    rules_only = [r for r in kept if r["source"] == "rule_engine"]
    random.shuffle(teacher); random.shuffle(rules_only)
    human = [r for r in kept if r["source"] == "human_edit"]
    teacher = [r for r in teacher if r["source"] != "human_edit"]
    if human:
        # 人工修订过采样 3 倍：数量少但它是唯一"什么算好"的信号，
        # 不加权会被几百条老师数据淹没。全部进训练集，不划到 test。
        human = human * 3
        print(f"  人工修订 {len(human) // 3} 条 → 过采样 3 倍进训练集")
    if len(teacher) >= 16:
        n_hold = max(6, int(len(teacher) * 0.2))
        valid, test = teacher[:n_hold], teacher[n_hold:n_hold * 2]
        train = teacher[n_hold * 2:] + rules_only + human
    else:
        # 老师数据还不够，退回随机划分，但要在报告里说明这个局限
        print("  ⚠ 老师数据不足 16 条，valid/test 退回随机划分——"
              "此时规则层基线的分数不可信（它在考自己）")
        random.shuffle(kept)
        n_hold = max(4, int(len(kept) * 0.12))
        rest = [r for r in kept if r["source"] != "human_edit"]
        random.shuffle(rest)
        n_hold = max(4, int(len(rest) * 0.12))
        valid, test, train = rest[:n_hold], rest[n_hold:n_hold * 2], rest[n_hold * 2:] + human
    for name, part in (("train", train), ("valid", valid), ("test", test)):
        with open(os.path.join(DATA, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(to_chat(r), ensure_ascii=False) + "\n")
        with open(os.path.join(DATA, f"{name}_meta.jsonl"), "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"  {name}: {len(part)} 条")


if __name__ == "__main__":
    main()
