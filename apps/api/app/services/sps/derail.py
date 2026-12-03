"""Turn-by-turn resolution risk: "where did this call go wrong, and why?"

For every call we recompute, after each turn, the predicted chance that the call ends resolved, using only what is
known up to that turn:

- the issue mix (data-discovered issues, from the customer's words),
- prior contacts in the last 30 days,
- which of the 30 data-discovered agent behaviors have been used so far,
- simple warning cues said so far (customer: "already called", "supervisor", ...; agent: "unable to", "transfer", ...),
- how far into the call we are (log turn number).

One logistic regression is fit on prefix snapshots of the Jan-Feb calls (each call weighted equally), and scored on
the held-out March calls. Jan-Feb calls get out-of-fold scores (5 folds), so every score shown in the app is out-of-sample.

The derail turn is the turn with the largest drop in that probability; the reasons are the inputs that changed at that
turn, ranked by their contribution (coefficient x change), joined with the behavior's Double ML effect from the causal
study. This is a model's best explanation, not proof: it is validated by checking that calls flagged as derailed on
held-out March data are in fact resolved less often.

Also flags a compliance pattern Anthony described for foreclosure-notice calls: the agent offering assistance options
before the customer asked for help.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

DISCOVERY_END = "2026-03-01"

CUES: dict[str, tuple[str, re.Pattern[str], str]] = {
    # key: (speaker, pattern, display text)
    "cust_repeat": ("Customer", re.compile(r"already called|called (?:\w+ ){0,2}(?:before|again|times|last week|yesterday)|(?:second|third|fourth) time|keep calling|keep getting", re.I),
                    "Customer says they already called about this"),
    "cust_escalate": ("Customer", re.compile(r"supervisor|manager|complain|lawyer|attorney|cancel|report you|better business", re.I),
                      "Customer asks for a supervisor or threatens to complain"),
    "cust_frustrated": ("Customer", re.compile(r"frustrat|ridiculous|unacceptable|not fair|upset|angry|waste of|nobody|no one (?:has|will|can)|this is crazy", re.I),
                        "Customer expresses frustration"),
    "cust_confused": ("Customer", re.compile(r"(?:don't|do not|didn't) understand|confus|makes no sense|what do you mean|I'm lost", re.I),
                      "Customer says they don't understand"),
    "cust_still": ("Customer", re.compile(r"still (?:haven't|have not|not|hasn't|didn't|no)|never (?:received|got|heard)|nothing (?:has )?changed", re.I),
                   "Customer says the problem is still not fixed"),
    "cust_positive": ("Customer", re.compile(r"that helps|makes sense|perfect|appreciate|thank you so much|got it|that's great|awesome", re.I),
                      "Customer signals the answer helped"),
    "agent_unable": ("Agent", re.compile(r"unable to|(?:can't|cannot|not able to) (?:do|help|see|change|remove|waive|process|access|tell)|don't have (?:access|the ability)|I'm not sure|I don't know", re.I),
                     "Agent says they can't help or don't know"),
    "agent_transfer": ("Agent", re.compile(r"transfer you|another department|different department|you(?:'ll| will) (?:need|have) to call|call (?:them|back) (?:at|on)|reach out to", re.I),
                       "Agent sends the customer to another team or number"),
    "agent_resubmit": ("Agent", re.compile(r"(?:send|submit|fax|upload) (?:it|them|that|the \w+) (?:again|in)|resubmit|we (?:did not|didn't|never) receive", re.I),
                       "Agent asks the customer to send documents (again)"),
}

# Foreclosure / notice calls: assistance may only be offered once the customer asks.
FORECLOSURE_CUSTOMER = re.compile(r"foreclos|notice of (?:default|sale)|sale date|intent to accelerate|demand letter|got a letter|received a letter", re.I)
ASKED_FOR_HELP = re.compile(r"help|options?|assist|what can I do|is there (?:any ?thing|a way)|modif|keep (?:my|the) (?:home|house)|stop (?:the )?foreclos|program|work (?:something )?out|payment plan", re.I)
OFFERED_ASSISTANCE = re.compile(r"(?:loan )?modification|loss mitigation|mortgage assistance|assistance (?:program|options|application)|cash for keys|short sale|deed in lieu|forbearance|repayment plan|hardship (?:package|application)", re.I)


def _turns(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        sp, _, said = line.partition(":")
        if sp.strip() in {"Agent", "Customer"} and said.strip():
            out.append({"speaker": sp.strip(), "text": said.strip()})
    return out


def compliance_flag(turns: list[dict]) -> dict | None:
    """Agent offered assistance options before the customer asked, on a foreclosure / notice-letter call."""
    customer_so_far = ""
    foreclosure = False
    asked_at = None
    for i, t in enumerate(turns, start=1):
        if t["speaker"] == "Customer":
            customer_so_far += " " + t["text"]
            if FORECLOSURE_CUSTOMER.search(t["text"]):
                foreclosure = True
            if asked_at is None and ASKED_FOR_HELP.search(t["text"]):
                asked_at = i
        elif foreclosure and OFFERED_ASSISTANCE.search(t["text"]):
            if asked_at is None:
                return {"turn": i, "rule": "Foreclosure / notice call: assistance options offered before the customer asked for help",
                        "guidance": "Answer the notice question first. Offer options (loan modification, cash for keys, ...) only once the customer asks."}
            return None
    return None


class Featurizer:
    def __init__(self, issue_ids: list[int], behavior_ids: list[int]) -> None:
        self.issue_ids = issue_ids
        self.behavior_ids = behavior_ids
        self.cue_keys = list(CUES)
        self.names = ([f"issue:{i}" for i in issue_ids] + ["prior_contacts"] + [f"beh:{j}" for j in behavior_ids]
                      + [f"cue:{k}" for k in self.cue_keys] + ["log_turn"])

    def call_matrix(self, turns: list[dict], issues: dict, prior: int, behavior_turns: dict) -> np.ndarray:
        """One row per turn k (1..T): features known after turn k."""
        T = max(len(turns), 1)
        nI, nB, nC = len(self.issue_ids), len(self.behavior_ids), len(self.cue_keys)
        X = np.zeros((T, nI + 1 + nB + nC + 1), dtype=np.float32)
        for a, iid in enumerate(self.issue_ids):
            X[:, a] = 1.0 if str(iid) in issues else 0.0
        X[:, nI] = math.log1p(prior)
        first = {int(j): min(ts) for j, ts in behavior_turns.items() if ts}
        for b, j in enumerate(self.behavior_ids):
            if j in first:
                X[first[j] - 1 :, nI + 1 + b] = 1.0
        counts = np.zeros(nC, dtype=np.float32)
        for k, t in enumerate(turns):
            for c, key in enumerate(self.cue_keys):
                speaker, pattern, _ = CUES[key]
                if t["speaker"] == speaker and pattern.search(t["text"]):
                    counts[c] += 1
            X[k, nI + 1 + nB : nI + 1 + nB + nC] = np.log1p(counts)
            X[k, -1] = math.log1p(k + 1)
        return X


def _auc(y: np.ndarray, p: np.ndarray) -> float:
    from sklearn.metrics import roc_auc_score

    return round(float(roc_auc_score(y, p)), 4) if len(set(y.tolist())) > 1 else float("nan")


def calibration(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    order = np.argsort(p)
    out = []
    for chunk in np.array_split(order, bins):
        if len(chunk):
            out.append({"predicted": round(float(p[chunk].mean()), 4), "actual": round(float(y[chunk].mean()), 4), "calls": int(len(chunk))})
    return out


def histogram(p: np.ndarray, bins: int = 20) -> list[int]:
    h, _ = np.histogram(p, bins=bins, range=(0, 1))
    return [int(x) for x in h]


def run(study_dir: Path, raw_path: Path, *, label: str = "llm", log=print) -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    def jl(name):
        with (study_dir / name).open(encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]

    issue_rows = {r["call_id"]: r for r in jl("calls_issues.jsonl")}
    ctrl = {r["call_id"]: r for r in jl("calls_final.jsonl")}
    beh = {r["call_id"]: r["behavior_turns"] for r in jl(f"calls_behaviors_{label}.jsonl")}
    llm = {r["call_id"]: r["label"] for r in jl("llm_labels.jsonl") if r.get("label")}
    issue_report = json.loads((study_dir / "issue_discovery.json").read_text(encoding="utf-8"))
    beh_report = json.loads((study_dir / f"behavior_discovery_{label}.json").read_text(encoding="utf-8"))
    names = json.loads((study_dir / "names.json").read_text(encoding="utf-8"))
    causal = json.loads((study_dir / f"causal_report_{label}.json").read_text(encoding="utf-8"))
    issue_ids = [int(it["issue_id"]) for it in issue_report["issues"]]
    behavior_ids = [int(t["type_id"]) for t in beh_report["behavior_types"]]
    bnames = {int(k): v for k, v in names["behaviors"][label].items()}
    effects = {int(b["type_id"]): b for b in causal["behaviors"]}
    fz = Featurizer(issue_ids, behavior_ids)

    calls, mats = [], []
    with raw_path.open(encoding="utf-8") as fh:
        for line in fh:
            raw = json.loads(line)
            cid = raw["call_id"]
            if cid not in issue_rows or cid not in ctrl or cid not in llm:
                continue
            turns = _turns(raw.get("transcript_text", ""))
            if len(turns) < 2:
                continue
            irow, row = issue_rows[cid], ctrl[cid]
            y = int(llm[cid].get("in_call_status") == "resolved" and bool(irow.get("no_same_issue_callback_7d")))
            mats.append(fz.call_matrix(turns, irow.get("issues") or {}, int(row.get("prior_contacts_30d") or 0), beh.get(cid) or {}))
            calls.append({"call_id": cid, "loan_id": (raw.get("metadata") or {}).get("loan_id"), "month": row.get("month"),
                          "train": (raw.get("timestamp_start") or "") < DISCOVERY_END, "y": y, "turns": len(turns),
                          "agent_id": row.get("agent_id"), "issue_ids": sorted(int(k) for k in (irow.get("issues") or {})),
                          "compliance": compliance_flag(turns)})
    n = len(calls)
    y = np.array([c["y"] for c in calls])
    train = np.array([c["train"] for c in calls])
    log(f"{n} calls, {train.sum()} Jan-Feb / {(~train).sum()} March, resolved rate {y.mean():.3f}")

    def stack(idx):
        X = np.vstack([mats[i] for i in idx])
        Y = np.concatenate([np.full(len(mats[i]), y[i]) for i in idx])
        W = np.concatenate([np.full(len(mats[i]), 1.0 / len(mats[i])) for i in idx])
        return X, Y, W

    def fit(idx):
        X, Y, W = stack(idx)
        sc = StandardScaler().fit(X)
        clf = LogisticRegression(C=0.5, max_iter=2000).fit(sc.transform(X), Y, sample_weight=W)
        return sc, clf

    def score(model, i):
        sc, clf = model
        return clf.predict_proba(sc.transform(mats[i]))[:, 1]

    series: list[np.ndarray | None] = [None] * n
    tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(~train)
    rng = np.random.default_rng(0)
    folds = np.array_split(rng.permutation(tr_idx), 5)
    for f, hold in enumerate(folds):
        model = fit(np.setdiff1d(tr_idx, hold))
        for i in hold:
            series[i] = score(model, i)
        log(f"fold {f + 1}/5 done")
    final_model = fit(tr_idx)
    for i in te_idx:
        series[i] = score(final_model, i)

    # The model is fit on every turn of a call at once, so end-of-call scores come out slightly off-scale.
    # Isotonic calibration of the end-of-call score, fitted on Jan-Feb out-of-fold scores only, then applied to every turn.
    from sklearn.isotonic import IsotonicRegression

    raw_final = np.array([s[-1] for s in series])
    iso = IsotonicRegression(y_min=0.01, y_max=0.99, out_of_bounds="clip").fit(raw_final[tr_idx], y[tr_idx])
    uncalibrated_gap = max(abs(b["predicted"] - b["actual"]) for b in calibration(y[te_idx], raw_final[te_idx]))
    series = [iso.predict(s) for s in series]

    final_p = np.array([s[-1] for s in series])
    # Threshold chosen on Jan-Feb (out-of-fold) to maximise balanced accuracy; then frozen for March.
    grid = np.linspace(0.05, 0.95, 91)

    def bal_acc(yy, pp, t):
        pos, neg = yy == 1, yy == 0
        return 0.5 * ((pp[pos] >= t).mean() + (pp[neg] < t).mean())

    threshold = float(grid[np.argmax([bal_acc(y[tr_idx], final_p[tr_idx], t) for t in grid])])

    def at_fraction(idx, frac):
        return np.array([series[i][max(0, int(math.ceil(frac * len(series[i]))) - 1)] for i in idx])

    yt, pt = y[te_idx], final_p[te_idx]
    cal = calibration(yt, pt)
    metrics = {
        "test_calls": int(len(te_idx)), "train_calls": int(len(tr_idx)),
        "auc_by_progress": {f"{int(fr * 100)}%": _auc(yt, at_fraction(te_idx, fr)) for fr in (0.25, 0.5, 0.75, 1.0)},
        "auc_train_oof": _auc(y[tr_idx], final_p[tr_idx]),
        "threshold": round(threshold, 2),
        "accuracy": round(float(((pt >= threshold) == (yt == 1)).mean()), 4),
        "balanced_accuracy": round(float(bal_acc(yt, pt, threshold)), 4),
        "precision_unresolved": round(float((yt[pt < threshold] == 0).mean()), 4) if (pt < threshold).any() else None,
        "recall_unresolved": round(float((pt[yt == 0] < threshold).mean()), 4),
        "brier": round(float(np.mean((pt - yt) ** 2)), 4),
        "base_rate": round(float(yt.mean()), 4),
        "max_calibration_gap": round(max(abs(b["predicted"] - b["actual"]) for b in cal), 4),
        "max_calibration_gap_before_calibration": round(float(uncalibrated_gap), 4),
        "mean_calibration_gap": round(float(np.mean([abs(b["predicted"] - b["actual"]) for b in cal])), 4),
    }
    log(f"March: {metrics}")

    sc, clf = final_model
    coef = clf.coef_[0] / sc.scale_  # per raw unit (log-odds)

    def describe(feature: str) -> dict:
        kind, _, key = feature.partition(":")
        if kind == "beh":
            j = int(key)
            b = bnames.get(j, {})
            e = effects.get(j)
            return {"kind": "behavior", "id": j, "label": b.get("name") or f"behavior {j}", "description": b.get("description", ""),
                    "actionable": b.get("actionable", True),
                    "causal": None if not e else {"verdict": e["verdict"], "effect_pts": round(100 * e["discovery"]["effect"], 1),
                                                  "ci_pts": [round(100 * x, 1) for x in e["discovery"]["ci"]],
                                                  "replication_pts": round(100 * e["replication"]["effect"], 1)}}
        if kind == "cue":
            return {"kind": "cue", "id": key, "label": CUES[key][2], "speaker": CUES[key][0]}
        return {"kind": kind, "id": key, "label": feature}

    weights = [{"feature": f, **describe(f), "log_odds_per_unit": round(float(w), 4)} for f, w in zip(fz.names, coef)
               if f.startswith(("beh:", "cue:")) or f == "prior_contacts"]

    SLIDE = 0.15  # derailed = the chance falls 15+ points from its peak by the end of the call
    out_calls = {}
    test_rows = []
    for i, c in enumerate(calls):
        s = series[i]
        drops = np.diff(s, prepend=s[0])
        peak_idx = int(np.argmax(s))
        peak = float(s[peak_idx])
        slide = peak - float(s[-1])
        derailed = bool(slide >= SLIDE)
        # Derail turn = the biggest single drop after the peak (where the slide happened).
        k = peak_idx + 1 + int(np.argmin(drops[peak_idx + 1 :])) if peak_idx + 1 < len(s) else peak_idx
        delta = (mats[i][k] - mats[i][k - 1]) if k > 0 else np.zeros_like(mats[i][0])
        contrib = coef * delta
        causes = [{"feature": fz.names[f], **describe(fz.names[f]), "log_odds": round(float(contrib[f]), 3)}
                  for f in np.argsort(contrib) if contrib[f] < -1e-6 and fz.names[f] != "log_turn"][:3]
        if not c["train"]:
            test_rows.append((float(s[0]), slide, derailed, 1 - c["y"]))
        out_calls[c["call_id"]] = {
            "call_id": c["call_id"], "loan_id": c["loan_id"], "month": c["month"], "split": "train" if c["train"] else "test",
            "resolved": bool(c["y"]), "turns": c["turns"], "agent_id": c["agent_id"], "issue_ids": c["issue_ids"],
            "p": [round(float(x), 3) for x in s], "final_p": round(float(s[-1]), 3), "start_p": round(float(s[0]), 3),
            "derail_turn": k + 1 if derailed else None, "drop": round(float(drops[k]), 3), "peak_p": round(peak, 3),
            "slide": round(slide, 3), "causes": causes if derailed else [], "compliance": c["compliance"],
        }
    start = np.array([r[0] for r in test_rows])
    flag = np.array([r[2] for r in test_rows])
    unres = np.array([r[3] for r in test_rows])
    q = np.quantile(start, [0, 0.25, 0.5, 0.75, 1])
    by_start = []
    for a, b in zip(q[:-1], q[1:]):
        m = (start >= a) & (start <= b)
        by_start.append({"start_from": round(float(a), 2), "start_to": round(float(b), 2),
                         "derailed_calls": int((m & flag).sum()), "unresolved_if_derailed": round(float(unres[m & flag].mean()), 4) if (m & flag).any() else None,
                         "other_calls": int((m & ~flag).sum()), "unresolved_if_not": round(float(unres[m & ~flag].mean()), 4) if (m & ~flag).any() else None})
    validation = {
        "test_calls_flagged": int(flag.sum()),
        "unresolved_rate_flagged": round(float(unres[flag].mean()), 4) if flag.any() else None,
        "unresolved_rate_not_flagged": round(float(unres[~flag].mean()), 4) if (~flag).any() else None,
        "by_starting_risk": by_start,
        "rule": f"derailed = the predicted chance of resolution falls {int(SLIDE * 100)}+ points from its peak by the end of the call",
    }
    log(f"validation: {validation}")

    test_unresolved = [c for c in out_calls.values() if c["split"] == "test" and not c["resolved"] and c["derail_turn"]]
    top = sorted(test_unresolved, key=lambda c: (-c["slide"], c["drop"]))[:100]
    inames = {int(it["issue_id"]): (names["issues"].get(str(it["issue_id"]), {}) or {}).get("name") or it["auto_name"] for it in issue_report["issues"]}
    fp_test = np.array([out_calls[calls[i]["call_id"]]["final_p"] for i in te_idx])
    report = {
        "label": label,
        "outcome": "resolved = GPU LLM judge says resolved in-call AND no same-issue callback within 7 days",
        "method": ("Logistic regression on prefix snapshots (every turn) of Jan-Feb calls; each call weighted equally. "
                   "Inputs known up to that turn: issue mix, prior contacts, data-discovered behaviors used so far, warning cues so far, log turn number. "
                   "Jan-Feb scores are 5-fold out-of-fold; March is held out."),
        "features": fz.names,
        "weights": sorted(weights, key=lambda w: w["log_odds_per_unit"]),
        "metrics": metrics,
        "calibration": cal,
        "histogram": {"bins": 20, "resolved": histogram(pt[yt == 1]), "unresolved": histogram(pt[yt == 0])},
        "validation": validation,
        "acm_comparison": {"acm_max_gap": 0.08, "ours_max_gap": metrics["max_calibration_gap"],
                           "note": "Largest gap between predicted and actual resolution rate across ten equal-size groups of March calls."},
        "issue_names": inames,
        "issue_base_rates": {str(i): round(float(np.mean([c["y"] for c in calls if i in c["issue_ids"]] or [0])), 4) for i in issue_ids},
        "top100": [c["call_id"] for c in top],
        "test_final_p_sorted": sorted(round(float(x), 3) for x in fp_test),
        "compliance_flags": sum(1 for c in out_calls.values() if c["compliance"]),
    }
    (study_dir / f"derail_{label}.json").write_text(json.dumps({"report": report, "calls": out_calls}), encoding="utf-8")
    log(f"wrote derail_{label}.json: {len(out_calls)} calls, top100={len(top)}, compliance flags={report['compliance_flags']}")
    return report
