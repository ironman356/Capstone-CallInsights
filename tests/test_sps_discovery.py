import random
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services.sps import discovery as dz  # noqa: E402

THEMES = {
    "escrow": ("escrow shortage analysis", "my escrow went up shortage"),
    "insurance": ("homeowners insurance policy premium", "insurance policy premium was not paid"),
    "payoff": ("payoff quote statement", "need a payoff quote to refinance"),
    "login": ("online portal login password", "cannot login online password reset"),
    "latefee": ("late fee waiver charge", "why was I charged a late fee waiver"),
    "taxform": ("year end tax form interest", "need my tax form for interest"),
}


def synthetic(n=480, seed=0):
    rng = random.Random(seed)
    reasons, customers, truth = [], [], []
    names = list(THEMES)
    for i in range(n):
        picked = rng.sample(names, 2 if i % 3 == 0 else 1)
        reasons.append("The customer called to inquire regarding " + " and ".join(THEMES[p][0] for p in picked) + " in January.")
        customers.append(" ".join(THEMES[p][1] for p in picked) + " thank you")
        truth.append(set(picked))
    return reasons, customers, truth


class CleanerTests(unittest.TestCase):
    def test_drops_words_customers_never_say_and_calendar(self):
        reasons, customers, _ = synthetic()
        cleaner = dz.Cleaner(min_df=5).fit(reasons, customers)
        self.assertIn("inquire", cleaner.dropped)
        self.assertIn("regarding", cleaner.dropped)
        self.assertNotIn("escrow", cleaner.dropped)
        cleaned = cleaner.clean("Customer called to inquire regarding escrow in January [NUM]")
        self.assertIn("escrow", cleaned)
        self.assertNotIn("january", cleaned)
        self.assertNotIn("num", cleaned)
        self.assertNotIn("inquire", cleaned)

    def test_clauses_split_multi_issue_reason(self):
        reasons, customers, _ = synthetic()
        cleaner = dz.Cleaner(min_df=5).fit(reasons, customers)
        parts = dz.clauses("Customer asked about escrow shortage analysis and homeowners insurance policy premium.", cleaner)
        self.assertEqual(len(parts), 2)


class IssueModelTests(unittest.TestCase):
    def test_nmf_recovers_multi_issue_calls(self):
        reasons, customers, truth = synthetic()
        cleaner = dz.Cleaner(min_df=5).fit(reasons, customers)
        model = dz.IssueModel("nmf", 6, cleaner).fit(reasons)
        assigned = model.assign(reasons)
        # Map each discovered issue to the theme it most overlaps with.
        Y = dz._indicator(assigned, 6)
        mapping = {}
        for j in range(6):
            members = [truth[i] for i in range(len(truth)) if Y[i, j]]
            mapping[j] = max(THEMES, key=lambda t: sum(t in m for m in members))
        self.assertEqual(len(set(mapping.values())), 6)
        correct = sum({mapping[j] for j in a} == t for a, t in zip(assigned, truth))
        self.assertGreater(correct / len(truth), 0.9)

    def test_tfidf_kmeans_assigns_clause_clusters(self):
        reasons, customers, truth = synthetic()
        cleaner = dz.Cleaner(min_df=5).fit(reasons, customers)
        assigned = dz.IssueModel("tfidf_kmeans", 6, cleaner).fit(reasons).assign(reasons)
        self.assertGreater(np.mean([len(a) == len(t) for a, t in zip(assigned, truth)]), 0.9)

    def test_matched_jaccard_is_label_permutation_invariant(self):
        A = np.array([[1, 0], [0, 1], [1, 1]])
        self.assertAlmostEqual(dz.matched_jaccard(A, A[:, ::-1]), 1.0)

    def test_at_least_one_label(self):
        pred = dz.at_least_one(np.array([[0.1, 0.2], [0.9, 0.6]]))
        self.assertEqual(pred.tolist(), [[0, 1], [1, 1]])


if __name__ == "__main__":
    unittest.main()
