"""为「句子级改写」小模型攒训练数据。

任务定义（学生要学的事）
------------------------
输入：一句被自研检测判为有 AI 腔的句子 + 命中的规则
输出：一句可以直接替换进原文的改写句（保留全部事实，不新增任何信息）

这正是现在检测页「编辑模型建议层」在做的事——远程大模型跑一次要 ~100 秒。
把它蒸馏进本地小模型，目标是 1 秒以内。

数据来源与标签（`source` 字段，绝不混淆）
----------------------------------------
- `rule_engine`   规则引擎的机械改写。免费、瞬时、可大量生成，但质量是下限。
- `teacher_model` 远程大模型写的替换句（就是现在线上用的那一层）。慢，但这是
                  学生要模仿的目标。
- `human_edit`    真人编辑改的。**目前 0 条**——项目里还没人改过稿。将来有了
                  直接混进来，训练时给更高权重，因为它才是"对齐"信号。

用法：
    python3 train/build_dataset.py --rules          # 只跑规则层（秒级，不花钱）
    python3 train/build_dataset.py --teacher N      # 再调 N 次远程模型补高质量样本
    python3 train/build_dataset.py --humanize N     # 从人话改写的 changes 里收配对
    python3 train/build_dataset.py --human          # 从人工修订日志里收配对（最值钱）
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import self_detector as sd  # noqa: E402

OUT = os.path.join(ROOT, "train", "data")
os.makedirs(OUT, exist_ok=True)


def _load(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return json.load(f)


def collect_texts() -> list[dict]:
    """把项目里所有能用的文本收起来，标注语言与来源类型。"""
    out = []
    try:
        for a in _load("data/store.json")["articles"].values():
            t = (a.get("full_text") or "").strip()
            if len(t) > 600:
                out.append({"text": t, "kind": "human_article"})
    except Exception:
        pass
    try:
        for d in _load("data/draft_store.json")["drafts"].values():
            t = (d.get("content") or "").strip()
            if len(t) > 200:
                out.append({"text": t, "kind": "model_draft"})
    except Exception:
        pass
    for path in ("data/calibration_ai_en.json",):
        try:
            for x in _load(path):
                out.append({"text": x["text"], "kind": "model_generated"})
        except Exception:
            pass
    try:
        for x in _load("research/ai-humanizer-tests/samples.json")["samples"]:
            out.append({"text": x["text"], "kind": "research_sample"})
    except Exception:
        pass
    return out


def rule_pairs(texts: list[dict]) -> list[dict]:
    """规则层配对：瞬时、免费。质量是下限，用来给学生打底。"""
    rows = []
    for item in texts:
        scan = sd.scan(item["text"])
        for hit in scan["hits"]:
            quote = (hit.get("quote") or "").strip()
            fix = (hit.get("suggestion_rule") or hit.get("suggestion") or "").strip()
            # 删除类建议不是"改写"，学生学不了；文档级命中没有具体句子
            if not quote or not fix or len(quote) < 8:
                continue
            if re.match(r"^\s*(删掉|删除|直接删|这句没有新信息|把原文里的|Delete|DELETE)", fix):
                continue
            if hit["rule"] == "no_facts":
                continue
            rows.append({
                "lang": scan["lang"], "rule": hit["rule"], "rule_label": hit["rule_label"],
                "quote": quote, "why": hit["why"], "rewrite": fix,
                "source": "rule_engine", "text_kind": item["kind"],
            })
    return rows


def teacher_pairs(texts: list[dict], budget: int) -> list[dict]:
    """老师配对：调远程模型逐句写替换句。慢（~100s/次），但这是学生要模仿的目标。"""
    from app import main as M

    rows = []
    random.seed(7)
    pool = [t for t in texts if len(t["text"]) > 400]
    random.shuffle(pool)
    done = 0
    for item in pool:
        if done >= budget:
            break
        scan = sd.scan(item["text"])
        quotes = [h["quote"] for h in scan["hits"] if h.get("quote")]
        if len(quotes) < 2:
            continue
        lang = scan["lang"]
        layer = None
        for attempt in range(3):
            try:
                layer = M._run_self_detect_model(item["text"], lang, quotes)
                break
            except Exception as e:
                print(f"   老师调用失败 {type(e).__name__}: {str(e)[:60]} — 退避", flush=True)
                time.sleep(25 * (attempt + 1))
        done += 1
        if not layer or layer.get("status") != "ok":
            print(f"   [{done}/{budget}] 跳过（{(layer or {}).get('status')}）", flush=True)
            continue
        by_rule = {h["quote"]: h for h in scan["hits"] if h.get("quote")}
        n = 0
        for rev in layer.get("sentence_reviews") or []:
            quote = str(rev.get("quote") or "").strip()
            fix = str(rev.get("suggestion") or "").strip()
            if not quote or not fix or quote == fix or len(quote) < 8:
                continue
            if re.match(r"^\s*(删掉|删除|Delete|DELETE)", fix):
                continue
            hit = by_rule.get(quote) or next((v for k, v in by_rule.items() if quote in k or k in quote), None)
            rows.append({
                "lang": lang,
                "rule": (hit or {}).get("rule", "model_review"),
                "rule_label": (hit or {}).get("rule_label", "编辑模型判断"),
                "quote": quote, "why": str(rev.get("why") or ""), "rewrite": fix,
                "source": "teacher_model", "text_kind": item["kind"],
            })
            n += 1
        print(f"   [{done}/{budget}] +{n} 条 ({item['kind']}, {lang})", flush=True)
        _save(rows, "teacher.jsonl")
    return rows


def humanize_pairs(texts: list[dict], budget: int) -> list[dict]:
    """从人话改写的 `changes` 里收句子级配对。

    产出比逐句建议层高：一次调用最多给 8 条 {before, after, rule}，而且这些配对
    已经过后端硬校验（数字零增减、strict_self_check 全过），质量比规则层高。
    用 mode=deai 单趟，不跑翻译打散——我们要的是句子级改写，不是整篇管线。
    """
    from app import main as M

    rows = []
    random.seed(11)
    pool = [t for t in texts if 400 < len(t["text"]) < 3000]
    random.shuffle(pool)
    done = 0
    for item in pool:
        if done >= budget:
            break
        lang = "zh" if sd.is_cjk_text(item["text"]) else "en"
        parsed = None
        for attempt in range(3):
            try:
                parsed = M._run_deai(item["text"], item["text"], lang, None, None)
                break
            except Exception as e:
                print(f"   人话改写失败 {type(e).__name__}: {str(e)[:60]} — 退避", flush=True)
                time.sleep(25 * (attempt + 1))
        done += 1
        if not parsed:
            print(f"   [{done}/{budget}] 跳过", flush=True); continue
        n = 0
        for ch in parsed.get("changes") or []:
            before = str(ch.get("before") or "").strip()
            after = str(ch.get("after") or "").strip()
            if len(before) < 8 or len(after) < 8 or before == after:
                continue
            rows.append({
                "lang": lang, "rule": "humanize_change",
                "rule_label": str(ch.get("rule") or "AI 腔"),
                "quote": before, "why": str(ch.get("rule") or ""), "rewrite": after,
                "source": "teacher_model", "text_kind": item["kind"],
            })
            n += 1
        print(f"   [{done}/{budget}] +{n} 条 ({item['kind']}, {lang})", flush=True)
        _save(rows, "humanize.jsonl")
    return rows


def human_pairs() -> list[dict]:
    """从人工修订日志里按句子对齐出配对——训练价值最高的一类。

    编辑改的是整篇稿子，但学生学的是句子级改写，所以要把文档级 diff 拆成句子对。
    用 difflib 对齐前后的句子序列，只取"被替换"的那些（replace），
    插入和删除拿不到一一对应的配对，跳过。
    """
    import difflib

    from app.config import settings

    rows = []
    path = os.path.join(ROOT, settings.edit_log_path)
    if not os.path.exists(path):
        print("  还没有人工修订日志——编辑在审核页改过稿之后才会有")
        return rows
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("kind") != "edit":
                continue
            before = sd.split_sentences(row.get("before") or "")
            after = sd.split_sentences(row.get("after") or "")
            if not before or not after:
                continue
            lang = "zh" if sd.is_cjk_text(row.get("after") or "") else "en"
            sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag != "replace":
                    continue
                # 只要一对一替换：多对多没法确定谁改成了谁
                if (i2 - i1) != 1 or (j2 - j1) != 1:
                    continue
                quote, fix = before[i1].strip(), after[j1].strip()
                if len(quote) < 8 or len(fix) < 8 or quote == fix:
                    continue
                hits = sd.scan(quote, lang)["hits"]
                hit = hits[0] if hits else None
                rows.append({
                    "lang": lang,
                    "rule": (hit or {}).get("rule", "human_edit"),
                    "rule_label": (hit or {}).get("rule_label", "编辑改写"),
                    "quote": quote,
                    "why": (hit or {}).get("why", ""),
                    "rewrite": fix,
                    "source": "human_edit",          # ← 和老师数据严格区分
                    "text_kind": "draft_edited_by_human",
                    "draft_id": row.get("draft_id", ""),
                })
    return rows


def _save(rows, name):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _read(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


if __name__ == "__main__":
    texts = collect_texts()
    print(f"可用文本 {len(texts)} 段")
    if "--rules" in sys.argv:
        rows = rule_pairs(texts)
        _save(rows, "rules.jsonl")
        print(f"规则层配对 {len(rows)} 条 → train/data/rules.jsonl")
    if "--human" in sys.argv:
        rows = human_pairs()
        _save(rows, "human.jsonl")
        print(f"人工修订配对 {len(rows)} 条 → train/data/human.jsonl")
    if "--humanize" in sys.argv:
        n = int(sys.argv[sys.argv.index("--humanize") + 1])
        have = _read("humanize.jsonl")
        print(f"人话改写配对：已有 {len(have)} 条，本轮再跑 {n} 次调用")
        rows = have + humanize_pairs(texts, n)
        _save(rows, "humanize.jsonl")
        print(f"人话改写配对 {len(rows)} 条 → train/data/humanize.jsonl")
    if "--teacher" in sys.argv:
        n = int(sys.argv[sys.argv.index("--teacher") + 1])
        have = _read("teacher.jsonl")
        print(f"老师配对：已有 {len(have)} 条，本轮再跑 {n} 次调用")
        rows = have + teacher_pairs(texts, n)
        _save(rows, "teacher.jsonl")
        print(f"老师配对 {len(rows)} 条 → train/data/teacher.jsonl")
