"""Export the public one-page site (public_site/) with REAL TOTALS ONLY.

Allowed: counts, rates, effect sizes, model metrics, and the names of discovered issues and behaviors.
Never exported: transcripts, SPS summaries, agent sentences / example lines / cluster top-words, and any call,
loan or agent ID. The script refuses to write if anything that looks like an ID or free text slips into the data.

Small groups are suppressed: matrix cells and rates need at least MIN_CELL calls.

Usage (SPS laptop, after the study and `run_sps_study.py derail`):
    python scripts/export_public_site.py
Get SPS sign-off before publishing public_site/ anywhere.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "data_sps" / "study"
PROCESSED = ROOT / "data_sps" / "processed"
SITE = ROOT / "public_site"
MIN_CELL = 50

ID_PATTERNS = [re.compile(p) for p in (r"SPS-C-[0-9a-f]", r"\bL-[0-9a-f]{6}", r"\bA-[0-9a-f]{6}", r"\[NAME\]", r"\[NUM\]", r"\bCALL-\d")]
MAX_TEXT = 260  # longest free-text string allowed (method notes); call text would be longer or caught by the IDs


def jl(path: Path):
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def r4(x):
    return None if x is None else round(float(x), 4)


def build() -> dict:
    names = json.loads((STUDY / "names.json").read_text(encoding="utf-8"))
    beh_names = {int(k): v.get("name") for k, v in names["behaviors"]["llm"].items()}
    actionable = {int(k): bool(v.get("actionable", True)) for k, v in names["behaviors"]["llm"].items()}
    issue_report = json.loads((STUDY / "issue_discovery.json").read_text(encoding="utf-8"))
    discovery = json.loads((STUDY / "behavior_discovery_llm.json").read_text(encoding="utf-8"))
    causal = json.loads((STUDY / "causal_report_llm.json").read_text(encoding="utf-8"))
    approaches = json.loads((STUDY / "approaches_report.json").read_text(encoding="utf-8"))
    derail = json.loads((STUDY / "derail_llm.json").read_text(encoding="utf-8"))["report"]

    sys.path.insert(0, str(ROOT / "apps" / "api"))
    from app.services.sps.study_workspace import issue_names  # display names, duplicates disambiguated

    inames = issue_names(ROOT / "data_sps")

    # ---- per-call aggregates from the dashboard bundle (only issue, behaviors, outcome are read)
    outcome_counts: Counter = Counter()
    by_issue: dict[str, list] = defaultdict(list)
    beh_calls: Counter = Counter()
    beh_resolved: Counter = Counter()
    cell = defaultdict(lambda: [0, 0])  # (issue, behavior) -> [calls, resolved]
    masked = Counter()
    months: Counter = Counter()
    n = 0
    for c in jl(PROCESSED / "calls.jsonl"):
        n += 1
        ok = c["outcome"] == "resolved"
        outcome_counts[c["outcome"]] += 1
        months[(c.get("metadata") or {}).get("month")] += 1
        by_issue[c["issue"]].append((ok, c["behaviors"]))
        for b in set(c["behaviors"]):
            beh_calls[b] += 1
            beh_resolved[b] += ok
            cell[(c["issue"], b)][0] += 1
            cell[(c["issue"], b)][1] += ok
        for t in c.get("turns", []):
            for tok in ("[NAME]", "[SPELLED]", "[DOB]", "[DATE]", "[NUM]", "[ADDRESS]", "[PHONE]", "[EMAIL]"):
                if tok in t["text"]:
                    masked[tok.strip("[]")] += t["text"].count(tok)
    resolved_all = outcome_counts["resolved"]

    issues = []
    for name, rows in sorted(by_issue.items(), key=lambda kv: -len(kv[1])):
        if name == "Other" or len(rows) < MIN_CELL:
            continue
        bc = Counter(b for _, bs in rows for b in set(bs))
        issues.append({
            "name": name, "calls": len(rows), "resolved_rate": r4(sum(ok for ok, _ in rows) / len(rows)),
            "top_behaviors": [{"name": b, "share": r4(k / len(rows))} for b, k in bc.most_common(6)],
        })

    effects = {int(b["type_id"]): b for b in causal["behaviors"]}
    behaviors = []
    for t in discovery["behavior_types"]:
        j = int(t["type_id"])
        name = beh_names.get(j) or t["auto_name"]
        e = effects.get(j)
        calls_with = beh_calls.get(name, 0)
        behaviors.append({
            "name": name, "actionable": actionable.get(j, True),
            "coverage": r4(t["call_coverage"]),
            "rate_with": r4(beh_resolved[name] / calls_with) if calls_with >= MIN_CELL else None,
            "rate_without": r4((resolved_all - beh_resolved[name]) / (n - calls_with)) if n - calls_with >= MIN_CELL else None,
            "effect": r4(e["discovery"]["effect"]) if e else None,
            "ci": [r4(x) for x in e["discovery"]["ci"]] if e else None,
            "replication": r4(e["replication"]["effect"]) if e else None,
            "replication_ci": [r4(x) for x in e["replication"]["ci"]] if e else None,
            "verdict": e["verdict"] if e else None,
        })

    top_beh = [b["name"] for b in sorted(behaviors, key=lambda b: -(b["coverage"] or 0)) if b["actionable"]][:14]
    matrix = {
        "issues": [i["name"] for i in issues],
        "behaviors": top_beh,
        "cells": [[({"calls": cell[(i["name"], b)][0], "rate": r4(cell[(i["name"], b)][1] / cell[(i["name"], b)][0])}
                    if cell[(i["name"], b)][0] >= MIN_CELL else None) for b in top_beh] for i in issues],
    }

    # Knowledge graph: issue -> behavior links where the behavior is over-represented in that issue.
    links = []
    for i in issues:
        base = {b["name"]: (b["coverage"] or 0) for b in behaviors}
        for b in top_beh:
            calls_ib = cell[(i["name"], b)][0]
            if calls_ib >= MIN_CELL and base.get(b):
                lift = (calls_ib / i["calls"]) / base[b]
                if lift >= 1.15:
                    links.append({"issue": i["name"], "behavior": b, "calls": calls_ib, "lift": round(lift, 2)})

    mixes = []
    for m in discovery["issue_mixes"]:
        if m["calls"] < MIN_CELL:
            continue

        def item(r):
            j = int(r["type_id"])
            return {"name": beh_names.get(j) or r["auto_name"], "actionable": actionable.get(j, True),
                    "rate_with": r4(r.get("resolved_rate_with")), "rate_without": r4(r.get("resolved_rate_without")),
                    "verdict": r.get("verdict")}

        mixes.append({
            "issues": [inames.get(int(x), str(x)) for x in m["issues"]],
            "calls": m["calls"], "resolved_rate": r4(m["resolved_rate"]),
            "do": [item(r) for r in m["recommended"] if actionable.get(int(r["type_id"]), True)][:4],
            "avoid": [item(r) for r in m["avoid"] if actionable.get(int(r["type_id"]), True)][:4],
        })

    pe = causal["policy_evaluation_march"]
    data = {
        "generated": date.today().isoformat(),
        "privacy": "Real totals only: no transcripts, no call, loan or agent IDs, no sentences from calls. Groups under "
                   f"{MIN_CELL} calls are suppressed.",
        "overview": {
            "calls": n, "months": {k: v for k, v in sorted(months.items()) if k}, "outcomes": dict(outcome_counts),
            "resolved_rate": r4(resolved_all / n), "issues": len(issues), "behaviors": len(behaviors),
            "outcome_definition": "Resolved = the GPU LLM judge (Qwen3-32B on SPS hardware) says resolved in-call AND no same-issue callback within 7 days.",
        },
        "issues": issues,
        "behaviors": behaviors,
        "matrix": matrix,
        "links": links,
        "mixes": mixes,
        "policy": {
            "coach_gain": r4(pe["current_coach_mix_lookup"]["gain"]), "coach_ci": [r4(x) for x in pe["current_coach_mix_lookup"]["ci"]],
            "best_single_gain": r4(pe["best_single_behavior_dml"]["gain"]), "best_single_ci": [r4(x) for x in pe["best_single_behavior_dml"]["ci"]],
            "random_gain": r4(pe["random_actionable_behavior"]["gain"]), "random_ci": [r4(x) for x in pe["random_actionable_behavior"]["ci"]],
            "best_single_behavior": causal.get("best_single_behavior"),
            "placebo": causal.get("placebo"),
        },
        "risk_model": {
            "metrics": derail["metrics"], "calibration": derail["calibration"], "histogram": derail["histogram"],
            "validation": derail["validation"], "acm": derail["acm_comparison"],
            "warning_signs": [{"label": w["label"], "kind": w["kind"], "log_odds": w["log_odds_per_unit"]} for w in derail["weights"]
                              if w["kind"] in ("behavior", "cue")],
            "compliance_flags": derail["compliance_flags"],
        },
        "models": {"split": approaches["split"],
                   "topic": [{k: t[k] for k in ("id", "family", "macro_f1", "accuracy", "seconds")} for t in approaches["topic"]],
                   "resolved": [{k: t[k] for k in ("id", "family", "auc", "balanced_accuracy", "brier")} for t in approaches["outcome"]["resolved"]]},
        "masking": dict(masked),
    }
    return data


def check(data) -> None:
    def walk(o, path="data"):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
        elif isinstance(o, str):
            for p in ID_PATTERNS:
                if p.search(o):
                    raise SystemExit(f"Refusing to export: {path} looks like an ID or masked text")
            if len(o) > MAX_TEXT:
                raise SystemExit(f"Refusing to export: {path} is {len(o)} characters of free text")

    walk(data)


RESULTS_FILES = {"results.html", "site.js"}  # real-totals Results page: only with --with-results (needs SPS sign-off)


def main() -> int:
    with_results = "--with-results" in sys.argv
    src = ROOT / "apps" / "public_site_src"
    # Generated folder: empty it so nothing stale is published (the folder itself may be in use by a preview server).
    SITE.mkdir(exist_ok=True)
    for old in SITE.iterdir():
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    for f in src.iterdir():
        if f.is_file():
            if f.name not in RESULTS_FILES or with_results:
                shutil.copy2(f, SITE / f.name)
        elif f.is_dir():
            shutil.copytree(f, SITE / f.name)
    for sub in ("fonts", "brand"):
        shutil.copytree(ROOT / "apps" / "web" / "public" / sub, SITE / sub, dirs_exist_ok=True)
    if with_results:
        data = build()
        check(data)
        (SITE / "data.js").write_text("window.CI_DATA = " + json.dumps(data, ensure_ascii=True) + ";\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    note = "Includes real SPS totals (results.html): get SPS sign-off before publishing." if with_results else "About, Tutorial and Team only: no SPS data."
    print(f"Wrote {SITE} ({size // 1024} KB). {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
