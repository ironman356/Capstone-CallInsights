"""Prepare the SPS resolution-study sample for the pipeline (Phase 1).

Input: raw rows from tools/export_sps_study.ps1 (sampled calls + loan-context calls).
Output: masked, pseudonymized pipeline JSONL. Each sampled call carries its SPS summary
fields and its loan's contact history (prior contacts, follow-up contacts within the
outcome window), which later phases turn into resolution labels.

Privacy: loan numbers and agent usernames become salted SHA-256 pseudonyms; transcripts and
summaries pass through regex masking. Regex masking does not catch spoken names. Treat the
output as confidential and keep it inside data_sps/.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from app.services.rank1.pipeline import _extract_turns

SUMMARY_FIELDS = {
    "Reason for the call": "reason",
    "Actions taken by the Agent": "actions",
    "Solutions offered by the Agent": "solutions",
    "Customer issues not yet addressed": "not_addressed",
}
EMPTY_VALUES = {"", "na", "n/a", "none", "null", "nothing", "none.", "na."}

_MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),
    (re.compile(r"(?:\+?1[\s.-]?)?\(?\b\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b"), "[PHONE]"),
    (
        re.compile(
            r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Z][a-z]+\s+){1,3}"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Court|Ct|Boulevard|Blvd|Way|Circle|Cir|Place|Pl|Trail|Parkway|Pkwy|Highway|Hwy)\b\.?"
        ),
        "[ADDRESS]",
    ),
    # Account, loan, card and routing numbers. Amounts like $1,234.56 have separators and survive.
    (re.compile(r"(?<![$\d,.])\d(?:[\s-]?\d){4,}(?![\d,.]*\d)"), "[NUM]"),
    # "Last four" of SSN/account/routing. Keeps years (1900-2099) and dollar amounts.
    (re.compile(r"(?<![$\d,.])\b(?!(?:19|20)\d\d\b)\d{4}\b(?![,.]?\d)(?!\s*dollars)", re.IGNORECASE), "[NUM]"),
    # ASR often spells digits out ("one two three four five").
    (
        re.compile(
            r"\b(?:(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)[\s,-]+){4,}"
            r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b",
            re.IGNORECASE,
        ),
        "[NUM]",
    ),
]


def mask_text(text: str | None) -> str:
    if not text:
        return ""
    for pattern, token in _MASKS:
        text = pattern.sub(token, text)
    return text


def pseudonym(prefix: str, value: object, salt: str) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    digest = hashlib.sha256(f"{salt}:{prefix}:{str(value).strip().lower()}".encode("utf-8")).hexdigest()
    return f"{prefix}-{digest[:12]}"


def parse_summary(raw: str | None) -> dict:
    """SPS summaries are JSON with four fixed questions; ~23% are {"No Summary Available": ...}."""
    result = {"available": False, "reason": "", "actions": "", "solutions": "", "not_addressed": "", "all_addressed": None}
    if not raw:
        return result
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return result
    if not isinstance(data, dict) or not any(key in data for key in SUMMARY_FIELDS):
        return result
    result["available"] = True
    for source_key, field in SUMMARY_FIELDS.items():
        value = data.get(source_key)
        if isinstance(value, list):
            value = "; ".join(str(item) for item in value)
        result[field] = mask_text(str(value).strip()) if value is not None else ""
    result["all_addressed"] = result["not_addressed"].strip().lower() in EMPTY_VALUES
    return result


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


@dataclass
class Contact:
    """One customer contact: calls on the same loan within merge_minutes are transfer legs."""

    loan: str
    start: datetime
    end: datetime
    log_ids: list
    reasons: list[str]


def build_contacts(rows: Iterable[dict], merge_minutes: int) -> dict[str, list[Contact]]:
    by_loan: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row.get("_loan") and row.get("_dt"):
            by_loan[row["_loan"]].append(row)
    contacts: dict[str, list[Contact]] = {}
    gap = timedelta(minutes=merge_minutes)
    for loan, loan_rows in by_loan.items():
        loan_rows.sort(key=lambda item: (item["_dt"], item.get("transcription_log_id") or 0))
        merged: list[Contact] = []
        for row in loan_rows:
            if merged and row["_dt"] - merged[-1].end <= gap:
                merged[-1].end = row["_dt"]
                merged[-1].log_ids.append(row.get("transcription_log_id"))
                merged[-1].reasons.append(row["_summary"]["reason"])
            else:
                merged.append(Contact(loan, row["_dt"], row["_dt"], [row.get("transcription_log_id")], [row["_summary"]["reason"]]))
        contacts[loan] = merged
    return contacts


def contact_history(row: dict, contacts: list[Contact], *, data_end: datetime | None, outcome_days: int, context_days: int) -> dict:
    """Prior-contact load and follow-up contacts for one sampled call."""
    log_id = row.get("transcription_log_id")
    index = next(i for i, contact in enumerate(contacts) if log_id in contact.log_ids)
    own = contacts[index]
    window = timedelta(days=outcome_days)
    followups = []
    for later in contacts[index + 1 :]:
        gap = later.start - own.end
        if gap > timedelta(days=context_days):
            break
        followups.append(
            {
                "gap_hours": round(gap.total_seconds() / 3600, 2),
                "within_outcome_window": gap <= window,
                "reasons": [reason for reason in later.reasons if reason],
            }
        )
    prior = [c for c in contacts[:index] if own.start - c.start <= timedelta(days=context_days)]
    return {
        "contact_legs": len(own.log_ids),
        "leg_index": own.log_ids.index(log_id) + 1,
        "prior_contacts_30d": len(prior),
        "days_since_prior_contact": round((own.start - prior[-1].end).total_seconds() / 86400, 2) if prior else None,
        "followup_window_days": outcome_days,
        "followup_window_complete": bool(data_end and data_end - own.end >= window),
        "followups": followups,
        "any_contact_within_window": any(item["within_outcome_window"] for item in followups),
    }


def _order_key(seed: str, log_id: object) -> str:
    return hashlib.sha256(f"{seed}:{log_id}".encode("utf-8")).hexdigest()


def prepare_study(
    raw_rows: Iterable[dict],
    *,
    salt: str,
    seed: str = "ci-study-v1",
    target: int = 10_000,
    min_turns: int = 6,
    merge_minutes: int = 15,
    outcome_days: int = 7,
    context_days: int = 30,
) -> tuple[list[dict], dict]:
    rows = []
    for raw in raw_rows:
        row = dict(raw)
        row["_loan"] = pseudonym("L", row.get("loan_no"), salt)
        row["_dt"] = _parse_dt(row.get("created_date"))
        row["_summary"] = parse_summary(row.get("summary"))
        rows.append(row)

    data_end = max((d for d in (_parse_dt(r.get("data_end")) for r in rows) if d), default=None)
    contacts = build_contacts(rows, merge_minutes)

    drops: Counter[str] = Counter()
    candidates = []
    for row in rows:
        if not row.get("is_sample"):
            continue
        turns = [{"speaker": t.speaker, "text": mask_text(t.text)} for t in _extract_turns(row.get("transcript_text") or "")]
        if not row["_summary"]["available"]:
            drops["no_summary"] += 1
        elif len(turns) < min_turns:
            drops[f"under_{min_turns}_turns"] += 1
        elif not row["_loan"] or not row["_dt"]:
            drops["missing_loan_or_date"] += 1
        else:
            candidates.append((row, turns))

    candidates.sort(key=lambda item: _order_key(seed, item[0].get("transcription_log_id")))
    drops["over_target"] = max(0, len(candidates) - target)
    selected = candidates[:target]

    records = []
    for row, turns in selected:
        history = contact_history(row, contacts[row["_loan"]], data_end=data_end, outcome_days=outcome_days, context_days=context_days)
        records.append(
            {
                "call_id": f"SPS-{pseudonym('C', row.get('transcription_log_id'), salt)}",
                "timestamp_start": row.get("created_date"),
                "timestamp_end": None,
                "agent_id": pseudonym("A", row.get("created_by"), salt),
                "queue": None,
                "team": None,
                "metadata": {
                    "source": "SPS TranscriptionLog study sample",
                    "study_seed": seed,
                    "loan_id": row["_loan"],
                    "created_date": row.get("created_date"),
                    "sps_summary": row["_summary"],
                    "contact_history": history,
                },
                "transcript_text": "\n".join(f"{t['speaker']}: {t['text']}" for t in turns),
            }
        )
    records.sort(key=lambda r: r["timestamp_start"] or "")

    complete = [r for r in records if r["metadata"]["contact_history"]["followup_window_complete"]]
    manifest = {
        "raw_rows": len(rows),
        "raw_sampled": sum(1 for r in rows if r.get("is_sample")),
        "loan_context_rows": sum(1 for r in rows if not r.get("is_sample")),
        "selected_calls": len(records),
        "drops": dict(drops),
        "params": {"seed": seed, "target": target, "min_turns": min_turns, "merge_minutes": merge_minutes, "outcome_days": outcome_days, "context_days": context_days},
        "data_end": data_end.isoformat() if data_end else None,
        "date_range": [records[0]["timestamp_start"], records[-1]["timestamp_start"]] if records else None,
        "distinct_agents": len({r["agent_id"] for r in records if r["agent_id"]}),
        "distinct_loans": len({r["metadata"]["loan_id"] for r in records}),
        "summary_all_addressed_rate": _rate(r["metadata"]["sps_summary"]["all_addressed"] for r in records),
        "followup_window_complete_rate": _rate(r["metadata"]["contact_history"]["followup_window_complete"] for r in records),
        "any_contact_within_window_rate": _rate(r["metadata"]["contact_history"]["any_contact_within_window"] for r in complete),
        "multi_leg_contact_rate": _rate(r["metadata"]["contact_history"]["contact_legs"] > 1 for r in records),
        "repeat_caller_rate": _rate(r["metadata"]["contact_history"]["prior_contacts_30d"] > 0 for r in records),
        "median_turns": _median([r["transcript_text"].count("\n") + 1 for r in records]),
        "calls_by_month": dict(sorted(Counter((r["timestamp_start"] or "")[:7] for r in records).items())),
    }
    return records, manifest


def _rate(values: Iterable[bool]) -> float | None:
    values = list(values)
    return round(sum(1 for v in values if v) / len(values), 4) if values else None


def _median(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
