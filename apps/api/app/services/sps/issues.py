"""SPS issue taxonomy (Phase 2).

Derived from TF-IDF/k-means clusters of 10K real "Reason for the call" summaries
(Jan-Mar 2026). Rules are ordered: the first match wins, so specific issues
(foreclosure, payoff, escrow) come before generic payment language.
"""
from __future__ import annotations

import re

ISSUES: list[tuple[str, str, str]] = [
    ("foreclosure_legal", "Foreclosure / legal", r"foreclos|sheriff|short sale|attorney|legal action|bankrupt|litigation"),
    ("loss_mitigation", "Assistance / modification / hardship", r"assistance|modif|forbearance|hardship|repayment plan|loss mitigation|workout|deferral|financial difficult|reinstat"),
    ("payoff", "Payoff quote / refinance / sale", r"payoff|pay off|pay-off|refinanc|selling (?:the|their|his|her) (?:house|home|property)"),
    ("servicing_transfer", "Servicing transfer to SPS", r"transferred to (?:sps|select portfolio)|servicing transfer|new servicer|loan (?:was|has been) transferred|transfer of servicing|welcome letter|previous servicer|prior servicer"),
    ("online_access", "Online account / password", r"password|log ?in|logging|online account|website|portal|access (?:their|his|her|the|my)? ?(?:online )?account|username|mobile app"),
    ("escrow", "Escrow / shortage / analysis", r"escrow|shortage"),
    ("insurance", "Homeowner insurance", r"insurance|policy|coverage|claim|hazard|flood"),
    ("property_tax", "Property tax", r"property tax|tax bill|county tax|taxes"),
    ("tax_forms", "1098 / tax forms", r"1098|tax form|tax document|\bform\b|year[- ]end statement"),
    ("autopay", "Autopay setup / issue", r"automatic payment|auto ?pay|automatic draft|recurring|\bach\b|automatic withdrawal"),
    ("late_fee_delinquency", "Late fee / past due", r"late fee|late charge|past due|delinquen|default|missed payment|late payment|behind on"),
    ("payment_change", "Payment amount increased / changed", r"increase|went up|higher payment|payment change|new payment amount"),
    ("principal_balance", "Principal / balance / extra payments", r"principal|balance|curtailment|extra payment|additional payment"),
    ("payment_confirmation", "Confirm payment received / posted", r"confirm|receipt|received|processed|posted|pending|reflect"),
    ("documents_status", "Status of submitted documents / request", r"status|submitted|documents?|paperwork|application"),
    ("make_payment", "Make a payment", r"make (?:a |the |their |his |her )?(?:partial )?(?:mortgage )?payment|pay (?:the |their |his |her )?mortgage|called to pay|payment over the phone|partial payment|schedule (?:a )?payment"),
    ("payment_inquiry", "Payment due date / amount inquiry", r"due date|amount due|upcoming|next payment|monthly payment|payment amount|mortgage payment|payments?"),
    ("account_update", "Update contact / account information", r"update (?:the |their |his |her )?(?:mailing )?(?:address|phone|email|name|contact)|change (?:of )?(?:address|name)|mailing address|authoriz\w* (?:a )?third party"),
    ("letter_statement", "Letter / statement clarification", r"letter|statement|notice|mail"),
]
ISSUE_LABELS = {key: label for key, label, _ in ISSUES} | {"other": "Other"}
_COMPILED = [(key, re.compile(pattern, re.IGNORECASE)) for key, _, pattern in ISSUES]


def classify_reason(text: str | None) -> str:
    if not text or text.strip().lower() in {"na", "n/a", "none"}:
        return "other"
    for key, pattern in _COMPILED:
        if pattern.search(text):
            return key
    return "other"
