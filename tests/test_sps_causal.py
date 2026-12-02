import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.services.sps import causal as cz  # noqa: E402


def confounded(n=4000, seed=0):
    """x makes the behavior more likely AND resolution more likely; the true effect of T is +0.15 only when v=1."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    v = (rng.random(n) < 0.5).astype(float)
    agents = rng.integers(0, 60, n)
    e = 1 / (1 + np.exp(-1.5 * x))
    T = (rng.random(n) < e).astype(float)
    base = np.clip(0.3 + 0.15 * x, 0.02, 0.9)
    y = (rng.random(n) < np.clip(base + 0.30 * T * v, 0, 1)).astype(float)  # average effect = 0.15
    return np.column_stack([x, v]), T, y, agents, v


class CausalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.X, cls.T, cls.y, cls.agents, cls.v = confounded()
        cls.nuis = cz.crossfit_nuisances(cls.X, cls.T, cls.y, cls.agents)

    def test_dml_removes_confounding(self):
        naive = self.y[self.T == 1].mean() - self.y[self.T == 0].mean()
        d = cz.dml_effect(self.T, self.y, self.nuis[0], self.nuis[1], self.agents)
        self.assertGreater(naive, 0.25)  # biased upward by x
        self.assertLess(abs(d["effect"] - 0.15), 0.05)
        self.assertLess(d["ci"][0], 0.15)
        self.assertGreater(d["ci"][1], 0.15)

    def test_dr_learner_finds_heterogeneity_and_policy_gain(self):
        _, e_hat, mu1, mu0 = self.nuis
        psi = cz.dr_pseudo_outcome(self.T, self.y, e_hat, mu1, mu0)
        model = cz.fit_cate(self.v.reshape(-1, 1), psi)
        hi, lo = model.predict(np.array([[1.0], [0.0]]))
        self.assertGreater(hi - lo, 0.15)
        # Two "behaviors": the real one, and a null one with zero effect everywhere.
        Psi = np.column_stack([psi, np.zeros_like(psi)])
        smart = np.where(self.v == 1, 0, 1)
        self.assertGreater(cz.policy_value(Psi, smart, self.agents, boot=50)["gain"], cz.policy_value(Psi, 1 - smart, self.agents, boot=50)["gain"])

    def test_agent_encoding_no_leak(self):
        agents = np.array(["a", "a", "b", "b"])
        enc = cz.agent_encoding(agents, np.array([1.0, 1.0, 0.0, 0.0]), np.array([0, 1]), np.array([2, 3]), prior=0)
        self.assertTrue(np.allclose(enc, 1.0))  # agent b unseen in fit rows -> global mean of fit rows

    def test_verdict(self):
        self.assertEqual(cz.verdict({"effect": 0.1, "ci": [0.02, 0.2]}, {"effect": 0.08, "ci": [0.01, 0.15]}), "supported_positive")
        self.assertEqual(cz.verdict({"effect": -0.1, "ci": [-0.2, -0.02]}, {"effect": -0.05, "ci": [-0.1, 0.01]}), "suggestive_negative")


if __name__ == "__main__":
    unittest.main()
