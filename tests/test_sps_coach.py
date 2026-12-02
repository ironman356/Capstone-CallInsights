import sys
import unittest
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services.sps import coach as ch  # noqa: E402


class KeywordModel:
    """Stands in for the fitted BehaviorModel: type 0 = timeline, 1 = transfer, 2 = spanish."""

    def predict(self, sentences):
        out = []
        for s in sentences:
            s = s.lower()
            out.append(0 if "business days" in s else 1 if "transfer" in s else 2 if "gracias" in s else -1)
        return np.array(out)


def effect(j, verdict, odds):
    return {"type_id": j, "verdict": verdict, "odds_ratio": odds, "or_ci": [odds * 0.8, odds * 1.2], "replication_odds_ratio": odds}


CONFIG = {
    "label": "test",
    "outcome": "synthetic",
    "grouping": {"approach": "keyword", "k": 3},
    "named_by_llm": True,
    "types": {
        "0": {"type_id": 0, "name": "Give a timeline", "actionable": True, "examples": ["It posts in five business days", "Your payoff quote arrives in two business days"]},
        "1": {"type_id": 1, "name": "Transfer the call", "actionable": True, "examples": []},
        "2": {"type_id": 2, "name": "Speak Spanish", "actionable": False, "examples": ["gracias"]},
    },
    "issues": {"0": {"issue_id": 0, "name": "Payoff"}, "1": {"issue_id": 1, "name": "Escrow"}},
    "overall": [effect(0, "supported_positive", 1.5), effect(2, "supported_positive", 3.0), effect(1, "supported_negative", 0.5)],
    "mixes": [
        {"issues": [0], "calls": 300, "resolved_rate": 0.3, "recommended": [{**effect(0, "supported_positive", 2.0), "examples": ["Your payoff quote arrives in two business days"]}],
         "avoid": [effect(1, "supported_negative", 0.4)]},
        {"issues": [0, 1], "calls": 120, "resolved_rate": 0.2, "recommended": [{**effect(2, "supported_positive", 4.0), "examples": ["gracias"]}], "avoid": []},
    ],
}


def detector():
    texts = ["i need a payoff quote", "payoff amount please", "my escrow went up", "escrow shortage letter", "payoff and escrow both", "escrow and payoff refund"]
    Y = np.array([[1, 0], [1, 0], [0, 1], [0, 1], [1, 1], [1, 1]])
    vec = TfidfVectorizer().fit(texts)
    return {"vec": vec, "clf": OneVsRestClassifier(LogisticRegression(C=10)).fit(vec.transform(texts), Y), "issue_ids": [0, 1]}


class CoachTests(unittest.TestCase):
    def setUp(self):
        self.coach = ch.TurnCoach(CONFIG, detector(), KeywordModel(), issue_threshold=0.5)

    def test_recommends_mix_behavior_with_example(self):
        out = self.coach.recommend([{"speaker": "Customer", "text": "I need a payoff quote"}])
        self.assertEqual(out["issue_mix"]["issues"], [0])
        self.assertEqual(out["do"][0]["name"], "Give a timeline")
        self.assertEqual(out["do"][0]["scope"], "issue_mix")
        self.assertIn("payoff", out["suggested_line"].lower())
        self.assertEqual(out["avoid"][0]["name"], "Transfer the call")

    def test_non_actionable_types_never_recommended(self):
        out = self.coach.recommend([{"speaker": "Customer", "text": "payoff and escrow both"}])
        self.assertEqual(out["issue_mix"]["issues"], [0, 1])
        self.assertNotIn("Speak Spanish", [d["name"] for d in out["do"]])
        self.assertEqual(out["do"][0]["name"], "Give a timeline")  # falls back to the overall positive
        self.assertEqual(out["do"][0]["scope"], "overall")

    def test_tracks_used_behaviors(self):
        turns = [{"speaker": "Customer", "text": "payoff amount please"}, {"speaker": "Agent", "text": "Let me transfer you to payoffs now."},
                 {"speaker": "Customer", "text": "ok"}, {"speaker": "Agent", "text": "It posts in five business days for sure."}]
        out = self.coach.recommend(turns)
        self.assertTrue(out["avoid"][0]["already_used"])
        self.assertTrue(out["do"][-1]["already_used"])
        self.assertIsNone(out["suggested_line"])
        self.assertEqual([u["name"] for u in out["used_behaviors"]], ["Transfer the call", "Give a timeline"])

    def test_empty_conversation(self):
        out = self.coach.recommend([])
        self.assertEqual(out["detected_issues"], [])
        self.assertIsNone(out["issue_mix"])
        self.assertEqual(out["do"][0]["scope"], "overall")

    def test_parse_name(self):
        self.assertEqual(ch.parse_name('ok {"name": "Give the routing number", "description": "d", "actionable": false, "note": "n"}', "behavior")["actionable"], False)
        self.assertIsNone(ch.parse_name("no json", "issue"))
        self.assertIsNone(ch.parse_name('{"name": ""}', "issue"))


if __name__ == "__main__":
    unittest.main()
