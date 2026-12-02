import random
import sys
import unittest
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services.sps import behavior_discovery as bd  # noqa: E402

STYLES = {
    "timeline": ["you will see it within five business days", "it takes about seven to ten business days to post", "expect that in three business days"],
    "options": ["you have two options here a repayment plan or a modification", "another option would be to spread the shortage", "one option is to pay the shortage"],
    "hold": ["please bear with me one moment while i pull that up", "one moment while i check the account", "give me one moment while i look"],
    "verify": ["can you verify the property address for me", "please verify your date of birth", "please verify the last four of your social"],
    "transfer": ["i am going to transfer you to another department", "let me transfer the call to a specialist", "i will transfer you to the escalation team"],
}


def synthetic_calls(n=600, seed=0):
    """Calls whose resolution depends on the agent giving a timeline (+) or transferring (-); issue 1 amplifies timeline."""
    rng = random.Random(seed)
    calls = []
    for i in range(n):
        used = [s for s in STYLES if rng.random() < 0.5]
        issues = {0} if i % 2 else {0, 1}
        logit = -0.3 + 1.6 * ("timeline" in used) + (1.2 * ("timeline" in used) if 1 in issues else 0) - 1.6 * ("transfer" in used)
        resolved = rng.random() < 1 / (1 + np.exp(-logit))
        turns = []
        for s in used:
            turns.append({"speaker": "Customer", "text": "okay thank you"})
            turns.append({"speaker": "Agent", "text": rng.choice(STYLES[s]).capitalize() + "."})
        turns += [{"speaker": "Customer", "text": "great"}, {"speaker": "Agent", "text": "Thank you for calling, have a great day."}] * 3
        calls.append({"turns": turns, "used": set(used), "issues": issues, "resolved": int(resolved), "agent": f"a{i % 30}"})
    return calls


def build(calls):
    owner, norm, truth = [], [], []
    for i, c in enumerate(calls):
        for _, _, s in bd.agent_units(c["turns"]):
            owner.append(i)
            norm.append(bd.normalize(s))
            truth.append(next((k for k, v in STYLES.items() if any(bd.normalize(x) == norm[-1] for x in v)), "closing"))
    return np.array(owner), norm, truth


class UnitTests(unittest.TestCase):
    def test_closing_excluded_and_placeholders_removed(self):
        turns = [{"speaker": "Agent", "text": "Let me pull up [ACCOUNT_NUMBER] for you now."}, {"speaker": "Customer", "text": "ok"},
                 {"speaker": "Customer", "text": "thanks"}, {"speaker": "Agent", "text": "Have a great day."}]
        units = bd.agent_units(turns)
        self.assertEqual(len(units), 1)
        self.assertNotIn("account", bd.normalize(units[0][2]))

    def test_frequent_mixes(self):
        sets = [frozenset({0, 1})] * 120 + [frozenset({2})] * 50
        self.assertEqual(bd.frequent_mixes(sets, min_calls=100), [(0,), (1,), (0, 1)])

    def test_verdict(self):
        self.assertEqual(bd.verdict({"odds_ratio": 2, "or_ci": [1.2, 3]}, {"odds_ratio": 1.8, "or_ci": [1.1, 2.5]}), "supported_positive")
        self.assertEqual(bd.verdict({"odds_ratio": 2, "or_ci": [1.2, 3]}, {"odds_ratio": 1.3, "or_ci": [0.8, 2.5]}), "suggestive_positive")
        self.assertEqual(bd.verdict({"odds_ratio": 0.5, "or_ci": [0.3, 0.8]}, {"odds_ratio": 0.6, "or_ci": [0.4, 0.9]}), "supported_negative")
        self.assertEqual(bd.verdict({"odds_ratio": 1.1, "or_ci": [0.8, 1.5]}, {"odds_ratio": 2, "or_ci": [1.5, 3]}), "no_reliable_effect")


class DiscoveryAndEffectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls = synthetic_calls()
        cls.owner, cls.norm, cls.truth = build(cls.calls)
        cls.vec = bd.TfidfVectorizer(token_pattern=bd.WORD, ngram_range=(1, 2), min_df=2, sublinear_tf=True).fit(cls.norm)
        cls.X = cls.vec.transform(cls.norm)

    def test_kmeans_recovers_behavior_styles(self):
        kinds = sorted(set(self.truth))  # the five styles + the closing that falls inside the first 75%
        unique = sorted(set(self.norm))  # the pipeline fits on unique sentences so repeats do not dominate
        model = bd.BehaviorModel("tfidf_kmeans", len(kinds), self.vec, n_init=20).fit_matrix(self.vec.transform(unique))
        labels, _ = model.predict_matrix(self.X)
        purity = sum(max(sum(t == s for t, l in zip(self.truth, labels) if l == j) for s in kinds) for j in range(len(kinds))) / len(labels)
        self.assertGreater(purity, 0.95)

    def test_effects_find_positive_negative_and_issue_interaction(self):
        labels = np.array([list(STYLES).index(t) if t in STYLES else -1 for t in self.truth])
        n = len(self.calls)
        B = bd.call_matrix(labels, self.owner, n, len(STYLES))
        I = np.array([[1.0, float(1 in c["issues"])] for c in self.calls])
        C = np.zeros((n, 1))
        agents = np.array([c["agent"] for c in self.calls])
        idx = {a: j for j, a in enumerate(sorted(set(agents)))}
        A = csr_matrix((np.ones(n), (np.arange(n), [idx[a] for a in agents])), shape=(n, len(idx)))
        y = np.array([c["resolved"] for c in self.calls])
        fit = bd.fit_effects(B, I, C, A, y, agents, interactions=False, boot=30, n_jobs=1)
        timeline, transfer = list(STYLES).index("timeline"), list(STYLES).index("transfer")
        self.assertGreater(bd.mix_effect(fit, timeline, None)["or_ci"][0], 1)
        self.assertLess(bd.mix_effect(fit, transfer, None)["or_ci"][1], 1)
        inter = bd.fit_effects(B, I, C, A, y, agents, interactions=True, boot=0, n_jobs=1)
        self.assertGreater(bd.mix_effect(inter, timeline, (0, 1))["odds_ratio"], bd.mix_effect(inter, timeline, (0,))["odds_ratio"])

    def test_benchmark_runs_and_ranks(self):
        n = len(self.calls)
        y = np.array([c["resolved"] for c in self.calls])
        I = np.array([[1.0, float(1 in c["issues"])] for c in self.calls])
        counter = bd.CountVectorizer(token_pattern=bd.WORD, ngram_range=(1, 2), min_df=2, binary=True).fit(self.norm)
        fit_idx = np.arange(len(self.norm))
        tr, te = np.arange(0, 400), np.arange(400, n)
        results, fitted = bd.benchmark(self.X, None, self.owner, None, fit_idx, counter.transform(self.norm), counter.get_feature_names_out(),
                                       I, y, tr, te, approaches=("tfidf_kmeans", "nmf"), k_grid=(4, 6), vec=self.vec, log=lambda m: None)
        self.assertEqual(len(results), 4)
        self.assertTrue(all("mean_rank" in r for r in results))
        self.assertGreater(results[0]["outcome_signal_auc"], 0.6)


if __name__ == "__main__":
    unittest.main()
