"""Turn-level coach for the voice agent (Alex), built from the data-driven behavior study.

Every customer turn: detect the issue mix from the customer's words so far, look up the behavior types the
study found to raise (or lower) resolution for that mix, and suggest what to do next with a real example line
from a resolved call. Nothing here is a hand-written rule: issues, behavior types and their effects all come
from `run_sps_study.py issues` / `behaviors`; names come from the internal GPU LLM (`run_sps_study.py name`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from . import behavior_discovery as bd

# --------------------------------------------------------------------------------------------- naming (LLM)

NAMING_SYSTEM = (
    "You name clusters found by an unsupervised model over mortgage-servicing call-center transcripts. "
    "Reply with JSON only."
)


def naming_prompt(kind: str, top_terms: list[str], examples: list[str]) -> str:
    lines = "\n".join(f"- {e[:220]}" for e in examples[:8])
    if kind == "issue":
        ask = (
            "These are customer call reasons grouped together. Give the issue a short name (2-5 words) a call-center "
            'manager would use. JSON: {"name": str, "description": str (one sentence)}'
        )
    else:
        ask = (
            "These are things agents said, grouped together. Name the agent behavior (2-6 words, start with a verb, "
            "e.g. 'Give the routing number'). Set actionable=false when the group is not a choice an agent makes "
            "(the call language, a required legal/recording disclosure, or system/IVR text) and say why in note. "
            'JSON: {"name": str, "description": str (one sentence), "actionable": bool, "note": str}'
        )
    return f"{ask}\n\nMost distinctive terms: {', '.join(top_terms[:12])}\n\nExamples:\n{lines}"


def parse_name(text: str, kind: str) -> dict | None:
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    name = str(data.get("name") or "").strip()
    if not name or len(name) > 80:
        return None
    out = {"name": name, "description": str(data.get("description") or "").strip()[:300]}
    if kind == "behavior":
        out["actionable"] = bool(data.get("actionable", True))
        out["note"] = str(data.get("note") or "").strip()[:200]
    return out


# --------------------------------------------------------------------------------------------- coach config


def _effect(item: dict) -> dict:
    return {
        "type_id": int(item["type_id"]),
        "verdict": item["verdict"],
        "odds_ratio": item["discovery"].get("odds_ratio"),
        "or_ci": item["discovery"].get("or_ci"),
        "replication_odds_ratio": item["replication"].get("odds_ratio"),
        "replication_or_ci": item["replication"].get("or_ci"),
    }


def build_config(report: dict, issue_report: dict, names: dict, label: str) -> dict:
    """Compact, JSON-safe coach config from behavior_discovery{_label}.json (+ LLM names when available)."""
    bnames = names.get("behaviors", {}).get(label, {})
    inames = names.get("issues", {})
    types = {}
    for t in report["behavior_types"]:
        j = str(t["type_id"])
        named = bnames.get(j, {})
        types[j] = {
            "type_id": t["type_id"],
            "name": named.get("name") or t["auto_name"],
            "auto_name": t["auto_name"],
            "description": named.get("description", ""),
            "actionable": named.get("actionable", True),
            "note": named.get("note", ""),
            "call_coverage": t["call_coverage"],
            "examples": [e["agent_said"] for e in t.get("examples", [])],
        }
    issues = {}
    for it in issue_report["issues"]:
        j = str(it["issue_id"])
        named = inames.get(j, {})
        issues[j] = {"issue_id": it["issue_id"], "name": named.get("name") or it["auto_name"], "auto_name": it["auto_name"],
                     "description": named.get("description", ""), "calls": it.get("calls")}
    mixes = []
    for m in report["issue_mixes"]:
        mixes.append({
            "issues": [int(i) for i in m["issues"]],
            "calls": m["calls"],
            "resolved_rate": m["resolved_rate"],
            "recommended": [{**_effect(r), "examples": [e["agent_said"] for e in r.get("examples", [])]} for r in m["recommended"]],
            "avoid": [_effect(r) for r in m["avoid"]],
        })
    return {
        "label": label,
        "outcome": report.get("outcome"),
        "grouping": report.get("chosen"),
        "types": types,
        "issues": issues,
        "overall": [_effect(e) for e in report["overall_effects"]],
        "mixes": mixes,
        "named_by_llm": bool(bnames),
    }


# --------------------------------------------------------------------------------------------- guardrails

ASSISTANCE_OPTIONS = ["Loan modification", "Cash for keys", "Repayment plan", "Forbearance", "Short sale", "Deed in lieu"]


def foreclosure_guardrail(turns: list[dict]) -> list[dict]:
    """Foreclosure / notice-letter calls: assistance may only be offered after the customer asks for it (SPS rule)."""
    from .derail import ASKED_FOR_HELP, FORECLOSURE_CUSTOMER, OFFERED_ASSISTANCE

    customer = [t["text"] for t in turns if t["speaker"] == "Customer"]
    if not any(FORECLOSURE_CUSTOMER.search(x) for x in customer):
        return []
    asked = any(ASKED_FOR_HELP.search(x) for x in customer)
    offered_early = False
    asked_yet = False
    for t in turns:
        if t["speaker"] == "Customer" and ASKED_FOR_HELP.search(t["text"]):
            asked_yet = True
        if t["speaker"] == "Agent" and OFFERED_ASSISTANCE.search(t["text"]) and not asked_yet:
            offered_early = True
    if asked:
        return [{"rule": "Foreclosure / notice call", "state": "customer_asked",
                 "message": "The customer asked for help: list the assistance options.", "options": ASSISTANCE_OPTIONS,
                 "violation": offered_early}]
    return [{"rule": "Foreclosure / notice call", "state": "do_not_offer",
             "message": "Do not offer assistance options unless the customer asks. Answer the notice question first.",
             "options": [], "violation": offered_early}]


# --------------------------------------------------------------------------------------------- live coach


class TurnCoach:
    """`recommend(turns)` -> issue mix, behaviors to use next, behaviors to avoid, and a suggested line."""

    def __init__(self, config: dict, issue_detector, behavior_model, *, issue_threshold: float = 0.35, max_do: int = 3) -> None:
        self.config = config
        self.detector = issue_detector  # {"vec": TfidfVectorizer, "clf": OneVsRest LR, "issue_ids": [...]}
        self.behavior_model = behavior_model
        self.issue_threshold = issue_threshold
        self.max_do = max_do
        self.mixes = {tuple(sorted(m["issues"])): m for m in config["mixes"]}

    # ---- pieces
    def detect_issues(self, customer_text: str) -> list[dict]:
        if not customer_text.strip():
            return []
        proba = self.detector["clf"].predict_proba(self.detector["vec"].transform([customer_text]))[0]
        order = np.argsort(-proba)
        out = []
        for j in order[:4]:
            iid = str(self.detector["issue_ids"][j])
            info = self.config["issues"].get(iid, {})
            out.append({"issue_id": int(iid), "name": info.get("name", iid), "probability": round(float(proba[j]), 3)})
        return out

    def match_mix(self, detected: list[dict]) -> dict | None:
        """Most specific reported mix among the confidently detected issues (pair > single); None = overall."""
        confident = [d["issue_id"] for d in detected if d["probability"] >= self.issue_threshold] or [d["issue_id"] for d in detected[:1]]
        for a in range(len(confident)):
            for b in range(a + 1, len(confident)):
                mix = self.mixes.get(tuple(sorted((confident[a], confident[b]))))
                if mix:
                    return mix
        for iid in confident:
            mix = self.mixes.get((iid,))
            if mix:
                return mix
        return None

    def used_types(self, turns: list[dict]) -> dict[int, int]:
        """Behavior types the agent already used -> turn number of first use."""
        units = bd.agent_units(turns, fraction=1.0)
        if not units or self.behavior_model is None:
            return {}
        labels = self.behavior_model.predict([s for _, _, s in units])
        used: dict[int, int] = {}
        for (turn, _, _), lab in zip(units, labels):
            if lab >= 0:
                used.setdefault(int(lab), turn)
        return used

    def _type(self, j: int) -> dict:
        return self.config["types"].get(str(j), {"type_id": j, "name": f"type {j}", "actionable": True, "examples": []})

    @staticmethod
    def _closest(examples: list[str], context: str, vec) -> str | None:
        if not examples:
            return None
        if not context.strip():
            return examples[0]
        X = vec.transform([context] + examples)
        sims = (X[1:] @ X[0].T).toarray().ravel()
        return examples[int(np.argmax(sims))]

    # ---- main
    def recommend(self, turns: list[dict]) -> dict:
        turns = [{"speaker": t["speaker"], "text": t["text"]} for t in turns if t.get("text")]
        customer = " ".join(t["text"] for t in turns if t["speaker"] == "Customer")
        last_customer = next((t["text"] for t in reversed(turns) if t["speaker"] == "Customer"), "")
        detected = self.detect_issues(customer)
        mix = self.match_mix(detected)
        used = self.used_types(turns)

        positives = [e for e in (mix["recommended"] if mix else []) if self._type(e["type_id"])["actionable"]]
        overall_pos = sorted((e for e in self.config["overall"] if e["verdict"] == "supported_positive" and self._type(e["type_id"])["actionable"]),
                             key=lambda e: -(e["odds_ratio"] or 0))
        seen = {e["type_id"] for e in positives}
        positives += [{**e, "examples": self._type(e["type_id"])["examples"], "from_overall": True} for e in overall_pos if e["type_id"] not in seen]

        do = []
        for e in positives:
            t = self._type(e["type_id"])
            do.append({
                **{k: e.get(k) for k in ("type_id", "verdict", "odds_ratio", "or_ci", "replication_odds_ratio")},
                "name": t["name"], "description": t.get("description", ""),
                "scope": "overall" if e.get("from_overall") or not mix else "issue_mix",
                "already_used": e["type_id"] in used, "used_at_turn": used.get(e["type_id"]),
                "example": self._closest(e.get("examples") or t["examples"], last_customer, self.detector["vec"]),
            })
        # Top unused recommendations first (mix-specific before overall), then the helpful ones already done.
        do.sort(key=lambda d: d["scope"] != "issue_mix")
        do = [d for d in do if not d["already_used"]][: self.max_do] + [d for d in do if d["already_used"]]

        # Negatives keep non-actionable types too (e.g. "say unable to assist" is a warning sign worth showing),
        # flagged so the UI can mark them as signals rather than choices.
        negatives = list(mix["avoid"]) if mix else []
        if not negatives:
            negatives = [e for e in self.config["overall"] if e["verdict"] == "supported_negative"]
        avoid = []
        for e in sorted(negatives, key=lambda e: e["odds_ratio"] or 1)[:4]:
            t = self._type(e["type_id"])
            avoid.append({"type_id": e["type_id"], "name": t["name"], "description": t.get("description", ""), "verdict": e["verdict"],
                          "actionable": t["actionable"], "odds_ratio": e["odds_ratio"], "or_ci": e["or_ci"],
                          "already_used": e["type_id"] in used, "used_at_turn": used.get(e["type_id"])})

        next_best = next((d for d in do if not d["already_used"]), None)
        guardrails = foreclosure_guardrail(turns)
        if guardrails and guardrails[0]["state"] == "do_not_offer":
            # Do not suggest an assistance line before the customer asks.
            do = [d for d in do if "assist" not in d["name"].lower()]
            next_best = next((d for d in do if not d["already_used"]), None)
        return {
            "guardrails": guardrails,
            "label": self.config["label"],
            "detected_issues": detected,
            "issue_mix": None if not mix else {
                "issues": mix["issues"], "names": [self.config["issues"].get(str(i), {}).get("name", str(i)) for i in mix["issues"]],
                "calls": mix["calls"], "resolved_rate": mix["resolved_rate"],
            },
            "do": do,
            "avoid": avoid,
            "suggested_line": next_best["example"] if next_best else None,
            "suggested_behavior": next_best["name"] if next_best else None,
            "used_behaviors": [{"type_id": j, "name": self._type(j)["name"], "turn": t} for j, t in sorted(used.items(), key=lambda kv: kv[1])],
        }


# --------------------------------------------------------------------------------------------- loading


def load_coach(study_dir: Path, label: str = "llm") -> TurnCoach:
    import joblib

    bundle = joblib.load(study_dir / "models" / f"coach_{label}.joblib")
    model = bundle["behavior_model"]
    if getattr(model, "approach", "") == "minilm_kmeans" and getattr(model, "encoder", None) is None:
        from .approaches import MiniLM

        model.encoder = MiniLM().encode
    return TurnCoach(bundle["config"], bundle["issue_detector"], model)
