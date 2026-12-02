"""Which agent behaviors go with resolution on real SPS calls (Phase 6-7).

Design (observational, so associations, not proven causes):
- Discovery on calls before DISCOVERY_END, replication on later calls (out-of-time).
- Raw within-issue comparisons: rate with vs without a behavior, Wilson 95% CIs, Fisher
  exact test, Benjamini-Hochberg q across all issue x behavior tests.
- Adjusted model: logistic regression of the outcome on all behaviors + issue + controls
  (log turns, prior contacts, agent word share, month) + agent fixed effects; 95% CIs from an
  agent-clustered bootstrap. A behavior is "supported" when its adjusted odds ratio CI
  excludes 1 in discovery AND the replication estimate points the same way with its CI
  excluding 1.
- Model approaches: see approaches.py.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np
from scipy.stats import fisher_exact
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression

from app.services.sps.behaviors import BEHAVIOR_LABELS
from app.services.sps.issues import ISSUE_LABELS

DISCOVERY_END = "2026-03-01"
MIN_ARM = 30


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(centre - half, 4), round(centre + half, 4))


def bh(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    q = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, pvalues[i] * m / rank)
        q[i] = running
    return q


# ---------------------------------------------------------------- raw comparisons
def raw_comparisons(rows: list[dict], target: str) -> list[dict]:
    by_issue: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_issue[row["issue"]].append(row)
        by_issue["__all__"].append(row)
    results = []
    for issue, items in by_issue.items():
        for behavior in BEHAVIOR_LABELS:
            with_b = [r[target] for r in items if behavior in r["behaviors"]]
            without = [r[target] for r in items if behavior not in r["behaviors"]]
            if len(with_b) < MIN_ARM or len(without) < MIN_ARM:
                continue
            a, b = sum(with_b), len(with_b) - sum(with_b)
            c, d = sum(without), len(without) - sum(without)
            results.append(
                {
                    "issue": issue,
                    "behavior": behavior,
                    "n_with": len(with_b),
                    "n_without": len(without),
                    "rate_with": round(a / len(with_b), 4),
                    "rate_without": round(c / len(without), 4),
                    "diff": round(a / len(with_b) - c / len(without), 4),
                    "ci_with": wilson(a, len(with_b)),
                    "ci_without": wilson(c, len(without)),
                    "p": float(fisher_exact([[a, b], [c, d]])[1]),
                }
            )
    for row, q in zip(results, bh([r["p"] for r in results])):
        row["q"] = round(q, 5)
    return results


# ---------------------------------------------------------------- adjusted model
def _design(rows: list[dict], vectorizer: DictVectorizer | None = None):
    feats = []
    for r in rows:
        f = {f"b:{b}": 1 for b in r["behaviors"]}
        f[f"issue={r['issue']}"] = 1
        f[f"agent={r['agent_id']}"] = 1
        f[f"month={r['month']}"] = 1
        f["log_turns"] = math.log1p(r["turn_count"])
        f["prior_contacts"] = min(r["prior_contacts_30d"], 5)
        f["agent_word_share"] = r["agent_word_share"]
        feats.append(f)
    if vectorizer is None:
        vectorizer = DictVectorizer()
        return vectorizer.fit_transform(feats), vectorizer
    return vectorizer.transform(feats), vectorizer


def _behavior_coefs(rows: list[dict], target: str) -> dict[str, float]:
    X, vec = _design(rows)
    y = np.array([r[target] for r in rows], dtype=int)
    if len(set(y)) < 2:
        return {}
    model = LogisticRegression(C=1.0, max_iter=2000).fit(X, y)
    names = vec.get_feature_names_out()
    return {n[2:]: float(c) for n, c in zip(names, model.coef_[0]) if n.startswith("b:")}


def adjusted_effects(rows: list[dict], target: str, *, boot: int = 100, seed: int = 0) -> dict[str, dict]:
    point = _behavior_coefs(rows, target)
    by_agent: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_agent[r["agent_id"]].append(r)
    agents = list(by_agent)
    rng = np.random.default_rng(seed)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(boot):
        sample = [r for a in rng.choice(agents, size=len(agents), replace=True) for r in by_agent[a]]
        for k, v in _behavior_coefs(sample, target).items():
            draws[k].append(v)
    out = {}
    for behavior, coef in point.items():
        values = draws.get(behavior, [])
        lo, hi = (np.percentile(values, [2.5, 97.5]) if len(values) >= 20 else (float("nan"), float("nan")))
        out[behavior] = {
            "odds_ratio": round(math.exp(coef), 3),
            "or_ci": [round(math.exp(lo), 3), round(math.exp(hi), 3)],
            "prevalence": round(sum(behavior in r["behaviors"] for r in rows) / len(rows), 4),
        }
    return out


def behavior_verdicts(discovery: dict, replication: dict) -> list[dict]:
    rows = []
    for behavior, d in discovery.items():
        r = replication.get(behavior, {})
        d_lo, d_hi = d["or_ci"]
        r_lo, r_hi = r.get("or_ci", [float("nan"), float("nan")])
        if d_lo > 1 and r_lo > 1:
            verdict = "supported_positive"
        elif d_hi < 1 and r_hi < 1:
            verdict = "supported_negative"
        elif (d_lo > 1 and r.get("odds_ratio", 1) > 1) or (d_hi < 1 and r.get("odds_ratio", 1) < 1):
            verdict = "suggestive"
        else:
            verdict = "no_reliable_effect"
        rows.append({"behavior": behavior, "label": BEHAVIOR_LABELS.get(behavior, behavior), "discovery": d, "replication": r, "verdict": verdict})
    order = {"supported_positive": 0, "suggestive": 1, "supported_negative": 2, "no_reliable_effect": 3}
    return sorted(rows, key=lambda x: (order[x["verdict"]], -x["discovery"]["odds_ratio"]))


# ---------------------------------------------------------------- playbook
def build_playbook(rows: list[dict], raw: list[dict], verdicts: list[dict], turns_by_call: dict[str, list[dict]], target: str) -> dict:
    supported = {v["behavior"] for v in verdicts if v["verdict"] in {"supported_positive", "suggestive"}}
    harmful = {v["behavior"] for v in verdicts if v["verdict"] == "supported_negative"}
    raw_by_issue = defaultdict(dict)
    for r in raw:
        raw_by_issue[r["issue"]][r["behavior"]] = r
    by_issue: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_issue[r["issue"]].append(r)
    issues = []
    for issue, items in sorted(by_issue.items(), key=lambda kv: -len(kv[1])):
        rate = sum(r[target] for r in items) / len(items)
        recs = []
        for behavior in BEHAVIOR_LABELS:
            stat = raw_by_issue[issue].get(behavior)
            if not stat or behavior not in supported or stat["diff"] <= 0:
                continue
            examples = []
            for r in items:
                if not r[target] or behavior not in r["behaviors"]:
                    continue
                for turn_no in r["evidence_turns"].get(behavior, [])[:1]:
                    text = turns_by_call[r["call_id"]][turn_no - 1]["text"]
                    if 40 <= len(text) <= 260 and "[" not in text:
                        examples.append({"call_id": r["call_id"], "turn": turn_no, "agent_said": text})
                if len(examples) >= 3:
                    break
            recs.append({"behavior": behavior, "label": BEHAVIOR_LABELS[behavior], "rate_with": stat["rate_with"], "rate_without": stat["rate_without"], "n_with": stat["n_with"], "q": stat["q"], "examples": examples})
        avoid = [
            {"behavior": b, "label": BEHAVIOR_LABELS[b], "rate_with": raw_by_issue[issue][b]["rate_with"], "rate_without": raw_by_issue[issue][b]["rate_without"]}
            for b in harmful
            if b in raw_by_issue[issue] and raw_by_issue[issue][b]["diff"] < 0
        ]
        issues.append(
            {
                "issue": issue,
                "label": ISSUE_LABELS.get(issue, issue),
                "calls": len(items),
                "resolution_rate": round(rate, 4),
                "recommended_behaviors": sorted(recs, key=lambda x: -(x["rate_with"] - x["rate_without"])),
                "avoid": avoid,
            }
        )
    return {"target": target, "issues": issues}


def describe(rows: list[dict]) -> dict:
    out = Counter(r["outcome"] for r in rows)
    return {
        "calls": len(rows),
        "outcomes": dict(out.most_common()),
        "resolved_rate": round(sum(r["resolved"] for r in rows) / len(rows), 4),
        "fcr_7d_rate": round(sum(r["fcr_7d"] for r in rows) / len(rows), 4),
        "issues": dict(Counter(r["issue"] for r in rows).most_common()),
        "behavior_prevalence": {b: round(sum(b in r["behaviors"] for r in rows) / len(rows), 4) for b in BEHAVIOR_LABELS},
    }
