"""Agent behavior extraction for SPS calls (Phase 5).

Leakage guard: only agent turns in the first 75% of the call are read, and any turn with
outcome language ("you're all set", "glad I could help") is skipped. Closing pleasantries
happen *because* a call went well, so they must not count as behaviors that *cause* it.
The SPS summary is never used here (it is written after the outcome is known).
Every detected behavior keeps the turn numbers that triggered it (evidence).
"""
from __future__ import annotations

import re

BEHAVIORS: dict[str, tuple[str, str]] = {
    "empathy": ("Acknowledges feelings / apologizes", r"\b(i understand|i'm sorry|i am sorry|i apologi[sz]e|i can imagine|that must be|i know how (?:frustrating|stressful)|sorry (?:about|for) (?:that|the))\b"),
    "ownership": ("Takes ownership (I will / let me handle)", r"\b(i will (?:go ahead|make sure|take care|personally|get)|i'll (?:go ahead|make sure|take care|get that|personally)|let me (?:take care|handle|fix|get that))\b"),
    "explain_why": ("Explains why it happened", r"\b(the reason (?:is|why|for)|that's why|that is why|what happened (?:is|was)|this is (?:due|because)|because (?:the|your|we|of))\b"),
    "give_timeline": ("Gives a concrete timeline", r"\b(business days?|within \d+|\d+ to \d+ (?:days|weeks)|24 hours|48 hours|72 hours|by (?:monday|tuesday|wednesday|thursday|friday|tomorrow|the end of)|next (?:week|business day)|(?:seven|ten|five|three) (?:to \w+ )?(?:business )?days)\b"),
    "next_steps": ("States explicit next steps", r"\b(next step|what (?:will|is going to) happen|you (?:will|should|'ll) (?:receive|get|see)|once (?:we|you) (?:receive|get)|after that|the next thing)\b"),
    "verify_identity": ("Verifies identity / account", r"\b(verify|verification|confirm (?:your|the) (?:name|address|date of birth|phone|property|social|last four)|for security)\b"),
    "check_understanding": ("Checks understanding / invites questions", r"\b(does that make sense|is that clear|do you have any (?:other |more |further )?questions|any (?:other )?questions (?:about|on|for)|did that answer)\b"),
    "recap": ("Recaps what was done / agreed", r"\b(to recap|to summari[sz]e|just to (?:recap|confirm what)|so what we(?:'ve| have) done|let me (?:recap|summari[sz]e)|as a recap)\b"),
    "offer_options": ("Lays out options", r"\b(options? (?:is|are|would be|available)|you (?:can|could) either|another option|alternatively|you have (?:a few|two|three|several) options|one option)\b"),
    "proactive_offer": ("Proactively offers extra help", r"\b(would you like (?:me to|to)|i can also|do you want me to|i could also|i can go ahead and)\b"),
    "self_service_education": ("Teaches self-service (website/app/IVR)", r"\b(website|online|portal|mobile app|the app|automated (?:line|system|phone)|log in|login)\b"),
    "send_documentation": ("Sends / requests documentation", r"\b(send (?:you|it|that|out|over)|mail (?:you|it|out)|email (?:you|it|that)|fax|upload|in writing)\b"),
    "hold": ("Places customer on hold / wait", r"\b(on hold|place you on (?:a )?(?:brief )?hold|bear with me|one moment|give me (?:a|one) (?:moment|second|minute)|just a (?:moment|second|minute))\b"),
    "transfer": ("Transfers / escalates", r"\b(transfer (?:you|the call)|transferring|another department|specialist|supervisor|escalat\w*)\b"),
    "payment_action": ("Processes / schedules payment in-call", r"\b(process(?:ed)? (?:the|your|a|that) payment|schedul(?:e|ed) (?:the|your|a|that) payment|set up (?:the|a|your) payment|confirmation number|payment (?:has been|is) (?:scheduled|processed|submitted))\b"),
    "specific_amounts": ("Quotes specific amounts / dates", r"(\$\s?\d|\b(?:due|effective) (?:on|date)|\b(?:january|february|march|april|may|june|july|august|september|october|november|december) \d{1,2}\b)"),
    "account_notes": ("Documents the account", r"\b(note (?:the|your|on the) account|i(?:'ve| have) (?:noted|documented|added a note)|leave a note|add(?:ed)? (?:a )?notes?)\b"),
    "policy_limit": ("States a limit / can't do", r"\b(unfortunately|we (?:are|'re) (?:not able|unable)|i (?:am|'m) (?:not able|unable)|we (?:can't|cannot|can not)|i (?:can't|cannot|can not)|not (?:allowed|permitted)|per (?:our )?policy)\b"),
}
OUTCOME_LANGUAGE = re.compile(
    r"\b(you're all set|you are all set|glad (?:i|we) could help|anything else i can help|have a (?:great|good|wonderful|nice) (?:day|evening|weekend)|thank you for calling)\b",
    re.IGNORECASE,
)
_COMPILED = {key: re.compile(pattern, re.IGNORECASE) for key, (_, pattern) in BEHAVIORS.items()}
BEHAVIOR_LABELS = {key: label for key, (label, _) in BEHAVIORS.items()}


def eligible_agent_turns(turns: list[dict], fraction: float = 0.75) -> list[tuple[int, str]]:
    cutoff = max(1, int(len(turns) * fraction))
    return [
        (index + 1, turn["text"])
        for index, turn in enumerate(turns[:cutoff])
        if turn["speaker"] == "Agent" and not OUTCOME_LANGUAGE.search(turn["text"])
    ]


def extract_behaviors(turns: list[dict]) -> dict:
    eligible = eligible_agent_turns(turns)
    evidence: dict[str, list[int]] = {}
    for turn_no, text in eligible:
        for key, pattern in _COMPILED.items():
            if pattern.search(text):
                evidence.setdefault(key, []).append(turn_no)
    n_turns = max(1, len(turns))
    first_third = n_turns / 3
    agent_turns = [t for t in turns if t["speaker"] == "Agent"]
    agent_words = sum(len(t["text"].split()) for t in agent_turns)
    total_words = max(1, sum(len(t["text"].split()) for t in turns))
    return {
        "behaviors": sorted(evidence),
        "evidence_turns": evidence,
        "early": sorted(k for k, turns_ in evidence.items() if min(turns_) <= first_third),
        "agent_text": " ".join(text for _, text in eligible),
        "agent_word_share": round(agent_words / total_words, 3),
        "agent_questions": sum(text.count("?") for _, text in eligible),
    }
