"""Feed the existing dashboards with the real SPS study instead of the demo keyword pipeline.

When data_sps/study/ holds the finished study (scripts/run_sps_study.py), every call record the dashboards read
is built from it:

- issue      = the data-discovered issue mix (12 issues; names from names.json), strongest issue first
- behaviors  = the 30 data-discovered agent behavior types found in the call (LLM label set, as on the poster)
- outcome    = resolved when the GPU LLM judge says resolved in-call AND no same-issue callback within 7 days;
               otherwise escalated / callback requested / follow-up needed / unresolved
- turns      = the transcript after strong masking (names, spelled names, dates of birth, numbers, addresses)

Everything stays on the SPS laptop: inputs are under data_sps/ and outputs go to data_sps/processed|outputs.
"""

from __future__ import annotations

import json
from pathlib import Path

from .masking import load_or_build_masker

LABEL = "llm"


def study_dir(data_dir: Path) -> Path:
    return data_dir / "study"


def is_available(data_dir: Path) -> bool:
    s = study_dir(data_dir)
    return all((s / f).exists() for f in ("calls_final.jsonl", "calls_issues.jsonl", f"calls_behaviors_{LABEL}.jsonl",
                                          "llm_labels.jsonl", "names.json", "issue_discovery.json"))


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def _turns(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        speaker, _, said = line.partition(":")
        if speaker.strip() in {"Agent", "Customer"} and said.strip():
            out.append({"speaker": speaker.strip(), "text": said.strip()})
    return out


def issue_names(data_dir: Path) -> dict[int, str]:
    """Discovered issue id -> display name. Two clusters can get the same LLM name; the second keeps its keywords."""
    s = study_dir(data_dir)
    names = json.loads((s / "names.json").read_text(encoding="utf-8")).get("issues", {})
    report = json.loads((s / "issue_discovery.json").read_text(encoding="utf-8"))
    out: dict[int, str] = {}
    seen: set[str] = set()
    for it in report["issues"]:
        iid = int(it["issue_id"])
        name = (names.get(str(iid), {}) or {}).get("name") or it["auto_name"]
        if name in seen:
            first = it["auto_name"].split(" / ")[0]
            name = f"{name} ({first})"
        seen.add(name)
        out[iid] = name
    return out


def behavior_names(data_dir: Path) -> dict[int, str]:
    s = study_dir(data_dir)
    names = json.loads((s / "names.json").read_text(encoding="utf-8")).get("behaviors", {}).get(LABEL, {})
    report = json.loads((s / f"behavior_discovery_{LABEL}.json").read_text(encoding="utf-8"))
    return {int(t["type_id"]): (names.get(str(t["type_id"]), {}) or {}).get("name") or t["auto_name"] for t in report["behavior_types"]}


def outcome_for(llm_status: str | None, same_issue_callback: bool, transferred: bool) -> str:
    resolved = llm_status == "resolved" and not same_issue_callback
    if resolved:
        return "resolved"
    if transferred or llm_status == "escalated":
        return "escalated"
    if same_issue_callback:
        return "callback requested"
    if llm_status == "partially_resolved":
        return "follow-up needed"
    return "unresolved"


def load_masker(data_dir: Path, raw_path: Path):
    return load_or_build_masker(data_dir / "_private",
                                lambda: (json.loads(l)["transcript_text"] for l in raw_path.open(encoding="utf-8") if l.strip()))


def build_calls(data_dir: Path, score_sentiment, Turn) -> list[dict]:
    """Rank1-compatible call records for every analysed study call (masked)."""
    s = study_dir(data_dir)
    raw_path = data_dir / "raw" / "transcripts" / "sps_study.jsonl"
    masker = load_masker(data_dir, raw_path)
    inames = issue_names(data_dir)
    bnames = behavior_names(data_dir)
    issues = {r["call_id"]: r for r in _jsonl(s / "calls_issues.jsonl")}
    ctrl = {r["call_id"]: r for r in _jsonl(s / "calls_final.jsonl")}
    llm = {r["call_id"]: r["label"] for r in _jsonl(s / "llm_labels.jsonl") if r.get("label")}
    beh = {r["call_id"]: r["behavior_turns"] for r in _jsonl(s / f"calls_behaviors_{LABEL}.jsonl")}

    calls: list[dict] = []
    for raw in _jsonl(raw_path):
        cid = raw["call_id"]
        if cid not in issues or cid not in ctrl:
            continue
        row, irow, meta = ctrl[cid], issues[cid], raw.get("metadata", {})
        turns = [{"speaker": t["speaker"], "text": masker.mask(t["text"])} for t in _turns(raw.get("transcript_text", ""))]
        mix = sorted(((int(k), float(v)) for k, v in (irow.get("issues") or {}).items()), key=lambda kv: -kv[1])
        issue_list = [inames.get(i, f"issue {i}") for i, _ in mix] or ["Other"]
        btypes = sorted(((int(k), min(v)) for k, v in (beh.get(cid) or {}).items() if v), key=lambda kv: kv[1])
        behaviors = [bnames.get(j, f"behavior {j}") for j, _ in btypes]
        status = (llm.get(cid) or {}).get("in_call_status")
        same = bool(irow.get("same_issue_callback_7d"))
        outcome = outcome_for(status, same, bool(row.get("transferred_onward")))
        summary_meta = meta.get("sps_summary", {}) or {}
        reason = masker.mask(summary_meta.get("reason") or "")
        not_addressed = masker.mask(summary_meta.get("not_addressed") or "")
        history = dict(meta.get("contact_history", {}) or {})
        history["followups"] = [{**f, "reasons": [masker.mask(x) for x in f.get("reasons", [])]} for f in history.get("followups", [])]
        sentiments = score_sentiment([Turn(**t) for t in turns])
        segments = [{
            "segment_id": f"{cid}-SEG-{n:02d}", "call_id": cid, "order": n, "issue": name, "text": "",
            "turn_count": len(turns), "probability": round(p, 3),
        } for n, (name, (_, p)) in enumerate(zip(issue_list, mix), start=1)]
        calls.append({
            "call_id": cid,
            "source_file": f"SPS TranscriptionLog {row.get('month', '')}",
            "timestamp_start": raw.get("timestamp_start"),
            "timestamp_end": raw.get("timestamp_end"),
            "agent_id": row.get("agent_id"),
            "queue": None,
            "team": None,
            "metadata": {
                "loan_id": meta.get("loan_id"), "month": row.get("month"), "split": "replication" if row.get("month", "") >= "2026-03" else "discovery",
                "sps_summary": {"reason": reason, "not_addressed": not_addressed, "all_addressed": summary_meta.get("all_addressed")},
                "contact_history": history, "llm_in_call_status": status, "same_issue_callback_7d": same,
            },
            "transcript_text": "",  # rebuilt from turns on demand (keeps the bundle half the size)
            "turns": turns,
            "turn_count": len(turns),
            "redaction_applied": True,
            "issue": issue_list[0],
            "issue_mix": issue_list,
            "issue_scores": {inames.get(i, str(i)): round(p, 3) for i, p in mix},
            "issue_signals": [],
            "outcome": outcome,
            "behaviors": behaviors,
            "behavior_turns": {bnames.get(j, str(j)): t for j, t in btypes},
            "sentiments": sentiments,
            "segments": segments,
            "customer_actions": [],
            "unaddressed_issues": [not_addressed] if not_addressed and not summary_meta.get("all_addressed") else [],
            "summary": reason or f"{issue_list[0]} call.",
            "first_contact_resolved": outcome == "resolved",
        })
    return calls


def transcript_text(call: dict) -> str:
    return call.get("transcript_text") or "\n".join(f"{t['speaker']}: {t['text']}" for t in call.get("turns", []))
