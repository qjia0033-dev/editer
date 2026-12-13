"""离线核对和汇总 newsroom-selection-v1。仅打印组级统计，默认仅验格式。"""
import argparse
import json
import re
from pathlib import Path
from statistics import median

ANSWERS = {"A": {2, 10}, "B": {3, 9}}
FIELDS = {"schema", "trial_id", "self_report_editor", "first_attempt", "rounds"}
ROUND_FIELDS = {"mode", "set", "elapsed_ms", "selected", "correct", "missed", "incorrect",
                "filter_used", "hidden_count"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "JSON 有重复字段")
    return obj


def integer(n, minimum=0):
    return type(n) is int and minimum <= n <= 2**53 - 1


def parse(text):
    """严格检查浏览器的原始导出，不采信未经复算的答题分数。"""
    try:
        data = json.loads(text, object_pairs_hook=unique_keys)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("JSON 无法解析") from exc
    require(isinstance(data, dict) and data.keys() == FIELDS, "顶层字段不符")
    require(data["schema"] == "newsroom-selection-v1", "版本不符")
    require(isinstance(data["trial_id"], str) and re.fullmatch("[0-9a-f]{32}", data["trial_id"]), "编号不符")
    require(all(type(data[k]) is bool for k in ("self_report_editor", "first_attempt")), "自报选项不符")
    rounds = data["rounds"]
    require(isinstance(rounds, list) and len(rounds) == 2, "必须有两轮")
    for row in rounds:
        require(isinstance(row, dict) and row.keys() == ROUND_FIELDS, "轮次字段不符")
        require(row["mode"] in ("manual", "filter") and row["set"] in ("A", "B"), "模式或题组不符")
        require(integer(row["elapsed_ms"], 1) and integer(row["hidden_count"]), "计时或后台次数无效")
        require(type(row["filter_used"]) is bool, "筛选标志无效")
        require(row["mode"] != "manual" or not row["filter_used"], "手选轮不能使用筛选器")
        ids = row["selected"]
        require(isinstance(ids, list) and 1 <= len(ids) <= 12 and
                all(integer(x, 1) and x <= 12 for x in ids) and ids == sorted(set(ids)), "选中文章行号无效")
        chosen, expected = set(ids), ANSWERS[row["set"]]
        counts = {"correct": len(chosen & expected), "missed": len(expected - chosen),
                  "incorrect": len(chosen - expected)}
        require(all(integer(row[k]) and row[k] == n for k, n in counts.items()), "得分与选择不一致")
    require(rounds[0]["mode"] != rounds[1]["mode"] and rounds[0]["set"] != rounds[1]["set"], "模式或题组重复")
    return data


def report(records, *, confirmed=False):
    require(len({r["trial_id"] for r in records}) == len(records), "同一试用编号重复，请核对后只保留一份")
    if not records:
        return "暂无数据。未提供自愿回传的记录。"
    if not confirmed:
        return f"仅校验格式。{len(records)} 份记录合格，来源未经确认，未汇总。"
    eligible = [r["rounds"] for r in records if r["self_report_editor"] and r["first_attempt"]]
    n = len(eligible)
    lines = [f"收到 {len(records)} 份。自报有采编经验且首次独立参加 {n} 份，其余排除。"]
    if not n:
        return lines[0] + "\n暂无数据。没有符合条件的配对记录。"
    lines.append("仅描述本次虚构选稿任务，不能推算客户工时。")
    pairs = [{row["mode"]: row for row in rounds} for rounds in eligible]
    for mode, label in (("manual", "手选"), ("filter", "提供筛选器")):
        rows = [p[mode] for p in pairs]
        missed = sum(r["missed"] for r in rows)
        extra = sum(r["incorrect"] for r in rows)
        perfect = sum(not (r["missed"] or r["incorrect"]) for r in rows)
        lines.append(f"{label}　全对 {perfect}/{n} 轮，漏选 {missed} 篇，误选 {extra} 篇。")
    interrupted = sum(any(r["hidden_count"] for r in pair.values()) for pair in pairs)
    unused = sum(not p["filter"]["filter_used"] for p in pairs)
    lines.append(f"切到后台 {interrupted} 份，未使用筛选器 {unused} 份。两项可能重叠。")
    comparable = [p for p in pairs if p["filter"]["filter_used"] and
                  all(not (r["hidden_count"] or r["missed"] or r["incorrect"]) for r in p.values())]
    if not comparable:
        return "\n".join(lines + ["暂无可比用时。"])
    manual = [p["manual"]["elapsed_ms"] for p in comparable]
    filtered = [p["filter"]["elapsed_ms"] for p in comparable]
    difference = [m - f for m, f in zip(manual, filtered)]
    first = sum(next(iter(p)) == "manual" for p in comparable)
    group_a = sum(p["manual"]["set"] == "A" for p in comparable)
    lines.extend([
        f"两轮全对、未切后台且实际筛选 {len(comparable)} 份，其中先手选 {first} 份，手选 A 组 {group_a} 份。",
        f"配对用时中位数　手选 {median(manual)/1000:.3f} 秒，筛选 {median(filtered)/1000:.3f} 秒。",
        f"逐份计算手选减筛选，中位差 {median(difference)/1000:+.3f} 秒。正值表示筛选更快。",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirmed", action="store_true", help="已人工确认自愿回传且一人一份，无测试或模拟文件")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    records = []
    for i, path in enumerate(args.files, 1):
        try:
            records.append(parse(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError):
            parser.error(f"第 {i} 份不是可读的 UTF-8 文件")
        except ValueError as exc:
            parser.error(f"第 {i} 份格式无效。{exc}")
    try:
        print(report(records, confirmed=args.confirmed))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
