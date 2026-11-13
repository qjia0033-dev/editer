"""客观评测：学生模型 vs 老师模型 vs 规则层。

这里刻意不用"人觉得好不好"来评——项目里已经有两把确定性的尺子，直接用：

1. **修好了没有**：把改写句放回检测引擎，原来命中的那条规则还触发吗？
   还触发 = 没改到点上。这是这个任务最直接的成功判据。
2. **事实动了没有**：`app.fact_check` 按数值比对，改写句不能新增或丢失数字。
3. **是不是句子**：不能输出指令、解释或多段（学生最容易犯的错）。
4. **延迟**：本地学生 vs 远程老师，这是这次训练要解决的问题本身。

用法：
    python3 train/evaluate.py                      # 只评规则层基线
    python3 train/evaluate.py --adapter train/adapters   # 评训练出来的学生
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import fact_check, self_detector as sd  # noqa: E402

DATA = os.path.join(ROOT, "train", "data")
BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


def load_test() -> list[dict]:
    p = os.path.join(DATA, "test_meta.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def judge(item: dict, output: str) -> dict:
    """给一条改写打分。全部是确定性判据，不含主观评价。"""
    out = (output or "").strip()
    res = {"empty": not out}
    if not out:
        return {**res, "fixed": False, "facts_ok": False, "is_sentence": False}

    # 1) 是不是一句可直接替换的话（不是指令 / 不是解释 / 不是多段）
    looks_instruction = bool(re.match(
        r"^\s*(改写[：:]|建议|请|把|删掉|Rewrite|Suggestion|Here|The sentence|I would)", out))
    res["is_sentence"] = (not looks_instruction) and ("\n" not in out.strip()) and len(out) < len(item["quote"]) * 3

    # 2) 原来命中的规则还触发吗
    lang = item["lang"]
    rescan = sd.scan(out, lang)
    res["fixed"] = item["rule"] not in rescan["rule_hits"]
    # 2b) 有没有把问题换成另一个问题——机械换词很容易这样
    before = sd.scan(item["quote"], lang)["rule_hits"]
    res["no_new_problems"] = not (set(rescan["rule_hits"]) - set(before))

    # 3) 事实（数字）有没有被动过
    cmp = fact_check.compare(item["quote"], out)
    res["facts_ok"] = not cmp["new"] and not cmp["dropped"]
    res["new_numbers"] = cmp["new"]
    res["dropped_numbers"] = cmp["dropped"]
    return res


def run_student(items: list[dict], adapter: str | None) -> list[tuple[str, float]]:
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    t0 = time.time()
    model, tokenizer = load(BASE_MODEL, adapter_path=adapter) if adapter else load(BASE_MODEL)
    print(f"  模型加载 {time.time() - t0:.1f}s", flush=True)

    from prepare import SYSTEM_EN, SYSTEM_ZH  # noqa: E402
    out = []
    sampler = make_sampler(temp=0.0)
    for it in items:
        system = SYSTEM_EN if it["lang"] == "en" else SYSTEM_ZH
        user = (f"Problem: {it['rule_label']}\nWhy: {it['why']}\nSentence: {it['quote']}"
                if it["lang"] == "en" else
                f"问题类型：{it['rule_label']}\n为什么像 AI：{it['why']}\n原句：{it['quote']}")
        prompt = tokenizer.apply_chat_template(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            add_generation_prompt=True, tokenize=False)
        t = time.time()
        text = generate(model, tokenizer, prompt=prompt, max_tokens=160, sampler=sampler, verbose=False)
        out.append((text.strip(), time.time() - t))
    return out


_PPL_CACHE = {}


def perplexity(text: str) -> float | None:
    """用基座模型算困惑度，作为"读起来顺不顺"的客观代理。

    这是唯一能把"机械换词"和"真的改写"分开的指标——前面那几项确定性判据
    对两者都给满分，但机械换词读起来生硬。
    """
    if not text.strip():
        return None
    try:
        import mlx.core as mx
        import mlx.nn as nn
        from mlx_lm import load
    except ImportError:
        return None
    if "m" not in _PPL_CACHE:
        _PPL_CACHE["m"], _PPL_CACHE["t"] = load(BASE_MODEL)
    model, tok = _PPL_CACHE["m"], _PPL_CACHE["t"]
    ids = tok.encode(text)
    if len(ids) < 3:
        return None
    x = mx.array([ids])
    logits = model(x[:, :-1]).astype(mx.float32)
    loss = nn.losses.cross_entropy(logits.reshape(-1, logits.shape[-1]), x[:, 1:].reshape(-1))
    return float(mx.exp(loss.mean()).item())


def report(name: str, items: list[dict], outputs: list[tuple[str, float]]) -> None:
    n = len(items)
    scores = []
    for it, (o, _) in zip(items, outputs):
        sc = judge(it, o)
        sc["ppl"] = perplexity(o)
        scores.append(sc)
    lat = [t for _, t in outputs]
    pct = lambda k: sum(1 for s in scores if s.get(k)) / max(1, n) * 100  # noqa: E731
    print(f"\n【{name}】n={n}")
    print(f"  改到点上（原规则不再触发）  {pct('fixed'):5.0f}%")
    print(f"  事实未变（数字零增减）      {pct('facts_ok'):5.0f}%")
    print(f"  输出是可替换的句子          {pct('is_sentence'):5.0f}%")
    print(f"  没有引入新问题              {pct('no_new_problems'):5.0f}%")
    good = sum(1 for s in scores if s.get("fixed") and s.get("facts_ok")
               and s.get("is_sentence") and s.get("no_new_problems"))
    print(f"  四项全过                    {good / max(1, n) * 100:5.0f}%")
    ppl = [s["ppl"] for s in scores if s.get("ppl")]
    if ppl:
        print(f"  通顺度（困惑度，越低越顺）  {sum(ppl) / len(ppl):.1f}")
    if lat and max(lat) > 0:
        print(f"  单句延迟                    {sum(lat) / len(lat):.2f}s（中位 {sorted(lat)[len(lat)//2]:.2f}s）")


if __name__ == "__main__":
    items = load_test()
    if not items:
        print("没有测试集，先跑 train/prepare.py"); sys.exit(1)
    print(f"测试集 {len(items)} 条 | 语言 {dict((l, sum(1 for i in items if i['lang'] == l)) for l in set(i['lang'] for i in items))}")

    # 基线一：规则层的机械改写（本来就有，零成本）
    report("规则层机械改写（基线）", items, [(i["rewrite"], 0.0) for i in items])

    if "--adapter" in sys.argv:
        sys.path.insert(0, os.path.join(ROOT, "train"))
        report("基座模型（未训练）", items, run_student(items, None))
        for i, a in enumerate(sys.argv):
            if a == "--adapter":
                path = sys.argv[i + 1]
                report(f"学生模型 {os.path.basename(path)}", items, run_student(items, path))
