"""Stronger masking for showing real SPS transcripts in the app.

`study.mask_text` (applied when the export is prepared) removes numbers, emails, phones and street addresses.
Spoken names survive it, so before any transcript is displayed this module also removes:

- names in introductions and greetings ("my name is ...", "am I speaking with ...", "Mr. ...", "thank you, ...");
- every other occurrence of a name learned from those introductions anywhere in the corpus (a name lexicon);
- names spelled out letter by letter ("S M I T H", "S as in Sam");
- dates of birth and full dates with a birth-year.

The lexicon itself is personal data, so it is stored under data_sps/_private/ (gitignored) and never served.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from .study import mask_text

NAME = "[NAME]"

_CAP = r"[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?"
_CAP_WORD = re.compile(rf"\b{_CAP}\b")
_FULL = rf"{_CAP}(?:\s+{_CAP}){{0,2}}"

# Phrases that introduce a person's name. Group 1 is the name.
_INTRO_PATTERNS = [
    re.compile(rf"\bmy name is\s+({_FULL})"),
    re.compile(rf"\b(?:[Tt]his is|[Ii]t's|[Ii]t is)\s+({_FULL})\s*(?:,|\.|speaking|calling|with|from|on|here|and)"),
    re.compile(rf"\b(?:speaking|talking)\s+(?:with|to)\s+({_FULL})"),
    re.compile(rf"\b(?:[Ii]s this|[Aa]m I speaking with|[Ii]s that)\s+({_FULL})"),
    re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+({_FULL})"),
    re.compile(rf"\bname (?:on the (?:account|loan|file) )?is\s+({_FULL})"),
    re.compile(rf"\b(?:first|last|middle) name is\s+({_FULL})"),
    re.compile(rf"\b(?:[Tt]hank you|[Tt]hanks|[Hh]i|[Hh]ello|[Hh]ey|[Bb]ye|[Oo]kay|[Aa]ll right),?\s+(?:Mr\.?\s+|Mrs\.?\s+|Ms\.?\s+)?({_CAP})\b(?=\s*[,.!?]|\s*$)"),
    re.compile(rf"\b(?:spouse|husband|wife|son|daughter|mother|father|brother|sister|co-?borrower)(?:'s name)?(?: is|,)\s+({_FULL})"),
]

# Capitalised words that the intro patterns catch but are not names.
_NOT_NAMES = {
    "select", "portfolio", "servicing", "sps", "mortgage", "loan", "bank", "customer", "service", "services", "agent",
    "the", "a", "an", "and", "or", "but", "so", "yes", "no", "yeah", "okay", "ok", "sure", "well", "thank", "thanks",
    "please", "sir", "ma'am", "madam", "hello", "hi", "hey", "good", "morning", "afternoon", "evening", "everyone",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
    "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today", "tomorrow",
    "god", "jesus", "america", "american", "english", "spanish", "espanol", "usa", "us", "united", "states",
    "chase", "wells", "fargo", "zillow", "google", "paypal", "venmo", "zelle", "western", "union", "moneygram",
    "fha", "va", "hud", "irs", "fema", "usps", "fedex", "ups", "escrow", "insurance", "allstate", "farmers", "geico",
    "progressive", "nationwide", "liberty", "mutual", "state", "farm", "travelers", "usaa", "citizens", "assurant",
    "how", "what", "who", "why", "when", "where", "which", "is", "are", "was", "this", "that", "it", "i", "you",
    "calling", "speaking", "here", "there", "all", "right", "just", "one", "moment", "hold", "again", "both",
    "online", "website", "portal", "payment", "payments", "account", "number", "home", "house", "property",
    "utah", "texas", "california", "florida", "new", "york", "salt", "lake", "city", "county", "north", "south",
}

_SPELLED = [
    # "S as in Sam, M as in Mary" (first, so the trailing word goes too)
    (re.compile(r"\b[A-Za-z][.,]?\s+(?:as|like)\s+in\s+[A-Za-z]+(?:[\s,.]+[A-Za-z][.,]?\s+(?:as|like)\s+in\s+[A-Za-z]+)*", re.IGNORECASE), "[SPELLED]"),
    # "S M I T H", "S-M-I-T-H", "S. M. I. T. H."
    (re.compile(r"\b(?:[A-Za-z][\s.\-,]{1,3}){3,}[A-Za-z]\b(?![a-z])"), "[SPELLED]"),
    (re.compile(r"\[SPELLED\](?:[\s.,]+\[SPELLED\])+"), "[SPELLED]"),
]

_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATES = [
    # Anything after "date of birth" / "born" / "DOB" up to the end of the date.
    (re.compile(rf"\b(?:date of birth|birth ?date|birthday|DOB|born(?: on| in)?)\b[^.?!]{{0,40}}?(?:{_MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19|20)\d\d|\d{{1,2}}[/-]\d{{1,2}}[/-](?:19|20)?\d\d|(?:19|20)\d\d)", re.IGNORECASE), "[DOB]"),
    # Full dates with a birth-like year (1920-2008).
    (re.compile(rf"\b{_MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19[2-9]\d|200[0-8])\b"), "[DATE]"),
    (re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-](?:19[2-9]\d|200[0-8])\b"), "[DATE]"),
]


def _name_tokens(name: str) -> list[str]:
    return [t for t in re.split(r"\s+", name.strip()) if t and t.lower() not in _NOT_NAMES and len(t) > 1]


def harvest_names(texts: Iterable[str]) -> Counter:
    """Count candidate name tokens found in introductions across the corpus."""
    found: Counter = Counter()
    for text in texts:
        for pattern in _INTRO_PATTERNS:
            for m in pattern.finditer(text):
                for tok in _name_tokens(m.group(1)):
                    found[tok] += 1
    return found


def build_lexicon(texts: list[str], *, min_count: int = 1, max_lower_ratio: float = 0.5) -> list[str]:
    """Name tokens to mask everywhere. Tokens that are usually ordinary lowercase words ("Will", "Grace", "Bill")
    are left to the context patterns only, so normal sentences stay readable."""
    found = harvest_names(texts)
    lower_counts: Counter = Counter()
    candidates = {t.lower() for t, c in found.items() if c >= min_count}
    for text in texts:
        for w in re.findall(r"\b[a-z][a-z'-]+\b", text):
            if w in candidates:
                lower_counts[w] += 1
    lexicon = []
    for tok, count in found.items():
        if count < min_count:
            continue
        lower = lower_counts.get(tok.lower(), 0)
        if lower > max_lower_ratio * count and lower > 3:
            continue
        lexicon.append(tok)
    return sorted(set(lexicon))


class StrongMasker:
    def __init__(self, lexicon: Iterable[str] = ()) -> None:
        # A set lookup per capitalised word: a regex alternation over thousands of names is far too slow.
        self._lexicon = {w for w in lexicon if w}

    def mask(self, text: str | None) -> str:
        text = mask_text(text)
        if not text:
            return ""
        for pattern, token in _DATES:
            text = pattern.sub(token, text)
        for pattern, token in _SPELLED:
            text = pattern.sub(token, text)
        for pattern in _INTRO_PATTERNS:
            text = pattern.sub(lambda m: m.group(0).replace(m.group(1), _mask_name(m.group(1))), text)
        if self._lexicon:
            text = _CAP_WORD.sub(lambda m: NAME if m.group(0) in self._lexicon else m.group(0), text)
        # Collapse "[NAME] [NAME]" from first + last names.
        return re.sub(r"\[NAME\](?:\s+\[NAME\])+", NAME, text)


def _mask_name(name: str) -> str:
    kept = [t if t.lower() in _NOT_NAMES else NAME for t in name.split()]
    return re.sub(r"\[NAME\](?:\s+\[NAME\])+", NAME, " ".join(kept))


def load_or_build_masker(private_dir: Path, texts_factory) -> StrongMasker:
    """Load the name lexicon from data_sps/_private/name_lexicon.json, building it from the corpus on first use."""
    path = private_dir / "name_lexicon.json"
    if path.exists():
        lexicon = json.loads(path.read_text(encoding="utf-8"))
    else:
        lexicon = build_lexicon(list(texts_factory()))
        private_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(lexicon), encoding="utf-8")
    return StrongMasker(lexicon)
