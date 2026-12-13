"""内存构造的协议样例，只验证计算与拒收规则，不代表有人参与。"""
import json
import unittest

from evaluation.editor_trial import parse, report


def fixture(number=1, manual_ms=9000, filter_ms=6000):
    return {
        "schema": "newsroom-selection-v1",
        "trial_id": f"{number:032x}",
        "self_report_editor": True,
        "first_attempt": True,
        "rounds": [
            {"mode": "manual", "set": "A", "elapsed_ms": manual_ms, "selected": [2, 10],
             "correct": 2, "missed": 0, "incorrect": 0, "filter_used": False, "hidden_count": 0},
            {"mode": "filter", "set": "B", "elapsed_ms": filter_ms, "selected": [3, 9],
             "correct": 2, "missed": 0, "incorrect": 0, "filter_used": True, "hidden_count": 0},
        ],
    }


def decode(record):
    return parse(json.dumps(record))


class TrialTests(unittest.TestCase):
    def test_no_results_without_verified_returns(self):
        self.assertIn("暂无数据", report([]))
        self.assertIn("未汇总", report([decode(fixture())]))
        for field in ("self_report_editor", "first_attempt"):
            self.assertIn("暂无数据", report([decode({**fixture(), field: False})], confirmed=True))

    def test_anonymous_paired_median_uses_same_participants(self):
        records = [fixture(), fixture(2, 3000, 4000), fixture(3, 11000, 10000)]
        records[0]["rounds"].reverse()
        records[1]["rounds"][0]["mode"] = "filter"
        records[1]["rounds"][0]["filter_used"] = True
        records[1]["rounds"][1]["mode"] = "manual"
        records[1]["rounds"][1]["filter_used"] = False
        text = report(list(map(decode, records)), confirmed=True)
        self.assertIn("先手选 1 份，手选 A 组 2 份", text)
        self.assertIn("中位差 +1.000 秒", text)
        for record in records:
            self.assertNotIn(record["trial_id"], text)

    def test_incomplete_filter_use_and_errors_remain_in_accuracy(self):
        error, hidden, unused = fixture(), fixture(2), fixture(3)
        error["rounds"][1].update(selected=[1, 3], correct=1, missed=1, incorrect=1)
        hidden["rounds"][0]["hidden_count"] = 1
        unused["rounds"][1]["filter_used"] = False
        text = report(list(map(decode, [error, hidden, unused])), confirmed=True)
        self.assertIn("全对 2/3 轮，漏选 1 篇，误选 1 篇", text)
        self.assertIn("切到后台 1 份，未使用筛选器 1 份", text)
        self.assertIn("暂无可比用时", text)

    def test_duplicate_submission_or_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            report([decode(fixture())] * 2, confirmed=True)
        with self.assertRaises(ValueError):
            parse('{"schema":"newsroom-selection-v1",' + json.dumps(fixture())[1:])

    def test_inconsistent_or_unexpected_fields(self):
        for fields in ({"mode": "filter"}, {"set": "B"}, {"elapsed_ms": True}, {"elapsed_ms": 0},
                       {"selected": [2, 10, 10]}, {"selected": [0]}, {"selected": [13]},
                       {"selected": []}, {"selected": [10, 2]}, {"correct": False}, {"incorrect": 1},
                       {"hidden_count": -1}, {"filter_used": True}, {"url": "x"}):
            record = fixture()
            record["rounds"][0].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                decode(record)
        for fields in ({"schema": "test"}, {"trial_id": "abc"}, {"self_report_editor": 1},
                       {"first_attempt": 1}, {"name": "extra"}, {"rounds": []}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                decode({**fixture(), **fields})
