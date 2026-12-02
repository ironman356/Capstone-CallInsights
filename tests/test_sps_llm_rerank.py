import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services.sps import llm_rerank as lr  # noqa: E402


class RerankTests(unittest.TestCase):
    def test_parse_multi_keeps_only_candidates(self):
        self.assertEqual(lr.parse_rerank('{"issues": [5, "2", 9, 5]}', {2, 5}, multi=True), [5, 2])
        self.assertIsNone(lr.parse_rerank('{"issues": [9]}', {2, 5}, multi=True))
        self.assertIsNone(lr.parse_rerank("not json", {2}, multi=True))

    def test_parse_single(self):
        self.assertEqual(lr.parse_rerank('answer: {"issue": 3}', {1, 3}, multi=False), [3])
        self.assertIsNone(lr.parse_rerank('{"issue": "x"}', {1, 3}, multi=False))

    def test_prompt_lists_candidates(self):
        prompt = lr.rerank_prompt("my escrow went up", [(5, "Homeowner Insurance", "policy changes"), (6, "Payoff", "")], multi=True)
        self.assertIn("5: Homeowner Insurance - policy changes", prompt)
        self.assertIn("6: Payoff", prompt)
        self.assertIn('"issues"', prompt)

    def test_top_k(self):
        self.assertEqual(lr.top_k(np.array([[0.1, 0.9, 0.5]]), 2).tolist(), [[1, 2]])

    def test_judge_scores(self):
        self.assertEqual(lr.llm_judge_scores(["resolved", "partially_resolved", "escalated", None]).tolist(), [1.0, 0.5, 0.0, 0.5])

    def test_run_rerank_resumes_from_cache(self):
        calls = []

        def judge(prompt):
            calls.append(prompt)
            return '{"issues": [1]}'

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.jsonl"
            cands = [[(1, "a", ""), (2, "b", "")]] * 2
            first = lr.run_rerank("t", ["c1", "c2"], ["x", "y"], cands, judge, multi=True, cache=cache, workers=1, log=lambda m: None)
            again = lr.run_rerank("t", ["c1", "c2"], ["x", "y"], cands, judge, multi=True, cache=cache, workers=1, log=lambda m: None)
        self.assertEqual(first, {"c1": [1], "c2": [1]})
        self.assertEqual(again, first)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
