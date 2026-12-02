"""Resolution labels for SPS calls (Phase 3).

Three independent signals, then a combination:

1. Same-issue repeat contact (objective): any later contact on the same loan within the
   outcome window whose SPS "Reason for the call" maps to the same issue.
2. SPS summary "Customer issues not yet addressed" (in-call, produced by SPS's own LLM).
3. Transcript cues: onward transfer/escalation and the customer's closing language.

An LLM judgement (llm_labeler.py), when present, replaces signal 2/3's in-call verdict and
its own same-issue decision for follow-ups.

Primary analysis target: ``resolved`` = handled in-call AND no same-issue repeat contact
within 7 days AND not escalated (a first-contact-resolution style label).
"""
from __future__ import annotations

import re

from app.services.sps.issues import classify_reason

POSITIVE_CLOSE = re.compile(
    r"\b(that helps|that helped|that answers|makes sense|perfect|great|awesome|wonderful|appreciate|"
    r"thank you so much|thanks so much|you've been (?:very )?helpful|that's all i needed|got it|sounds good)\b",
    re.IGNORECASE,
)
NEGATIVE_CLOSE = re.compile(
    r"\b(still (?:don't|do not|not|haven't|confused)|doesn't make sense|does not make sense|ridiculous|"
    r"not happy|unacceptable|frustrat\w*|this is crazy|waste of time|nobody (?:can|will)|supervisor|manager|"
    r"file a complaint|complain\w*)\b",
    re.IGNORECASE,
)
ESCALATION = re.compile(
    r"\b(transfer you|transferring you|let me transfer|connect you (?:with|to)|supervisor|escalat\w*|"
    r"specialist will|another department)\b",
    re.IGNORECASE,
)
IN_CALL_STATUSES = ("resolved", "partially_resolved", "unresolved", "escalated")


def _turns(call: dict) -> list[dict]:
    turns = call.get("turns")
    if turns:
        return turns
    out = []
    for line in (call.get("transcript_text") or "").splitlines():
        speaker, _, text = line.partition(":")
        if speaker.strip() in {"Agent", "Customer"} and text.strip():
            out.append({"speaker": speaker.strip(), "text": text.strip()})
    return out


def compute_signals(call: dict) -> dict:
    meta = call.get("metadata", {})
    summary = meta.get("sps_summary", {})
    history = meta.get("contact_history", {})
    issue = classify_reason(summary.get("reason"))

    same_issue_repeat = False
    any_repeat = False
    first_repeat_hours = None
    for followup in history.get("followups", []):
        if not followup.get("within_outcome_window"):
            continue
        any_repeat = True
        if first_repeat_hours is None:
            first_repeat_hours = followup.get("gap_hours")
        follow_issues = {classify_reason(reason) for reason in followup.get("reasons", [])}
        if issue != "other" and issue in follow_issues:
            same_issue_repeat = True

    turns = _turns(call)
    customer_close = " ".join(t["text"] for t in [t for t in turns if t["speaker"] == "Customer"][-3:])
    agent_text = " ".join(t["text"] for t in turns if t["speaker"] == "Agent")
    close_positive = bool(POSITIVE_CLOSE.search(customer_close))
    close_negative = bool(NEGATIVE_CLOSE.search(customer_close))
    transferred_onward = history.get("leg_index", 1) < history.get("contact_legs", 1)
    escalation_cue = bool(ESCALATION.search(agent_text))

    return {
        "issue": issue,
        "summary_all_addressed": summary.get("all_addressed"),
        "same_issue_repeat_7d": same_issue_repeat,
        "any_repeat_7d": any_repeat,
        "first_repeat_hours": first_repeat_hours,
        "transferred_onward": transferred_onward,
        "escalation_cue": escalation_cue,
        "close_positive": close_positive,
        "close_negative": close_negative,
        "prior_contacts_30d": history.get("prior_contacts_30d", 0),
        "turn_count": len(turns),
        "window_complete": history.get("followup_window_complete", False),
    }


def heuristic_in_call(signals: dict) -> str:
    if signals["transferred_onward"]:
        return "escalated"
    if signals["summary_all_addressed"] and not signals["close_negative"]:
        return "resolved"
    if signals["close_negative"] and not signals["close_positive"]:
        return "unresolved"
    return "partially_resolved"


def combine(signals: dict, llm: dict | None = None) -> dict:
    """Final labels. ``llm`` is a validated llm_labeler result or None."""
    in_call = heuristic_in_call(signals)
    in_call_source = "heuristic"
    same_issue_repeat = signals["same_issue_repeat_7d"]
    if llm and llm.get("in_call_status") in IN_CALL_STATUSES:
        in_call = llm["in_call_status"]
        in_call_source = "llm"
        if signals["any_repeat_7d"] and isinstance(llm.get("followup_same_issue"), bool):
            same_issue_repeat = llm["followup_same_issue"]
    if signals["transferred_onward"]:
        in_call = "escalated"

    resolved = in_call == "resolved" and not same_issue_repeat
    if in_call == "escalated":
        outcome = "escalated"
    elif same_issue_repeat:
        outcome = "repeat_contact"
    elif in_call == "resolved":
        outcome = "resolved"
    elif in_call == "unresolved":
        outcome = "unresolved"
    else:
        outcome = "follow_up_needed"
    agree = None
    if signals["summary_all_addressed"] is not None:
        agree = (in_call == "resolved") == bool(signals["summary_all_addressed"])
    return {
        "outcome": outcome,
        "resolved": resolved,
        "fcr_7d": not same_issue_repeat,
        "in_call_status": in_call,
        "in_call_source": in_call_source,
        "same_issue_repeat_7d": same_issue_repeat,
        "summary_agrees": agree,
    }
