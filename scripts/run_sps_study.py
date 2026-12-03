"""Run the SPS resolution study on data_sps/raw/transcripts/sps_study.jsonl.

Steps (each reads the previous step's output from data_sps/study/):
  label    signals, issue, behaviors, heuristic outcome for every call
  llm      LLM resolution judge (resumable). --backend openai (SPS GPU) or local (CPU)
  analyze  merge LLM labels (distilling to unlabeled calls), behavior effects,
           model-approach benchmark, voice-agent playbook

  python scripts/run_sps_study.py label
  python scripts/run_sps_study.py llm --backend local --limit 300
  python scripts/run_sps_study.py analyze [--apply-llm]
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.services.sps import analysis  # noqa: E402
from app.services.sps.behaviors import extract_behaviors  # noqa: E402
from app.services.sps.outcomes import _turns, combine, compute_signals  # noqa: E402

SPS = ROOT / "data_sps"
INPUT = SPS / "raw" / "transcripts" / "sps_study.jsonl"
OUT = SPS / "study"


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def step_label(_args) -> None:
    rows = []
    for call in read_jsonl(INPUT):
        turns = _turns(call)
        signals = compute_signals(call)
        behaviors = extract_behaviors(turns)
        rows.append(
            {
                "call_id": call["call_id"],
                "agent_id": call.get("agent_id") or "unknown",
                "timestamp": call.get("timestamp_start"),
                "month": (call.get("timestamp_start") or "")[:7],
                **signals,
                **{k: behaviors[k] for k in ("behaviors", "evidence_turns", "early", "agent_text", "agent_word_share", "agent_questions")},
                "heuristic": combine(signals),
            }
        )
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "calls_labeled.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    h = Counter(r["heuristic"]["outcome"] for r in rows)
    print(f"Labeled {len(rows)} calls. Heuristic outcomes: {dict(h.most_common())}")
    print(f"resolved={sum(r['heuristic']['resolved'] for r in rows)/len(rows):.3f}  fcr_7d={sum(r['heuristic']['fcr_7d'] for r in rows)/len(rows):.3f}")


def step_llm(args) -> None:
    from app.services.sps.llm_labeler import PROMPT_VERSION, judge_from_env, label_calls

    calls = read_jsonl(INPUT)
    calls.sort(key=lambda c: hashlib.sha256(f"llm-order:{c['call_id']}".encode()).hexdigest())
    if args.limit:
        calls = calls[: args.limit]
    out_path = OUT / "llm_labels.jsonl"
    done = {r["call_id"] for r in read_jsonl(out_path) if r.get("label") and r.get("prompt_version") == PROMPT_VERSION}
    judge = judge_from_env(args.backend)
    print(f"Judge {judge.name}: {len(calls) - len(done & {c['call_id'] for c in calls})} calls to label")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8", newline="\n") as handle:
        count = [0]

        def sink(record):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            count[0] += 1
            if count[0] % 10 == 0:
                print(f"  {count[0]} done, last {record['seconds']}s", flush=True)

        stats = label_calls(calls, judge, done, sink, workers=args.workers)
    print(json.dumps(stats))


def distill(rows: list[dict], llm: dict[str, dict]) -> dict:
    """Train a fast classifier on LLM in-call labels; label the calls the LLM did not see."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_predict
    from sklearn.metrics import accuracy_score, cohen_kappa_score

    calls = {c["call_id"]: c for c in read_jsonl(INPUT)}

    def text(call_id):
        c = calls[call_id]
        s = c["metadata"]["sps_summary"]
        tail = " ".join(c["transcript_text"].splitlines()[-8:])
        return f"NOT_ADDRESSED {s['not_addressed']} SOLUTIONS {s['solutions']} TAIL {tail}"

    labeled = [r["call_id"] for r in rows if r["call_id"] in llm]
    if len(labeled) < 100:
        return {"trained": False, "reason": f"only {len(labeled)} LLM labels"}
    y = [llm[c]["in_call_status"] for c in labeled]
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    X = vec.fit_transform([text(c) for c in labeled])
    model = LogisticRegression(max_iter=3000, C=4.0, class_weight="balanced")
    pred = cross_val_predict(model, X, y, cv=5)
    model.fit(X, y)
    rest = [r["call_id"] for r in rows if r["call_id"] not in llm]
    distilled = {}
    if rest:
        for cid, label in zip(rest, model.predict(vec.transform([text(c) for c in rest]))):
            distilled[cid] = {"in_call_status": label, "followup_same_issue": None, "distilled": True}
    return {
        "trained": True,
        "llm_labeled": len(labeled),
        "distilled": len(rest),
        "cv_accuracy_vs_llm": round(accuracy_score(y, pred), 4),
        "cv_kappa_vs_llm": round(cohen_kappa_score(y, pred), 4),
        "labels": distilled,
    }


def step_analyze(args) -> None:
    rows = read_jsonl(OUT / "calls_labeled.jsonl")
    if not rows:
        raise SystemExit("Run the label step first.")
    llm = {r["call_id"]: r["label"] for r in read_jsonl(OUT / "llm_labels.jsonl") if r.get("label")}
    llm_report = {"llm_labeled": len(llm)}
    extra = {}
    if llm:
        agree = [r["heuristic"]["in_call_status"] == llm[r["call_id"]]["in_call_status"] for r in rows if r["call_id"] in llm]
        llm_report["heuristic_vs_llm_in_call_agreement"] = round(sum(agree) / len(agree), 4)
        llm_report["llm_in_call_distribution"] = dict(Counter(v["in_call_status"] for v in llm.values()).most_common())
        same_rows = [r for r in rows if r["call_id"] in llm and r["any_repeat_7d"] and llm[r["call_id"]]["followup_same_issue"] is not None]
        if same_rows:
            llm_report["same_issue_rule_vs_llm_agreement"] = round(sum(r["same_issue_repeat_7d"] == llm[r["call_id"]]["followup_same_issue"] for r in same_rows) / len(same_rows), 4)
        if args.apply_llm:
            d = distill(rows, llm)
            extra = d.pop("labels", {})
            llm_report["distillation"] = d
            llm = {**extra, **llm}
    llm_report["applied"] = bool(llm and args.apply_llm)
    if not args.apply_llm:
        llm = {}  # report agreement only; outcomes stay on the heuristic labels

    for r in rows:
        label = combine(r, llm.get(r["call_id"]))
        if llm.get(r["call_id"], {}).get("distilled"):
            label["in_call_source"] = "llm_distilled"
        r.update({k: label[k] for k in ("outcome", "resolved", "fcr_7d", "in_call_status", "in_call_source", "same_issue_repeat_7d")})

    target = args.target
    discovery = [r for r in rows if r["timestamp"] < analysis.DISCOVERY_END]
    replication = [r for r in rows if r["timestamp"] >= analysis.DISCOVERY_END]
    started = time.time()
    raw = analysis.raw_comparisons(discovery, target)
    adj_d = analysis.adjusted_effects(discovery, target, boot=args.boot)
    adj_r = analysis.adjusted_effects(replication, target, boot=args.boot, seed=1)
    verdicts = analysis.behavior_verdicts(adj_d, adj_r)
    approaches_path = OUT / "approaches_report.json"
    if not approaches_path.exists():
        raise SystemExit("Run the approaches step first.")
    approach_report = json.loads(approaches_path.read_text(encoding="utf-8"))
    approaches = approach_report["outcome"]
    calls = {c["call_id"]: _turns(c) for c in read_jsonl(INPUT)}
    playbook = analysis.build_playbook(rows, analysis.raw_comparisons(rows, target), verdicts, calls, target)

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "target": target,
        "split": {"discovery": f"< {analysis.DISCOVERY_END}", "replication": f">= {analysis.DISCOVERY_END}", "n_discovery": len(discovery), "n_replication": len(replication)},
        "labels": llm_report,
        "describe": analysis.describe(rows),
        "label_sources": dict(Counter(r["in_call_source"] for r in rows)),
        "behavior_verdicts": verdicts,
        "raw_comparisons": sorted(raw, key=lambda r: r["q"]),
        "model_approaches": approaches,
        "topic_approaches": approach_report["topic"],
        "runtime_seconds": round(time.time() - started, 1),
    }
    write_json(OUT / "study_report.json", report)
    write_json(OUT / "voice_agent_playbook.json", playbook)
    with (OUT / "calls_final.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for r in rows:
            handle.write(json.dumps({k: v for k, v in r.items() if k != "agent_text"}, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in ("split", "labels", "label_sources")}, indent=2))
    print(json.dumps(report["describe"], indent=2))
    print("\nBehavior verdicts (adjusted OR, discovery -> replication):")
    for v in verdicts:
        d, r = v["discovery"], v["replication"]
        print(f"  {v['verdict']:20s} {v['behavior']:24s} prev={d['prevalence']:.2f}  OR {d['odds_ratio']:.2f} {d['or_ci']} -> {r.get('odds_ratio')} {r.get('or_ci')}")
    print(f"\nWrote {OUT / 'study_report.json'} and {OUT / 'voice_agent_playbook.json'}")


def step_approaches(args) -> None:
    """Benchmark every approach family on real calls (topic + outcome), train Jan-Feb, test Mar."""
    from app.services.rank1.pipeline import classify_outcome
    from app.services.sps import approaches as ap
    from app.services.sps.behaviors import eligible_agent_turns

    rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_labeled.jsonl")}
    if not rows:
        raise SystemExit("Run the label step first.")
    calls = [c for c in read_jsonl(INPUT) if c["call_id"] in rows]
    for c in calls:
        r = rows[c["call_id"]]
        r.update({k: r["heuristic"][k] for k in ("resolved", "fcr_7d")})
    turns = {c["call_id"]: _turns(c) for c in calls}
    ids = [c["call_id"] for c in calls]
    # The customer's early words (where the issue is stated) drive topic classification.
    early_customer = {
        cid: [t["text"] for t in turns[cid][: max(6, len(turns[cid]) * 2 // 5)] if t["speaker"] == "Customer"] for cid in ids
    }
    agent_sentences = {cid: [text for _, text in eligible_agent_turns(turns[cid])] for cid in ids}

    emb_customer = emb_agent = None
    if not args.no_embeddings:
        print("Embedding with MiniLM on CPU (cached after the first run)...", flush=True)
        emb_customer = ap.embed_documents([early_customer[c] for c in ids], OUT / "emb_minilm_customer.npy")
        emb_agent = ap.embed_documents([agent_sentences[c] for c in ids], OUT / "emb_minilm_agent.npy")
    index = {cid: i for i, cid in enumerate(ids)}
    train_ids = [c for c in ids if rows[c]["timestamp"] < analysis.DISCOVERY_END]
    test_ids = [c for c in ids if rows[c]["timestamp"] >= analysis.DISCOVERY_END]

    def pick(emb, selected):
        return None if emb is None else emb[[index[c] for c in selected]]

    topic = ap.topic_benchmark(
        [" ".join(early_customer[c]) for c in train_ids],
        [" ".join(early_customer[c]) for c in test_ids],
        [rows[c]["issue"] for c in train_ids],
        [rows[c]["issue"] for c in test_ids],
        pick(emb_customer, train_ids),
        pick(emb_customer, test_ids),
    )
    by_id = {c["call_id"]: c for c in calls}
    outcome = {}
    for target in ("resolved", "fcr_7d"):
        legacy = None
        if target == "resolved":
            legacy = [1.0 if classify_outcome(by_id[c]["transcript_text"]) == "resolved" else 0.0 for c in test_ids]
        outcome[target] = ap.outcome_benchmark(
            [rows[c] for c in train_ids],
            [rows[c] for c in test_ids],
            target,
            legacy_scores=legacy,
            emb_tr=pick(emb_agent, train_ids),
            emb_te=pick(emb_agent, test_ids),
        )
    report = {"split": {"train": len(train_ids), "test": len(test_ids)}, "topic": topic, "outcome": outcome}
    write_json(OUT / "approaches_report.json", report)
    print(f"\nTOPIC (customer's early turns -> issue), train {len(train_ids)} / test {len(test_ids)}")
    for a in topic:
        print(f"  {a['id']:22s} macroF1={a['macro_f1']}  acc={a['accuracy']}  {a['seconds']}s")
    for target, res in outcome.items():
        print(f"\nOUTCOME target={target}")
        for a in res:
            print(f"  {a['id']:22s} AUC={a['auc']}  PR-AUC={a['pr_auc']}  Brier={a['brier']}  BalAcc={a['balanced_accuracy']}  {a['seconds']}s")


def _early_customer(turns: list[dict]) -> str:
    return " ".join(t["text"] for t in turns[: max(6, len(turns) * 2 // 5)] if t["speaker"] == "Customer")


def step_issues(args) -> None:
    """Discover issue types from SPS call reasons (multi-issue), benchmark discovery + live detectors,
    and build observed-fact outcome labels (same-issue callback by learned issues + SPS summary)."""
    import joblib
    import numpy as np

    from app.services.sps import approaches as ap
    from app.services.sps import discovery as dz

    calls = read_jsonl(INPUT)
    calls.sort(key=lambda c: c["call_id"])
    ids = [c["call_id"] for c in calls]
    month = {c["call_id"]: (c.get("timestamp_start") or "") for c in calls}
    tr = [i for i, c in enumerate(ids) if month[c] < analysis.DISCOVERY_END]
    te = [i for i, c in enumerate(ids) if month[c] >= analysis.DISCOVERY_END]
    reasons = [c["metadata"]["sps_summary"].get("reason") or "" for c in calls]
    turns_all = [_turns(c) for c in calls]
    customer = [_early_customer(t) for t in turns_all]
    customer_full = [" ".join(x["text"] for x in t if x["speaker"] == "Customer") for t in turns_all]
    cleaner = dz.Cleaner().fit([reasons[i] for i in tr], [customer_full[i] for i in tr])
    print(f"Summary phrasing learned from data (customer rarely says it): {len(cleaner.dropped)} words dropped", flush=True)

    memo: dict[str, np.ndarray] = {}
    encoder = [None]

    def embed(texts: list[str]):
        todo = list({t for t in texts if t not in memo})
        if todo:
            if encoder[0] is None:
                encoder[0] = ap.MiniLM()
            for t, v in zip(todo, encoder[0].encode(todo)):
                memo[t] = v
        return np.vstack([memo[t] for t in texts])

    approaches = tuple(args.approaches.split(",")) if args.approaches else dz.APPROACHES
    k_grid = tuple(int(k) for k in args.k.split(",")) if args.k else dz.K_GRID
    print(f"Issue discovery on {len(tr)} Jan-Feb reasons (held-out March: {len(te)})", flush=True)
    started = time.time()
    results, fitted = dz.benchmark(
        [reasons[i] for i in tr], [reasons[i] for i in te], [customer[i] for i in tr], [customer[i] for i in te],
        embed, cleaner, approaches=approaches, k_grid=k_grid, log=lambda m: print(m, flush=True),
    )
    best = results[0]
    model = fitted[(best["approach"], best["k"])]
    print(f"\nChosen: {best['approach']} K={best['k']} (best mean rank {best['mean_rank']})", flush=True)

    assigned = model.assign(reasons)
    Y = dz._indicator(assigned, model.k)
    counter = dz.term_counter(cleaner, [reasons[i] for i in tr])
    terms = model.top_terms([reasons[i] for i in tr], [assigned[i] for i in tr], counter)

    # Observed-fact outcome labels.
    rows = []
    for call, issues in zip(calls, assigned):
        meta = call["metadata"]
        fus = [f for f in meta["contact_history"]["followups"] if f.get("within_outcome_window")]
        fu_issues = [set().union(*[set(a) for a in model.assign(f["reasons"])]) if f["reasons"] else set() for f in fus]
        same = any(set(issues) & s for s in fu_issues)
        all_addr = bool(meta["sps_summary"].get("all_addressed"))
        rows.append(
            {
                "call_id": call["call_id"],
                "timestamp": call.get("timestamp_start"),
                "issues": {str(k): v for k, v in issues.items()},
                "summary_all_addressed": all_addr,
                "any_callback_7d": bool(fus),
                "same_issue_callback_7d": same,
                "callback_reason_missing": any(not f["reasons"] for f in fus),
                "window_complete": meta["contact_history"].get("followup_window_complete"),
                "no_same_issue_callback_7d": not same,
                "resolved": all_addr and not same,
            }
        )

    emb = None
    if not args.no_embeddings:
        print("Embedding customer text with MiniLM for the detector benchmark (cached)...", flush=True)
        emb = ap.embed_documents([[s] for s in customer], OUT / "emb_minilm_customer_issues.npy")
    detectors = dz.detector_benchmark(
        [customer[i] for i in tr], [customer[i] for i in te], Y[tr], Y[te],
        None if emb is None else emb[tr], None if emb is None else emb[te],
    )

    n = len(rows)
    issues_out = []
    for j in range(model.k):
        members = [r for r, y in zip(rows, Y[:, j]) if y]
        issues_out.append(
            {
                "issue_id": j,
                "auto_name": " / ".join(terms[j][:3]),
                "top_terms": terms[j],
                "calls": len(members),
                "share": round(len(members) / n, 4),
                "resolved_rate": round(sum(r["resolved"] for r in members) / max(len(members), 1), 4),
                "same_issue_callback_rate": round(sum(r["same_issue_callback_7d"] for r in members) / max(len(members), 1), 4),
            }
        )
    co = Y.T @ Y
    pairs = sorted(((int(co[a, b]), a, b) for a in range(model.k) for b in range(a + 1, model.k) if co[a, b]), reverse=True)[:15]
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "SPS summary 'Reason for the call' (Jan-Feb fit, March held out)",
        "selection_rule": "lowest mean rank over coherence (NPMI), stability (matched Jaccard over 3 refits), learnability (customer words -> issues, macro-F1 on March); ties -> higher learnability",
        "mix_share": dz.MIX_SHARE,
        "summary_phrasing_dropped": dict(sorted(cleaner.dropped.items(), key=lambda kv: kv[1])),
        "discovery_benchmark": results,
        "chosen": {"approach": best["approach"], "k": best["k"]},
        "issues": issues_out,
        "top_issue_pairs": [{"issues": [a, b], "names": [issues_out[a]["auto_name"], issues_out[b]["auto_name"]], "calls": c} for c, a, b in pairs],
        "detector_benchmark": detectors,
        "labels": {
            "calls": n,
            "multi_issue_share": round(float((Y.sum(1) > 1).mean()), 4),
            "summary_all_addressed": round(sum(r["summary_all_addressed"] for r in rows) / n, 4),
            "any_callback_7d": round(sum(r["any_callback_7d"] for r in rows) / n, 4),
            "same_issue_callback_7d": round(sum(r["same_issue_callback_7d"] for r in rows) / n, 4),
            "resolved": round(sum(r["resolved"] for r in rows) / n, 4),
            "definition": "resolved = SPS summary lists nothing unaddressed AND no callback within 7 days that shares a discovered issue",
        },
        "runtime_seconds": round(time.time() - started, 1),
    }
    write_json(OUT / "issue_discovery.json", report)
    with (OUT / "calls_issues.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for r in rows:
            handle.write(json.dumps(r) + "\n")
    model.embed = None
    (OUT / "models").mkdir(exist_ok=True)
    joblib.dump(model, OUT / "models" / "issue_model.joblib")

    print("\nDiscovered issues:")
    for it in sorted(issues_out, key=lambda x: -x["calls"]):
        print(f"  #{it['issue_id']:2d} {it['auto_name']:45s} calls={it['calls']:5d}  resolved={it['resolved_rate']:.2f}  same-issue callback={it['same_issue_callback_rate']:.2f}")
    print("\nMost common issue pairs:")
    for p in report["top_issue_pairs"][:8]:
        print(f"  {p['names'][0]}  +  {p['names'][1]}: {p['calls']}")
    print("\nLive detectors (customer words -> issues, train Jan-Feb, test March):")
    for d in detectors:
        print(f"  {d['id']:20s} macroF1={d['macro_f1']}  microF1={d['micro_f1']}  samplesF1={d['samples_f1']}  {d['seconds']}s")
    print("\nLabels:", json.dumps(report["labels"], indent=2))


def _embed_unique(texts: list[str], cache: Path, log=print):
    """MiniLM vectors for unique texts, length-sorted batches (much less padding), cached with a content hash."""
    import numpy as np

    from app.services.sps import approaches as ap

    digest = hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()[:16]
    meta = cache.with_suffix(".sha")
    if cache.exists() and meta.exists() and meta.read_text().strip() == digest:
        return np.load(cache)
    if not ap.MINILM_DIR.exists():
        return None
    model = ap.MiniLM()
    order = np.argsort([len(t) for t in texts], kind="stable")
    out = np.zeros((len(texts), 384), dtype=np.float32)
    started = time.time()
    step = 20000
    for start in range(0, len(order), step):
        idx = order[start : start + step]
        out[idx] = model.encode([texts[i] for i in idx], batch=256)
        log(f"  embedded {min(start + step, len(order))}/{len(order)} sentences ({time.time() - started:.0f}s)")
    np.save(cache, out)
    meta.write_text(digest)
    return out


def step_behaviors(args) -> None:
    """Phase 3: discover agent behavior types from the data (version A) and outcome text models (version B),
    with effects per issue mix. Needs the issues step (calls_issues.jsonl) and the label step (controls)."""
    import joblib
    import numpy as np
    from scipy.sparse import csr_matrix

    from app.services.sps import behavior_discovery as bd

    def log(msg):
        print(msg, flush=True)

    issue_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_issues.jsonl")}
    ctrl_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_labeled.jsonl")}
    issue_report = json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))
    issue_names = {it["issue_id"]: it["auto_name"] for it in issue_report["issues"]}
    m = len(issue_names)
    if not issue_rows or not ctrl_rows:
        raise SystemExit("Run the label and issues steps first.")

    calls = sorted(read_jsonl(INPUT), key=lambda c: c["call_id"])
    calls = [c for c in calls if c["call_id"] in issue_rows and c["call_id"] in ctrl_rows]
    n = len(calls)
    ids = [c["call_id"] for c in calls]
    is_tr = np.array([(c.get("timestamp_start") or "") < analysis.DISCOVERY_END for c in calls])
    tr, te = np.flatnonzero(is_tr), np.flatnonzero(~is_tr)
    if args.label == "llm":
        from app.services.sps.llm_labeler import PROMPT_VERSION
        llm = {r["call_id"]: r["label"] for r in read_jsonl(OUT / "llm_labels.jsonl")
               if r.get("label") and r.get("prompt_version") == PROMPT_VERSION}
        missing = [c for c in ids if c not in llm]
        if missing:
            raise SystemExit(f"{len(missing)} calls have no LLM label; run the llm step first.")
        # The LLM judges the call from its transcript; the 7-day same-issue callback stays observed (LLM agreement on it was weak).
        y = np.array([llm[c]["in_call_status"] == "resolved" and issue_rows[c]["no_same_issue_callback_7d"] for c in ids], dtype=int)
        outcome_def = "resolved = GPU LLM judge (Qwen3-32B, transcript) says resolved in-call AND no same-issue callback within 7 days"
    else:
        y = np.array([issue_rows[c]["resolved"] for c in ids], dtype=int)
        outcome_def = "resolved = SPS summary lists nothing unaddressed AND no same-issue callback within 7 days (observed facts)"
    suffix = "" if args.label == "observed" else f"_{args.label}"
    log(f"label={args.label} resolved_rate={y.mean():.3f}")
    issue_sets = [frozenset(int(k) for k in issue_rows[c]["issues"]) for c in ids]
    I = np.zeros((n, m), dtype=float)
    for i, s in enumerate(issue_sets):
        for j in s:
            I[i, j] = 1

    # Units: agent sentences from the first 75% of turns.
    owner, turn_no, relpos, raw = [], [], [], []
    for i, call in enumerate(calls):
        for t, p, s in bd.agent_units(_turns(call)):
            owner.append(i)
            turn_no.append(t)
            relpos.append(p)
            raw.append(s)
    owner, turn_no, relpos = np.array(owner), np.array(turn_no), np.array(relpos)
    norm = [bd.normalize(s) for s in raw]
    log(f"{n} calls ({len(tr)} Jan-Feb discovery / {len(te)} March replication), {len(norm)} agent sentences from the first 75% of turns")

    # Fit sample: unique Jan-Feb sentences (so repeated boilerplate does not dominate the grouping).
    first_seen: dict[str, int] = {}
    for idx, (o, s) in enumerate(zip(owner, norm)):
        if is_tr[o] and s not in first_seen:
            first_seen[s] = idx
    pool = np.array(sorted(first_seen.values()))
    rng = np.random.default_rng(0)
    fit_idx = np.sort(rng.choice(pool, size=min(args.sample, len(pool)), replace=False))
    vec = bd.sentence_vectorizer().fit([norm[i] for i in fit_idx])
    X_all = vec.transform(norm)
    counter = bd.sentence_counter().fit([norm[i] for i in fit_idx])
    counts_fit = counter.transform([norm[i] for i in fit_idx])
    vocab = counter.get_feature_names_out()
    log(f"Fit sample: {len(fit_idx)} of {len(pool)} unique Jan-Feb sentences; vocabulary {len(vec.vocabulary_)}")

    E_all = None
    if not args.no_embeddings:
        uniq = sorted(set(norm))
        pos = {s: i for i, s in enumerate(uniq)}
        log(f"MiniLM embeddings for {len(uniq)} unique sentences (cached)...")
        E_u = _embed_unique(uniq, OUT / "emb_minilm_agent_sentences.npy", log)
        if E_u is not None:
            E_all = E_u[np.array([pos[s] for s in norm])]
            del E_u

    approaches = tuple(args.approaches.split(",")) if args.approaches else bd.APPROACHES
    k_grid = tuple(int(k) for k in args.k.split(",")) if args.k else bd.K_GRID
    log("\nBehavior-type discovery benchmark:")
    started = time.time()
    results, fitted = bd.benchmark(X_all, E_all, owner, is_tr[owner], fit_idx, counts_fit, vocab, I, y, tr, te,
                                   approaches=approaches, k_grid=k_grid, vec=vec, log=log)
    best = results[0]
    model = fitted[(best["approach"], best["k"])]
    K = model.k
    log(f"\nChosen: {best['approach']} K={K} (mean rank {best['mean_rank']})")

    labels, typ = model.predict_matrix(X_all, E_all)
    B = bd.call_matrix(labels, owner, n, K)
    Bd = B.toarray().astype(bool)
    terms = bd.top_terms(counts_fit, model.predict_matrix(X_all[fit_idx], None if E_all is None else E_all[fit_idx])[0], K, vocab)

    # Controls + agent fixed effects.
    agents = np.array([ctrl_rows[c]["agent_id"] for c in ids])
    agent_index = {a: j for j, a in enumerate(sorted(set(agents)))}
    A = csr_matrix((np.ones(n), (np.arange(n), [agent_index[a] for a in agents])), shape=(n, len(agent_index)))
    months = sorted({ctrl_rows[c]["month"] for c in ids})
    C = np.array([
        [math.log1p(ctrl_rows[c]["turn_count"]), min(ctrl_rows[c]["prior_contacts_30d"], 5), ctrl_rows[c]["agent_word_share"]]
        + [float(ctrl_rows[c]["month"] == mo) for mo in months]
        for c in ids
    ])

    def examples_for(j, call_mask, limit=3):
        idx = np.flatnonzero((labels == j) & call_mask[owner])
        idx = idx[np.argsort(-typ[idx])]
        seen, out = set(), []
        for s in idx:
            w = len(norm[s].split())
            if norm[s] in seen or not 5 <= w <= 40:
                continue
            seen.add(norm[s])
            out.append({"call_id": ids[owner[s]], "turn": int(turn_no[s]), "agent_said": raw[s]})
            if len(out) >= limit:
                break
        return out

    resolved_mask = y.astype(bool)
    types = []
    for j in range(K):
        sel = labels == j
        has = Bd[:, j]
        types.append({
            "type_id": j,
            "auto_name": " / ".join(terms[j][:3]),
            "top_terms": terms[j],
            "sentence_share": round(float(sel.mean()), 4),
            "call_coverage": round(float(has.mean()), 4),
            "median_position": round(float(np.median(relpos[sel])), 3) if sel.any() else None,
            "resolved_rate_with": round(float(y[has].mean()), 4) if has.any() else None,
            "resolved_rate_without": round(float(y[~has].mean()), 4) if (~has).any() else None,
            "examples": examples_for(j, np.ones(n, bool), 5),
        })

    # Adjusted effects: discovery (Jan-Feb) and replication (March), overall and with issue interactions.
    log(f"\nAdjusted effects (agent fixed effects, agent-clustered bootstrap x{args.boot})...")
    fits = {}
    for period, rows_idx in (("discovery", tr), ("replication", te)):
        for inter in (False, True):
            t0 = time.time()
            fits[(period, inter)] = bd.fit_effects(B[rows_idx], I[rows_idx], C[rows_idx], A[rows_idx], y[rows_idx], agents[rows_idx],
                                                   interactions=inter, boot=args.boot)
            log(f"  {period:11s} interactions={inter!s:5s} {time.time() - t0:.0f}s")

    def arm_ok(mask, j):
        w = Bd[mask, j]
        return w.sum() >= bd.MIN_ARM and (~w).sum() >= bd.MIN_ARM

    overall = []
    for j in range(K):
        if not (arm_ok(is_tr, j) and arm_ok(~is_tr, j)):
            continue
        d = bd.mix_effect(fits[("discovery", False)], j, None)
        r = bd.mix_effect(fits[("replication", False)], j, None)
        overall.append({"type_id": j, "auto_name": types[j]["auto_name"], "discovery": d, "replication": r, "verdict": bd.verdict(d, r)})
    order = {"supported_positive": 0, "suggestive_positive": 1, "no_reliable_effect": 2, "suggestive_negative": 3, "supported_negative": 4}
    overall.sort(key=lambda v: (order[v["verdict"]], -v["discovery"]["odds_ratio"]))

    mixes = bd.frequent_mixes(issue_sets, min_calls=args.min_mix)
    mix_out = []
    for mix in mixes:
        in_mix = np.array([set(mix) <= s for s in issue_sets])
        recs, avoid, effects = [], [], []
        for j in range(K):
            if not (arm_ok(in_mix & is_tr, j) and arm_ok(in_mix & ~is_tr, j)):
                continue
            d = bd.mix_effect(fits[("discovery", True)], j, mix)
            r = bd.mix_effect(fits[("replication", True)], j, mix)
            v = bd.verdict(d, r)
            w = Bd[in_mix, j]
            item = {
                "type_id": j,
                "auto_name": types[j]["auto_name"],
                "used_in": round(float(w.mean()), 4),
                "resolved_rate_with": round(float(y[in_mix][w].mean()), 4),
                "resolved_rate_without": round(float(y[in_mix][~w].mean()), 4),
                "discovery": d,
                "replication": r,
                "verdict": v,
            }
            effects.append(item)
            if v.endswith("positive"):
                recs.append({**item, "examples": examples_for(j, in_mix & resolved_mask)})
            elif v.endswith("negative"):
                avoid.append(item)
        recs.sort(key=lambda x: (order[x["verdict"]], -x["discovery"]["odds_ratio"]))
        avoid.sort(key=lambda x: (-order[x["verdict"]], x["discovery"]["odds_ratio"]))
        mix_out.append({
            "issues": list(mix),
            "names": [issue_names[i] for i in mix],
            "calls": int(in_mix.sum()),
            "resolved_rate": round(float(y[in_mix].mean()), 4),
            "recommended": recs,
            "avoid": avoid,
            "all_effects": effects,
        })

    # Version B: outcome text models on the same agent sentences.
    log("\nOutcome text models (agent words -> resolved, train Jan-Feb, test March):")
    docs = [""] * n
    parts = defaultdict(list)
    for o, s in zip(owner, norm):
        parts[o].append(s)
    for o, ss in parts.items():
        docs[o] = " ".join(ss)
    emb_call = None
    if E_all is not None:
        emb_call = np.zeros((n, E_all.shape[1]), dtype=np.float32)
        np.add.at(emb_call, owner, E_all)
        emb_call /= np.maximum(np.linalg.norm(emb_call, axis=1, keepdims=True), 1e-9)
    text_results, keep = bd.outcome_text_benchmark(docs, B, I, C, A, emb_call, y, tr, te)
    for r in text_results:
        log(f"  {r['id']:22s} AUC={r['auc']}  PR-AUC={r['pr_auc']}  Brier={r['brier']}  {r['seconds']}s")

    wvec, wmodel = keep["word_tfidf_lr"]
    contrib = bd.sentence_contributions(wvec, wmodel, norm, len(wvec.vocabulary_))
    type_contrib = np.array([contrib[(labels == j) & is_tr[owner]].mean() if ((labels == j) & is_tr[owner]).any() else np.nan for j in range(K)])
    log_or = np.full(K, np.nan)
    for v in overall:
        log_or[v["type_id"]] = math.log(v["discovery"]["odds_ratio"])
    agreement = bd.spearman(type_contrib, log_or)
    for t, c in zip(types, type_contrib):
        t["text_model_mean_contribution"] = None if np.isnan(c) else round(float(c), 4)

    def lines(mask, sign, limit=5):
        idx = np.flatnonzero(mask[owner])
        idx = idx[np.argsort(-sign * contrib[idx])]
        seen, out = set(), []
        for s in idx:
            if norm[s] in seen or not 5 <= len(norm[s].split()) <= 40:
                continue
            seen.add(norm[s])
            out.append({"call_id": ids[owner[s]], "turn": int(turn_no[s]), "type_id": int(labels[s]), "contribution": round(float(contrib[s]), 4), "agent_said": raw[s]})
            if len(out) >= limit:
                break
        return out

    for mo in mix_out:
        in_mix = np.array([set(mo["issues"]) <= s for s in issue_sets])
        mo["lines_with_resolution"] = lines(in_mix, 1)
        mo["lines_with_non_resolution"] = lines(in_mix, -1)

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "label": args.label,
        "outcome": outcome_def,
        "units": "agent sentences from the first 75% of each call's turns",
        "selection_rule": "lowest mean rank over coherence (NPMI), stability (matched Jaccard over 3 refits), outcome signal (March AUC of behavior types + issue mix); ties -> higher outcome signal",
        "effects_model": "logistic regression: behavior types + issue mix + log turns + prior contacts + agent talk share + month + agent fixed effects; issue-mix effects add L2-shrunk behavior x issue interactions; 95% CI from agent-clustered bootstrap; supported = discovery (Jan-Feb) and replication (March) CIs both exclude 1 in the same direction",
        "calls": n, "sentences": len(norm), "discovery_calls": len(tr), "replication_calls": len(te),
        "benchmark": results,
        "chosen": {"approach": best["approach"], "k": K},
        "behavior_types": types,
        "overall_effects": overall,
        "issue_mixes": mix_out,
        "outcome_text_benchmark": text_results,
        "version_agreement_spearman": agreement,
        "issue_names": issue_names,
        "runtime_seconds": round(time.time() - started, 1),
    }
    write_json(OUT / f"behavior_discovery{suffix}.json", report)
    with (OUT / f"calls_behaviors{suffix}.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        per_call = defaultdict(lambda: defaultdict(list))
        for o, lab, t in zip(owner, labels, turn_no):
            if lab >= 0:
                per_call[o][int(lab)].append(int(t))
        for i, c in enumerate(ids):
            handle.write(json.dumps({"call_id": c, "behavior_turns": {str(k): sorted(set(v)) for k, v in per_call[i].items()}}) + "\n")
    (OUT / "models").mkdir(exist_ok=True)
    joblib.dump(model, OUT / "models" / f"behavior_model{suffix}.joblib")

    log("\nBehavior types (top terms only):")
    for t in sorted(types, key=lambda t: -t["call_coverage"]):
        log(f"  #{t['type_id']:2d} {t['auto_name']:42s} in {t['call_coverage']:.0%} of calls  pos={t['median_position']}  resolved with/without={t['resolved_rate_with']:.2f}/{t['resolved_rate_without']:.2f}")
    log("\nOverall adjusted effects (odds ratio, discovery -> replication):")
    for v in overall:
        d, r = v["discovery"], v["replication"]
        log(f"  #{v['type_id']:2d} {v['auto_name']:42s} {d['odds_ratio']:.2f} {d['or_ci']} -> {r['odds_ratio']:.2f} {r['or_ci']}  {v['verdict']}")
    log("\nIssue mixes (supported/suggestive behaviors):")
    for mo in mix_out:
        log(f"  {' + '.join(mo['names'])[:70]:70s} calls={mo['calls']:5d} resolved={mo['resolved_rate']:.2f}  do={len(mo['recommended'])} avoid={len(mo['avoid'])}")
    log(f"\nVersion A vs B agreement (Spearman, behavior-type effect vs text-model contribution): {agreement}")


def step_name(args) -> None:
    """Name discovered issues and behavior types with the internal GPU LLM (names only; groupings stay data-driven)."""
    from concurrent.futures import ThreadPoolExecutor

    from app.services.sps import coach as ch
    from app.services.sps.llm_labeler import OpenAICompatibleJudge

    base_url, model = os.getenv("CI_LLM_BASE_URL"), os.getenv("CI_LLM_MODEL")
    if not base_url or not model:
        raise SystemExit("Set CI_LLM_BASE_URL and CI_LLM_MODEL for the SPS GPU endpoint.")
    judge = OpenAICompatibleJudge(base_url, model, os.getenv("CI_LLM_API_KEY"), system=ch.NAMING_SYSTEM, max_tokens=300)

    jobs = []  # (kind, key, label, prompt)
    issue_report = json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))
    calls = {c["call_id"]: c for c in read_jsonl(INPUT)}
    best: dict[str, list] = defaultdict(list)
    for r in read_jsonl(OUT / "calls_issues.jsonl"):
        for k, v in r["issues"].items():
            best[k].append((v, r["call_id"]))
    for it in issue_report["issues"]:
        k = str(it["issue_id"])
        top = sorted(best[k], reverse=True)[:8]
        examples = [calls[c]["metadata"]["sps_summary"].get("reason") or "" for _, c in top if c in calls]
        jobs.append(("issue", k, None, ch.naming_prompt("issue", it["top_terms"], [e for e in examples if e])))
    for label in args.labels.split(","):
        path = OUT / ("behavior_discovery.json" if label == "observed" else f"behavior_discovery_{label}.json")
        if not path.exists():
            continue
        for t in json.loads(path.read_text(encoding="utf-8"))["behavior_types"]:
            jobs.append(("behavior", str(t["type_id"]), label, ch.naming_prompt("behavior", t["top_terms"], [e["agent_said"] for e in t["examples"]])))

    def run(job):
        kind, key, label, prompt = job
        for _ in range(2):
            try:
                parsed = ch.parse_name(judge(prompt), kind)
            except Exception as exc:  # noqa: BLE001 - report and keep going
                parsed, err = None, type(exc).__name__
            if parsed:
                return job, parsed
        return job, None

    names: dict = {"model": judge.name, "issues": {}, "behaviors": {}}
    failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for (kind, key, label, _), parsed in pool.map(run, jobs):
            if parsed is None:
                failed += 1
                continue
            if kind == "issue":
                names["issues"][key] = parsed
            else:
                names["behaviors"].setdefault(label, {})[key] = parsed
    write_json(OUT / "names.json", names)
    print(f"Named {len(jobs) - failed}/{len(jobs)} groups with {judge.name} -> {OUT / 'names.json'}")
    for k, v in sorted(names["issues"].items(), key=lambda kv: int(kv[0])):
        print(f"  issue {k:>2}: {v['name']}")
    for label, group in names["behaviors"].items():
        for k, v in sorted(group.items(), key=lambda kv: int(kv[0])):
            print(f"  {label} type {k:>2}: {v['name']}{'' if v['actionable'] else '  [not actionable]'}")


def step_coach(args) -> None:
    """Build the turn-level coach: issue detector (customer words -> issues) + behavior model + effects config."""
    import joblib
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score
    from sklearn.multiclass import OneVsRestClassifier

    from app.services.sps import coach as ch
    from app.services.sps import discovery as dz

    suffix = "" if args.label == "observed" else f"_{args.label}"
    report = json.loads((OUT / f"behavior_discovery{suffix}.json").read_text(encoding="utf-8"))
    issue_report = json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))
    names_path = OUT / "names.json"
    names = json.loads(names_path.read_text(encoding="utf-8")) if names_path.exists() else {}
    config = ch.build_config(report, issue_report, names, args.label)

    issue_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_issues.jsonl")}
    calls = sorted((c for c in read_jsonl(INPUT) if c["call_id"] in issue_rows), key=lambda c: c["call_id"])
    issue_ids = sorted(int(i["issue_id"]) for i in issue_report["issues"])
    col = {iid: j for j, iid in enumerate(issue_ids)}
    Y = np.zeros((len(calls), len(issue_ids)), dtype=int)
    for i, c in enumerate(calls):
        for k in issue_rows[c["call_id"]]["issues"]:
            Y[i, col[int(k)]] = 1
    text = [_early_customer(_turns(c)) for c in calls]
    is_tr = np.array([(c.get("timestamp_start") or "") < analysis.DISCOVERY_END for c in calls])

    def fit(idx):
        vec = TfidfVectorizer(token_pattern=dz.TOKEN, ngram_range=(1, 2), min_df=5, max_features=60000, sublinear_tf=True)
        clf = OneVsRestClassifier(LogisticRegression(C=4.0, max_iter=3000), n_jobs=-1).fit(vec.fit_transform([text[i] for i in idx]), Y[idx])
        return vec, clf

    vec, clf = fit(np.flatnonzero(is_tr))
    pred = dz.at_least_one(clf.predict_proba(vec.transform([text[i] for i in np.flatnonzero(~is_tr)])))
    held_out = {"macro_f1": round(float(f1_score(Y[~is_tr], pred, average="macro", zero_division=0)), 4),
                "samples_f1": round(float(f1_score(Y[~is_tr], pred, average="samples", zero_division=0)), 4)}
    vec, clf = fit(np.arange(len(calls)))  # deploy on all months
    config["issue_detector"] = {"model": "word TF-IDF + one-vs-rest logistic regression on the customer's words", "march_held_out": held_out}

    model = joblib.load(OUT / "models" / f"behavior_model{suffix}.joblib")
    model.encoder = None
    (OUT / "models").mkdir(exist_ok=True)
    joblib.dump({"config": config, "issue_detector": {"vec": vec, "clf": clf, "issue_ids": issue_ids}, "behavior_model": model},
                OUT / "models" / f"coach_{args.label}.joblib")
    print(json.dumps({"label": args.label, "grouping": config["grouping"], "named_by_llm": config["named_by_llm"],
                      "issue_detector_march": held_out, "mixes": len(config["mixes"])}, indent=2))


def step_llm_approaches(args) -> None:
    """Run the hybrid approaches that need the GPU LLM and fill their rows in every benchmark report:
    SVM top-k + LLM rerank (discovered issues, multi-label; SPS taxonomy, single-label) and the LLM judge (resolution)."""
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics import accuracy_score, average_precision_score, balanced_accuracy_score, brier_score_loss, f1_score, roc_auc_score
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.svm import LinearSVC

    from app.services.sps import llm_rerank as lr
    from app.services.sps.llm_labeler import PROMPT_VERSION, OpenAICompatibleJudge

    base_url, model = os.getenv("CI_LLM_BASE_URL"), os.getenv("CI_LLM_MODEL")
    if not base_url or not model:
        raise SystemExit("Set CI_LLM_BASE_URL and CI_LLM_MODEL for the SPS GPU endpoint.")
    judge = OpenAICompatibleJudge(base_url, model, os.getenv("CI_LLM_API_KEY"), system=lr.RERANK_SYSTEM, max_tokens=60)
    cache = OUT / "llm_rerank_cache.jsonl"
    k = args.k

    def char():
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=10, max_features=80000, sublinear_tf=True)

    def upsert(results: list[dict], row: dict, key: str) -> list[dict]:
        out = [r for r in results if r["id"] != row["id"]] + [row]
        return sorted(out, key=lambda r: -(r.get(key) if r.get(key) is not None else -1))

    calls = sorted(read_jsonl(INPUT), key=lambda c: c["call_id"])
    turns = {c["call_id"]: _turns(c) for c in calls}
    month = {c["call_id"]: c.get("timestamp_start") or "" for c in calls}
    names = json.loads((OUT / "names.json").read_text(encoding="utf-8")) if (OUT / "names.json").exists() else {}

    # ---- 1. discovered issues (multi-label): SVM top-k + LLM rerank
    issue_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_issues.jsonl")}
    issue_report = json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))
    issue_ids = sorted(int(i["issue_id"]) for i in issue_report["issues"])
    auto = {int(i["issue_id"]): i["auto_name"] for i in issue_report["issues"]}
    named = {int(key): v for key, v in names.get("issues", {}).items()}
    cand_info = {i: (i, named.get(i, {}).get("name") or auto[i], named.get(i, {}).get("description", "")) for i in issue_ids}
    ids = [c["call_id"] for c in calls if c["call_id"] in issue_rows]
    text = {c: _early_customer(turns[c]) for c in ids}
    tr = [c for c in ids if month[c] < analysis.DISCOVERY_END]
    te = [c for c in ids if month[c] >= analysis.DISCOVERY_END]
    col = {iid: j for j, iid in enumerate(issue_ids)}

    def ymat(sel):
        Y = np.zeros((len(sel), len(issue_ids)), dtype=int)
        for r, c in enumerate(sel):
            for key in issue_rows[c]["issues"]:
                Y[r, col[int(key)]] = 1
        return Y

    Y_tr, Y_te = ymat(tr), ymat(te)
    started = time.time()
    vec = char()
    svm = OneVsRestClassifier(LinearSVC(C=0.5), n_jobs=-1).fit(vec.fit_transform([text[c] for c in tr]), Y_tr)
    top = lr.top_k(svm.decision_function(vec.transform([text[c] for c in te])), k)
    recall_at_k = float(np.mean([Y_te[r, top[r]].sum() / max(Y_te[r].sum(), 1) for r in range(len(te))]))
    picked = lr.run_rerank("issues_multi", te, [text[c] for c in te], [[cand_info[issue_ids[j]] for j in row] for row in top], judge,
                           multi=True, cache=cache, workers=args.workers)
    pred = np.zeros_like(Y_te)
    fallback = 0
    for r, c in enumerate(te):
        chosen = picked.get(c)
        if not chosen:
            fallback += 1
            chosen = [issue_ids[top[r, 0]]]
        for iid in chosen:
            pred[r, col[iid]] = 1
    row = {"id": "svm_topk_llm_rerank", "family": "Hybrid",
           "summary": f"Character TF-IDF SVM proposes top-{k} issues, {model} (internal GPU) keeps those the customer raises",
           "macro_f1": round(float(f1_score(Y_te, pred, average="macro", zero_division=0)), 4),
           "micro_f1": round(float(f1_score(Y_te, pred, average="micro", zero_division=0)), 4),
           "samples_f1": round(float(f1_score(Y_te, pred, average="samples", zero_division=0)), 4),
           "candidate_recall_at_k": round(recall_at_k, 4), "llm_fallbacks": fallback, "seconds": round(time.time() - started, 1)}
    issue_report["detector_benchmark"] = upsert(issue_report["detector_benchmark"], row, "macro_f1")
    write_json(OUT / "issue_discovery.json", issue_report)
    print("Discovered issues:", json.dumps(row), flush=True)

    # ---- 2. SPS taxonomy (single label): SVM top-k + LLM rerank
    rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_labeled.jsonl")}
    ids2 = [c["call_id"] for c in calls if c["call_id"] in rows]
    early = {c: " ".join(t["text"] for t in turns[c][: max(6, len(turns[c]) * 2 // 5)] if t["speaker"] == "Customer") for c in ids2}
    tr2 = [c for c in ids2 if rows[c]["timestamp"] < analysis.DISCOVERY_END]
    te2 = [c for c in ids2 if rows[c]["timestamp"] >= analysis.DISCOVERY_END]
    started = time.time()
    vec2 = char()
    svm2 = LinearSVC(C=0.5, class_weight="balanced").fit(vec2.fit_transform([early[c] for c in tr2]), [rows[c]["issue"] for c in tr2])
    classes = list(svm2.classes_)
    top2 = lr.top_k(svm2.decision_function(vec2.transform([early[c] for c in te2])), k)
    y_te2 = [rows[c]["issue"] for c in te2]
    recall2 = float(np.mean([classes.index(y) in top2[r] for r, y in enumerate(y_te2)]))
    cands2 = [[(int(j), classes[j].replace("_", " "), "") for j in row_] for row_ in top2]
    picked2 = lr.run_rerank("taxonomy_single", te2, [early[c] for c in te2], cands2, judge, multi=False, cache=cache, workers=args.workers)
    pred2, fallback2 = [], 0
    for r, c in enumerate(te2):
        chosen = picked2.get(c)
        if not chosen:
            fallback2 += 1
        pred2.append(classes[chosen[0]] if chosen else classes[top2[r, 0]])
    topic_row = {"id": "hybrid_llm", "family": "Hybrid",
                 "summary": f"Character TF-IDF SVM proposes top-{k} SPS issues, {model} (internal GPU) picks one",
                 "macro_f1": round(float(f1_score(y_te2, pred2, average="macro", zero_division=0)), 4),
                 "accuracy": round(float(accuracy_score(y_te2, pred2)), 4),
                 "candidate_recall_at_k": round(recall2, 4), "llm_fallbacks": fallback2, "seconds": round(time.time() - started, 1)}
    print("SPS taxonomy:", json.dumps(topic_row), flush=True)

    # ---- 3. LLM judge as a resolution score (March)
    llm = {r["call_id"]: r["label"] for r in read_jsonl(OUT / "llm_labels.jsonl") if r.get("label") and r.get("prompt_version") == PROMPT_VERSION}
    note = "the LLM reads the whole call including the ending; the text models see only the first 75% of agent turns"

    def judge_row(id_, y, statuses):
        p = lr.llm_judge_scores(statuses)
        y = np.asarray(y, dtype=int)
        return {"id": id_, "family": "Hybrid", "summary": f"{model} (internal GPU) reads the whole transcript and judges resolution",
                "auc": round(float(roc_auc_score(y, p)), 4), "pr_auc": round(float(average_precision_score(y, p)), 4),
                "brier": round(float(brier_score_loss(y, p)), 4), "balanced_accuracy": round(float(balanced_accuracy_score(y, p >= 1.0)), 4),
                "seconds": None, "note": note}

    approaches_path = OUT / "approaches_report.json"
    if approaches_path.exists():
        rep = json.loads(approaches_path.read_text(encoding="utf-8"))
        rep["topic"] = upsert(rep["topic"], topic_row, "macro_f1")
        for target in rep["outcome"]:
            out_row = judge_row("hybrid_llm", [int(rows[c]["heuristic"][target]) for c in te2], [llm.get(c, {}).get("in_call_status") for c in te2])
            rep["outcome"][target] = upsert(rep["outcome"][target], out_row, "auc")
            print(f"Outcome {target}:", json.dumps(out_row), flush=True)
        write_json(approaches_path, rep)
        study_path = OUT / "study_report.json"
        if study_path.exists():
            study = json.loads(study_path.read_text(encoding="utf-8"))
            study["model_approaches"], study["topic_approaches"] = rep["outcome"], rep["topic"]
            write_json(study_path, study)

    for suffix in ("", "_llm"):
        path = OUT / f"behavior_discovery{suffix}.json"
        if not path.exists():
            continue
        rep = json.loads(path.read_text(encoding="utf-8"))
        if suffix == "_llm":
            row_ = {"id": "llm_judge", "family": "Hybrid", "summary": "Not scored: the LLM judge is the label source for this run (circular)",
                    "auc": None, "pr_auc": None, "brier": None, "seconds": None}
        else:
            row_ = judge_row("llm_judge", [issue_rows[c]["resolved"] for c in te], [llm.get(c, {}).get("in_call_status") for c in te])
            print("Behavior study (observed resolved):", json.dumps(row_), flush=True)
        rep["outcome_text_benchmark"] = upsert(rep["outcome_text_benchmark"], row_, "auc")
        write_json(path, rep)


def step_typed(args) -> None:
    """Typed one-step LLM decisions (Nimble-style): issue choice + resolution yes/no with answer probabilities,
    stacked with classic ML and distilled into a small student. Train Jan-Feb, score March."""
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
    from sklearn.model_selection import KFold
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.pipeline import make_union
    from sklearn.svm import LinearSVC

    from app.services.sps import discovery as dz
    from app.services.sps import typed_decisions as td

    base_url, model = os.getenv("CI_LLM_BASE_URL"), os.getenv("CI_LLM_MODEL")
    if not base_url or not model:
        raise SystemExit("Set CI_LLM_BASE_URL and CI_LLM_MODEL for the SPS GPU endpoint.")
    client = td.LogprobClient(base_url, model, os.getenv("CI_LLM_API_KEY"))
    cache = OUT / f"typed_cache_{model}.jsonl"
    tag = model.replace("/", "_")

    calls = sorted(read_jsonl(INPUT), key=lambda c: c["call_id"])
    issue_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_issues.jsonl")}
    calls = [c for c in calls if c["call_id"] in issue_rows]
    ids = [c["call_id"] for c in calls]
    is_tr = np.array([(c.get("timestamp_start") or "") < analysis.DISCOVERY_END for c in calls])
    tr, te = np.flatnonzero(is_tr), np.flatnonzero(~is_tr)
    issue_report = json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))
    names = json.loads((OUT / "names.json").read_text(encoding="utf-8")) if (OUT / "names.json").exists() else {}
    issue_ids = sorted(int(i["issue_id"]) for i in issue_report["issues"])
    auto = {int(i["issue_id"]): i["auto_name"] for i in issue_report["issues"]}
    named = {int(k): v for k, v in names.get("issues", {}).items()}
    options = [(i, named.get(i, {}).get("name") or auto[i], named.get(i, {}).get("description", "")) for i in issue_ids]
    block, allowed = td.issue_options(options)
    customer = [_early_customer(_turns(c)) for c in calls]

    started = time.time()
    issue_probs = td.run_typed("issue", ids, [td.issue_prompt(block, t) for t in customer], allowed, client, cache=cache, workers=args.workers)
    res_probs = td.run_typed("resolution", ids, [td.resolution_prompt(c.get("transcript_text") or "") for c in calls], ["A", "B"], client,
                             cache=cache, workers=args.workers)
    llm_seconds = round(time.time() - started, 1)
    missing = [c for c in ids if c not in issue_probs or c not in res_probs]
    if missing:
        raise SystemExit(f"{len(missing)} calls still missing typed answers; rerun to resume.")

    col = {iid: j for j, iid in enumerate(issue_ids)}
    Y = np.zeros((len(ids), len(issue_ids)), dtype=int)
    for r, c in enumerate(ids):
        for k in issue_rows[c]["issues"]:
            Y[r, col[int(k)]] = 1
    P = np.array([issue_probs[c] for c in ids])  # n x (issues + none)
    m = len(issue_ids)

    def scores(pred):
        return {"macro_f1": round(float(f1_score(Y[te], pred, average="macro", zero_division=0)), 4),
                "micro_f1": round(float(f1_score(Y[te], pred, average="micro", zero_division=0)), 4),
                "samples_f1": round(float(f1_score(Y[te], pred, average="samples", zero_division=0)), 4)}

    rows = []
    # 1) typed LLM alone: top answer + any other issue above a threshold tuned on Jan-Feb
    def decode(Pm, t):
        pred = (Pm[:, :m] >= t).astype(int)
        top = Pm[:, :m].argmax(1)
        pred[np.arange(len(Pm)), top] = 1
        return pred

    grid = [0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.99]
    best_t = max(grid, key=lambda t: f1_score(Y[tr], decode(P[tr], t), average="macro", zero_division=0))
    rows.append({"id": f"typed_llm_{tag}", "family": "Typed LLM", "summary": f"{model}: one-step issue choice, probability per issue (threshold {best_t} tuned on Jan-Feb)",
                 **scores(decode(P[te], best_t)), "seconds": llm_seconds})

    # 2) stacked: cross-fitted char-SVM + word-LR scores + typed LLM log-probabilities -> one logistic model per issue
    def char():
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=10, max_features=80000, sublinear_tf=True)

    def word():
        return TfidfVectorizer(token_pattern=dz.TOKEN, ngram_range=(1, 2), min_df=5, max_features=60000, sublinear_tf=True)

    text = np.array(customer, dtype=object)

    def base_scores(fit_idx, apply_idx):
        vc, vw = char(), word()
        Xc, Xw = vc.fit_transform(text[fit_idx]), vw.fit_transform(text[fit_idx])
        svm = OneVsRestClassifier(LinearSVC(C=0.5), n_jobs=-1).fit(Xc, Y[fit_idx])
        lr = OneVsRestClassifier(LogisticRegression(C=4.0, max_iter=3000), n_jobs=-1).fit(Xw, Y[fit_idx])
        return np.hstack([svm.decision_function(vc.transform(text[apply_idx])), lr.predict_proba(vw.transform(text[apply_idx]))])

    t0 = time.time()
    S_tr = np.zeros((len(tr), 2 * m))
    for a, b in KFold(5, shuffle=True, random_state=0).split(tr):
        S_tr[b] = base_scores(tr[a], tr[b])
    S_te = base_scores(tr, te)
    L = np.log(np.clip(P, 1e-6, 1))
    stack = OneVsRestClassifier(LogisticRegression(C=1.0, max_iter=3000), n_jobs=-1).fit(np.hstack([S_tr, L[tr]]), Y[tr])
    stack_pred = dz.at_least_one(stack.predict_proba(np.hstack([S_te, L[te]])))
    rows.append({"id": f"typed_llm_stacked_{tag}", "family": "Hybrid", "summary": f"Char-SVM + word-LR scores + {model} typed probabilities, stacked logistic regression",
                 **scores(stack_pred), "seconds": round(time.time() - t0, 1)})
    base_only = OneVsRestClassifier(LogisticRegression(C=1.0, max_iter=3000), n_jobs=-1).fit(S_tr, Y[tr])
    rows.append({"id": "svm_lr_stacked", "family": "Supervised ML", "summary": "Char-SVM + word-LR scores, stacked (no LLM) - ablation",
                 **scores(dz.at_least_one(base_only.predict_proba(S_te))), "seconds": None})

    # 3) student (Nimble recipe): small fast model trained on the LLM's soft answers for ALL calls' words (no gold labels used)
    t0 = time.time()
    student_target = P[:, :m]
    student_y = student_target.argmax(1)
    vec = make_union(char(), word())
    Xs = vec.fit_transform(text)
    student = LogisticRegression(C=4.0, max_iter=3000).fit(Xs[tr], student_y[tr], sample_weight=student_target[tr].max(1))
    prob_s = np.zeros((len(te), m))
    prob_s[:, student.classes_] = student.predict_proba(Xs[te])
    rows.append({"id": f"typed_student_{tag}", "family": "Distilled", "summary": f"TF-IDF logistic student trained on {model} typed answers (Jan-Feb); runs in ms on CPU",
                 **scores(decode(prob_s, best_t)), "seconds": round(time.time() - t0, 1)})

    issue_report["detector_benchmark"] = sorted([r for r in issue_report["detector_benchmark"] if r["id"] not in {x["id"] for x in rows}] + rows,
                                                key=lambda r: -(r["macro_f1"] if r["macro_f1"] is not None else -1))
    write_json(OUT / "issue_discovery.json", issue_report)

    # 4) resolution: P(yes) as a score of the observed outcome (March)
    y = np.array([issue_rows[c]["resolved"] for c in ids], dtype=int)
    p_yes = np.array([res_probs[c][0] for c in ids])
    res_row = {"id": f"typed_llm_judge_{tag}", "family": "Typed LLM", "summary": f"{model}: one-step yes/no on the full transcript, P(resolved) from token probabilities",
               "auc": round(float(roc_auc_score(y[te], p_yes[te])), 4), "pr_auc": round(float(average_precision_score(y[te], p_yes[te])), 4),
               "brier": None, "seconds": llm_seconds,
               "note": "reads the whole call incl. the ending; text models see only the first 75% of agent turns"}
    path = OUT / "behavior_discovery.json"
    if path.exists():
        rep = json.loads(path.read_text(encoding="utf-8"))
        rep["outcome_text_benchmark"] = sorted([r for r in rep["outcome_text_benchmark"] if r["id"] != res_row["id"]] + [res_row],
                                               key=lambda r: -(r["auc"] if r.get("auc") is not None else -1))
        write_json(path, rep)

    report = {"model": model, "issue_threshold": best_t, "issue_rows": rows, "resolution": res_row,
              "typed_none_share": round(float((P.argmax(1) == m).mean()), 4)}
    write_json(OUT / f"typed_report_{tag}.json", report)
    print(json.dumps(report, indent=2))


def step_causal(args) -> None:
    """Causal ML for behaviors: DML effects (Jan-Feb discovery, March replication), DR-learner per-call uplift,
    and off-policy evaluation of recommendation policies on March ("does the coach say the right thing?")."""
    import joblib
    import numpy as np
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer

    from app.services.sps import causal as cz
    from app.services.sps import discovery as dz
    from app.services.sps.llm_labeler import PROMPT_VERSION

    started = time.time()
    suffix = "" if args.label == "observed" else f"_{args.label}"
    report = json.loads((OUT / f"behavior_discovery{suffix}.json").read_text(encoding="utf-8"))
    names = json.loads((OUT / "names.json").read_text(encoding="utf-8")) if (OUT / "names.json").exists() else {}
    bnames = names.get("behaviors", {}).get(args.label, {})
    types = {t["type_id"]: t for t in report["behavior_types"]}
    K = len(types)
    name = {j: bnames.get(str(j), {}).get("name") or types[j]["auto_name"] for j in types}
    actionable = np.array([bnames.get(str(j), {}).get("actionable", True) for j in range(K)])

    issue_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_issues.jsonl")}
    ctrl_rows = {r["call_id"]: r for r in read_jsonl(OUT / "calls_labeled.jsonl")}
    beh_rows = {r["call_id"]: r for r in read_jsonl(OUT / f"calls_behaviors{suffix}.jsonl")}
    calls = sorted((c for c in read_jsonl(INPUT) if c["call_id"] in issue_rows and c["call_id"] in ctrl_rows and c["call_id"] in beh_rows),
                   key=lambda c: c["call_id"])
    ids = [c["call_id"] for c in calls]
    n = len(ids)
    is_tr = np.array([(c.get("timestamp_start") or "") < analysis.DISCOVERY_END for c in calls])
    tr, te = np.flatnonzero(is_tr), np.flatnonzero(~is_tr)

    if args.label == "llm":
        llm = {r["call_id"]: r["label"] for r in read_jsonl(OUT / "llm_labels.jsonl") if r.get("label") and r.get("prompt_version") == PROMPT_VERSION}
        y = np.array([llm[c]["in_call_status"] == "resolved" and issue_rows[c]["no_same_issue_callback_7d"] for c in ids], dtype=float)
    else:
        y = np.array([issue_rows[c]["resolved"] for c in ids], dtype=float)

    T = np.zeros((n, K))
    for i, c in enumerate(ids):
        for j in beh_rows[c]["behavior_turns"]:
            T[i, int(j)] = 1
    issue_ids = sorted(int(i["issue_id"]) for i in json.loads((OUT / "issue_discovery.json").read_text(encoding="utf-8"))["issues"])
    col = {iid: j for j, iid in enumerate(issue_ids)}
    I = np.zeros((n, len(issue_ids)))
    for i, c in enumerate(ids):
        for k in issue_rows[c]["issues"]:
            I[i, col[int(k)]] = 1
    months = sorted({ctrl_rows[c]["month"] for c in ids})
    C = np.array([[math.log1p(ctrl_rows[c]["turn_count"]), min(ctrl_rows[c]["prior_contacts_30d"], 5), ctrl_rows[c]["agent_word_share"]]
                  + [float(ctrl_rows[c]["month"] == mo) for mo in months] for c in ids])
    agents = np.array([ctrl_rows[c]["agent_id"] for c in ids])
    # The customer's opening (first two customer turns) - said before the agent's behaviors, so not affected by them.
    opening = [" ".join([t["text"] for t in _turns(c) if t["speaker"] == "Customer"][:2]) for c in calls]
    tfidf = TfidfVectorizer(token_pattern=dz.TOKEN, ngram_range=(1, 2), min_df=5, max_features=40000, sublinear_tf=True).fit([opening[i] for i in tr])
    svd = TruncatedSVD(50, random_state=0).fit(tfidf.transform([opening[i] for i in tr]))
    Z = svd.transform(tfidf.transform(opening))
    V = np.hstack([I, C[:, 1:2], Z])  # known when the agent decides: issue mix, prior contacts, the customer's opening
    log = lambda msg: print(msg, flush=True)  # noqa: E731
    log(f"label={args.label} calls={n} behaviors={K} actionable={int(actionable.sum())} resolved={y.mean():.3f}")

    def period(idx, seed):
        effects, Psi = [], np.zeros((len(idx), K))
        for j in range(K):
            X = np.hstack([I[idx], C[idx], Z[idx], np.delete(T[idx], j, axis=1)])
            m_hat, e_hat, mu1, mu0 = cz.crossfit_nuisances(X, T[idx, j], y[idx], agents[idx], seed=seed)
            effects.append(cz.dml_effect(T[idx, j], y[idx], m_hat, e_hat, agents[idx]))
            Psi[:, j] = cz.dr_pseudo_outcome(T[idx, j], y[idx], e_hat, mu1, mu0)
            if (j + 1) % 10 == 0:
                log(f"  {j + 1}/{K} behaviors ({time.time() - started:.0f}s)")
        return effects, Psi

    log("Discovery (Jan-Feb): DML + DR scores")
    eff_d, Psi_tr = period(tr, 0)
    log("Replication (March): DML + DR scores")
    eff_r, Psi_te = period(te, 1)

    behaviors = []
    for j in range(K):
        behaviors.append({"type_id": j, "name": name[j], "actionable": bool(actionable[j]), "discovery": eff_d[j], "replication": eff_r[j],
                          "verdict": cz.verdict(eff_d[j], eff_r[j])})

    # DR-learner: per-call uplift for actionable behaviors, trained on Jan-Feb, applied to March.
    act = np.flatnonzero(actionable)
    cate_models = {int(j): cz.fit_cate(V[tr], Psi_tr[:, j], seed=j) for j in act}
    cate_te = np.column_stack([cate_models[int(j)].predict(V[te]) for j in act])
    cate_tr_in = np.column_stack([cate_models[int(j)].predict(V[tr]) for j in act])

    # Policies (one recommended behavior per call), scored on March DR scores (nuisances fit on March only).
    Psi_act = Psi_te[:, act]
    pol = {}
    pol["causal_per_call_uplift"] = cate_te.argmax(1)
    best_overall = int(np.argmax([eff_d[j]["effect"] for j in act]))
    pol["best_single_behavior_dml"] = np.full(len(te), best_overall)
    pos = {int(j): k for k, j in enumerate(act)}
    mixes = {tuple(sorted(int(i) for i in mx["issues"])): mx for mx in report["issue_mixes"]}
    overall_or = sorted((e for e in report["overall_effects"] if e["verdict"] == "supported_positive" and int(e["type_id"]) in pos),
                        key=lambda e: -e["discovery"]["odds_ratio"])
    fallback = pos[int(overall_or[0]["type_id"])] if overall_or else best_overall
    lookup = []
    for i in te:
        ranked = sorted(issue_rows[ids[i]]["issues"].items(), key=lambda kv: -kv[1])
        keys = [int(k) for k, _ in ranked]
        mix = next((mixes[tuple(sorted((keys[a], keys[b])))] for a in range(len(keys)) for b in range(a + 1, len(keys))
                    if tuple(sorted((keys[a], keys[b]))) in mixes), None) or next((mixes[(k,)] for k in keys if (k,) in mixes), None)
        rec = [int(r["type_id"]) for r in (mix["recommended"] if mix else []) if int(r["type_id"]) in pos]
        lookup.append(pos[rec[0]] if rec else fallback)
    pol["current_coach_mix_lookup"] = np.array(lookup)
    evaluation = {k: cz.policy_value(Psi_act, v, agents[te]) for k, v in pol.items()}
    rng = np.random.default_rng(0)
    evaluation["random_actionable_behavior"] = cz.policy_value(Psi_act, rng.integers(0, len(act), len(te)), agents[te])
    # How much of the gain is still available: calls where the agent did NOT already do the recommended behavior.
    not_done = {k: round(float(1 - T[te][np.arange(len(te)), act[v]].mean()), 4) for k, v in pol.items()}
    for k in not_done:
        evaluation[k]["share_of_calls_agent_had_not_done_it"] = not_done[k]
    rank_corr = float(np.corrcoef(cate_tr_in.mean(0), [eff_d[j]["effect"] for j in act])[0, 1])

    log("Placebo check (behaviors shuffled within agent)...")
    placebo = cz.placebo_check(np.hstack([I[tr], C[tr], Z[tr]]), T[tr][:, act[:6]], y[tr], agents[tr])

    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "label": args.label,
        "outcome": report.get("outcome"),
        "method": {
            "effects": "double machine learning, partially linear, 5-fold agent-grouped cross-fitting, gradient-boosted nuisances; "
                       "confounders: issue mix, log turns, prior contacts, agent talk share, month, customer's opening words (LSA 50), "
                       "the other behaviors, out-of-fold agent tendencies; effect = risk difference (share of calls resolved)",
            "uplift": "DR-learner: doubly robust scores regressed on what is known when the agent decides (issue mix, prior contacts, customer's opening)",
            "policy_evaluation": "mean March DR score of the recommended behavior = estimated gain in resolution rate from doing it vs not; agent-clustered bootstrap CI",
        },
        "behaviors": sorted(behaviors, key=lambda b: -b["discovery"]["effect"]),
        "policy_evaluation_march": evaluation,
        "best_single_behavior": name[int(act[best_overall])],
        "placebo": placebo,
        "uplift_vs_dml_rank_correlation": round(rank_corr, 3),
        "runtime_seconds": round(time.time() - started, 1),
    }
    write_json(OUT / f"causal_report{suffix}.json", out)
    joblib.dump({"tfidf": tfidf, "svd": svd, "issue_ids": issue_ids, "actionable": [int(j) for j in act], "cate_models": cate_models,
                 "v_layout": "issue indicators | min(prior_contacts_30d, 5) | LSA(50) of the customer's first two turns"},
                OUT / "models" / f"causal_{args.label}.joblib")

    log("\nDML effects (risk difference in resolution rate, Jan-Feb -> March):")
    for b in out["behaviors"]:
        if b["verdict"] != "no_reliable_effect":
            d, r = b["discovery"], b["replication"]
            log(f"  {b['verdict']:20s} {b['name'][:44]:44s} {d['effect']:+.3f} {d['ci']} -> {r['effect']:+.3f} {r['ci']}{'' if b['actionable'] else '  [not actionable]'}")
    log("\nPolicy evaluation on March (gain in resolution rate if the agent does the recommended behavior):")
    for k, v in sorted(evaluation.items(), key=lambda kv: -kv[1]["gain"]):
        log(f"  {k:32s} {v['gain']:+.4f} {v['ci']}  (agent had not done it on {v.get('share_of_calls_agent_had_not_done_it', '-')} of calls)")
    log(f"Placebo: {placebo}")
    log(f"Wrote {OUT / f'causal_report{suffix}.json'} in {out['runtime_seconds']}s")


def step_derail(args) -> None:
    """Turn-by-turn resolution risk for every call (Loan Investigator page). Needs the behaviors, causal and name steps."""
    from app.services.sps import derail

    derail.run(OUT, INPUT, label=args.label, log=lambda m: print(m, flush=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    sub.add_parser("label")
    p = sub.add_parser("llm")
    p.add_argument("--backend", choices=("openai", "local"), default="openai")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--workers", type=int, default=1, help="concurrent requests (use ~16 for vLLM on the GPU)")
    p = sub.add_parser("approaches")
    p.add_argument("--no-embeddings", action="store_true")
    p = sub.add_parser("analyze")
    p.add_argument("--target", choices=("resolved", "fcr_7d"), default="resolved")
    p.add_argument("--boot", type=int, default=100)
    p.add_argument("--apply-llm", action="store_true", help="Use LLM in-call labels (and distill to unlabeled calls). Check reported agreement first.")
    p = sub.add_parser("issues")
    p.add_argument("--approaches", default="", help="comma list, default all")
    p.add_argument("--k", default="", help="comma list of issue counts, default 12,16,20,25,30")
    p.add_argument("--no-embeddings", action="store_true")
    p = sub.add_parser("behaviors")
    p.add_argument("--approaches", default="", help="comma list, default all")
    p.add_argument("--k", default="", help="comma list of behavior-type counts, default 20,30,40,60")
    p.add_argument("--sample", type=int, default=50000, help="unique Jan-Feb sentences used to fit the grouping")
    p.add_argument("--boot", type=int, default=100)
    p.add_argument("--min-mix", type=int, default=100, help="minimum calls for an issue mix to be reported")
    p.add_argument("--no-embeddings", action="store_true")
    p.add_argument("--label", choices=("observed", "llm"), default="observed", help="outcome: observed (SPS summary + no same-issue callback) or llm (GPU judge in-call status + no same-issue callback)")
    p = sub.add_parser("name")
    p.add_argument("--labels", default="observed,llm", help="behavior reports to name")
    p.add_argument("--workers", type=int, default=16)
    p = sub.add_parser("llm-approaches")
    p.add_argument("--k", type=int, default=3, help="SVM candidates handed to the LLM")
    p.add_argument("--workers", type=int, default=24)
    p = sub.add_parser("typed")
    p.add_argument("--workers", type=int, default=24)
    p = sub.add_parser("causal")
    p.add_argument("--label", choices=("observed", "llm"), default="llm")
    p = sub.add_parser("coach")
    p.add_argument("--label", choices=("observed", "llm"), default="llm")
    p = sub.add_parser("derail", help="turn-by-turn resolution risk: where each call went wrong, and why")
    p.add_argument("--label", choices=("observed", "llm"), default="llm")
    args = parser.parse_args()
    {"label": step_label, "llm": step_llm, "approaches": step_approaches, "analyze": step_analyze, "issues": step_issues,
     "behaviors": step_behaviors, "name": step_name, "coach": step_coach, "llm-approaches": step_llm_approaches, "typed": step_typed, "causal": step_causal,
     "derail": step_derail}[args.step](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
