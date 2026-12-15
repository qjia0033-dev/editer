"""Public regression set. Run from the repository root with unittest discover."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from evaluation import retrieval_check as check


@contextmanager
def independent_run(*args):
    with TemporaryDirectory() as folder:
        # A developer might have chosen remote retrieval or supplied a persistent path.
        # Neither should change the local check or leave behind a store.
        sandbox = Path(folder)
        result = subprocess.run(
            [sys.executable, str(check.ROOT / "evaluation/retrieval_check.py"), *args],
            cwd=sandbox, capture_output=True, text=True, timeout=60,
            env={**os.environ, "RETRIEVAL_MODE": "dense", "RERANK": "on",
                 "STYLE_STORE_PATH": str(sandbox / "do-not-create.json")})
        yield result, sandbox


class RetrievalCheckTests(unittest.TestCase):
    def test_reproduces_snapshot_without_workspace_writes(self):
        with independent_run("--verify") as (result, sandbox):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(sandbox.iterdir()), [])

    def test_sample_cannot_be_its_own_query(self):
        desks, events, key, _ = check.load()
        desks["samples"][0][2] = desks["requests"][0][2]
        with self.assertRaisesRegex(ValueError, "相同"):
            check.check_inputs(desks, events, key)

    def test_missing_request_label_rejected(self):
        desks, events, key, _ = check.load()
        key["references"].pop("Q01")
        with self.assertRaisesRegex(ValueError, "来稿"):
            check.check_inputs(desks, events, key)

    def test_wrong_library_rejected(self):
        desks, events, key, _ = check.load()
        key["references"]["Q01"]["快讯"] = key["references"]["Q01"]["读者问答"]
        with self.assertRaisesRegex(ValueError, "栏目"):
            check.check_inputs(desks, events, key)

    def test_double_judgment_rejected(self):
        desks, events, key, _ = check.load()
        key["comparisons"]["其他新闻"].append("A1")
        with self.assertRaisesRegex(ValueError, "一个答案"):
            check.check_inputs(desks, events, key)

    def test_empty_and_second_place_rankings(self):
        predictions = [
            {"mode": mode, "library": library, "id": qid, "subject": "试题",
             "results": {"3": {"selected": selection, "status": status},
                         "5": {"selected": ["wrong", "target"]}}}
            for mode in check.MODES for library in (None, "desk")
            for qid, selection, status in (("a", [], "low_match"), ("b", ["wrong", "target"], "matched"))
        ]
        refs = {qid: {"desk": "target"} for qid in ("a", "b")}
        for metrics in check.score_style(predictions, refs):
            self.assertEqual(metrics["count"], 2)
            self.assertEqual(metrics["empty_3"], 1)
            self.assertEqual(metrics["recall_1"], 0)
            self.assertEqual(metrics["recall_3"], .5)
            self.assertEqual(metrics["recall_5"], 1)
            self.assertEqual(metrics["mrr_3"], .25)

    def test_judgment_is_separate_from_prediction(self):
        rows = [{"new": "x", "flagged": True}, {"new": "y", "flagged": False}]
        labels = {"转载": ["x"], "其他新闻": ["y"]}
        self.assertEqual(check.score_pairs(rows, labels)["f1"], 1)
        labels = {"转载": ["y"], "其他新闻": ["x"]}
        result = check.score_pairs(rows, labels)
        self.assertEqual((result["fp"], result["fn"], result["f1"]), (1, 1, 0))
        self.assertNotIn("same_event", rows[0])

    def test_all_public_references_have_one_case_per_condition(self):
        _, _, key, _ = check.load()
        results = json.loads(check.CARD.read_text(encoding="utf-8"))
        tasks = [(qid, desk) for qid, answers in key["references"].items() for desk in answers]
        self.assertEqual(len(results["style"]), len(check.MODES) * 2)
        for variant in results["style"]:
            self.assertCountEqual([(case["id"], case["desk"]) for case in variant["cases"]], tasks)
        self.assertCountEqual([row["new"] for row in results["dedup"]["cases"]],
                              [aid for ids in key["comparisons"].values() for aid in ids])
