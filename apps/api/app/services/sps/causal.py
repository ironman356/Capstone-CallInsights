"""Causal ML for agent behaviors (scikit-learn only).

* Double machine learning (partially linear model, cross-fitted, agent-grouped folds): the average effect of each
  behavior on resolution, as a risk difference, after flexible adjustment for issue mix, call context, the
  customer's opening words, agent tendencies and the other behaviors.
* DR-learner: a per-call effect (uplift) of each behavior given what is known when the agent decides
  (issue mix, prior contacts, the customer's opening words) - the input for a "best next behavior" policy.
* Off-policy evaluation: the estimated resolution gain if agents followed a recommendation policy, scored on
  held-out calls with doubly robust scores.
"""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

CLIP = 0.05


def _clf(seed: int = 0):
    return HistGradientBoostingClassifier(max_depth=4, learning_rate=0.06, max_iter=200, min_samples_leaf=40, l2_regularization=1.0, random_state=seed)


def _proba(model, X) -> np.ndarray:
    p = model.predict_proba(X)
    return p[:, 1] if p.shape[1] == 2 else np.full(len(X), float(model.classes_[0]))


def agent_encoding(agents: np.ndarray, values: np.ndarray, fit_idx: np.ndarray, apply_idx: np.ndarray, prior: float = 20.0) -> np.ndarray:
    """Shrunk per-agent mean of `values` (columns) learned on fit_idx, applied to apply_idx (no leakage across folds)."""
    values = values.reshape(len(values), -1).astype(float)
    glob = values[fit_idx].mean(0)
    sums: dict = {}
    for i in fit_idx:
        s = sums.setdefault(agents[i], [np.zeros(values.shape[1]), 0])
        s[0] += values[i]
        s[1] += 1
    out = np.tile(glob, (len(apply_idx), 1))
    for r, i in enumerate(apply_idx):
        if agents[i] in sums:
            total, count = sums[agents[i]]
            out[r] = (total + prior * glob) / (count + prior)
    return out


def crossfit_nuisances(X: np.ndarray, T: np.ndarray, y: np.ndarray, agents: np.ndarray, *, folds: int = 5, seed: int = 0):
    """Out-of-fold m(X)=P(y|X), e(X)=P(T|X), mu1, mu0 (outcome model with T as a feature). Agent-grouped folds so an
    agent's own calls never inform their nuisance predictions; agent tendencies enter through out-of-fold encodings."""
    n = len(y)
    m_hat, e_hat, mu1, mu0 = (np.zeros(n) for _ in range(4))
    for k, (a, b) in enumerate(GroupKFold(folds).split(X, y, agents)):
        enc_a = agent_encoding(agents, np.column_stack([y, T]), a, a)
        enc_b = agent_encoding(agents, np.column_stack([y, T]), a, b)
        Xa, Xb = np.hstack([X[a], enc_a]), np.hstack([X[b], enc_b])
        m_hat[b] = _proba(_clf(seed + k).fit(Xa, y[a]), Xb)
        e_hat[b] = _proba(_clf(seed + k).fit(Xa, T[a]), Xb) if 0 < T[a].mean() < 1 else T[a].mean()
        out = _clf(seed + k).fit(np.column_stack([Xa, T[a]]), y[a])
        mu1[b] = _proba(out, np.column_stack([Xb, np.ones(len(b))]))
        mu0[b] = _proba(out, np.column_stack([Xb, np.zeros(len(b))]))
    return m_hat, np.clip(e_hat, CLIP, 1 - CLIP), mu1, mu0


def dml_effect(T: np.ndarray, y: np.ndarray, m_hat: np.ndarray, e_hat: np.ndarray, agents: np.ndarray) -> dict:
    """Partially linear DML estimate (risk difference) with agent-clustered standard error."""
    rt, ry = T - e_hat, y - m_hat
    denom = float(np.mean(rt * rt))
    theta = float(np.mean(rt * ry) / denom)
    psi = rt * (ry - theta * rt) / denom
    clusters: dict = {}
    for a, v in zip(agents, psi):
        clusters[a] = clusters.get(a, 0.0) + v
    se = float(np.sqrt(sum(v * v for v in clusters.values())) / len(psi))
    return {"effect": round(theta, 4), "ci": [round(theta - 1.96 * se, 4), round(theta + 1.96 * se, 4)], "se": round(se, 4),
            "prevalence": round(float(T.mean()), 4), "overlap_share": round(float(np.mean((e_hat > CLIP) & (e_hat < 1 - CLIP))), 4)}


def dr_pseudo_outcome(T, y, e_hat, mu1, mu0) -> np.ndarray:
    """Doubly robust score: unbiased (given good nuisances) per-call effect of doing the behavior vs not."""
    return mu1 - mu0 + T * (y - mu1) / e_hat - (1 - T) * (y - mu0) / (1 - e_hat)


def fit_cate(V: np.ndarray, psi: np.ndarray, seed: int = 0):
    """DR-learner second stage: regress the DR scores on what is known when the agent decides."""
    return HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=150, l2_regularization=5.0,
                                         random_state=seed).fit(V, np.clip(psi, -5, 5))


def verdict(d: dict, r: dict) -> str:
    """Same rule as the regression study: supported = both windows' CIs exclude 0 in the same direction."""
    if d["ci"][0] > 0 and r["ci"][0] > 0:
        return "supported_positive"
    if d["ci"][1] < 0 and r["ci"][1] < 0:
        return "supported_negative"
    if d["ci"][0] > 0 and r["effect"] > 0:
        return "suggestive_positive"
    if d["ci"][1] < 0 and r["effect"] < 0:
        return "suggestive_negative"
    return "no_reliable_effect"


def policy_value(Psi: np.ndarray, choice: np.ndarray, agents: np.ndarray, boot: int = 300, seed: int = 0) -> dict:
    """Mean DR score of the behavior each call's policy recommends = estimated resolution gain (risk difference)
    from doing it vs not; CI from an agent-clustered bootstrap."""
    vals = Psi[np.arange(len(choice)), choice]
    est = float(vals.mean())
    uniq = np.unique(agents)
    groups = {a: np.flatnonzero(agents == a) for a in uniq}
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(boot):
        idx = np.concatenate([groups[a] for a in rng.choice(uniq, len(uniq), replace=True)])
        draws.append(vals[idx].mean())
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {"gain": round(est, 4), "ci": [round(float(lo), 4), round(float(hi), 4)]}


def placebo_check(X, T, y, agents, *, n_behaviors: int = 10, seed: int = 0) -> dict:
    """Shuffle each behavior within agent and re-estimate: effects should be ~0 and CIs should exclude 0 ~5% of the time."""
    rng = np.random.default_rng(seed)
    effects, excl = [], 0
    for j in range(min(n_behaviors, T.shape[1])):
        t = T[:, j].copy()
        for a in np.unique(agents):
            idx = np.flatnonzero(agents == a)
            t[idx] = rng.permutation(t[idx])
        m_hat, e_hat, _, _ = crossfit_nuisances(X, t, y, agents, seed=seed)
        d = dml_effect(t, y, m_hat, e_hat, agents)
        effects.append(d["effect"])
        excl += d["ci"][0] > 0 or d["ci"][1] < 0
    return {"behaviors_tested": len(effects), "mean_abs_effect": round(float(np.mean(np.abs(effects))), 4), "ci_excludes_zero": excl}
