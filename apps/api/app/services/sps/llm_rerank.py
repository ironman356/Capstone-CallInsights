"""Hybrid approaches that need the internal GPU LLM.

* SVM top-k + LLM rerank (issue detection): a character TF-IDF SVM proposes the k most likely issues from the
  customer's words, the LLM reads the words and keeps the candidates that actually apply.
* LLM judge (resolution): the transcript-level LLM label used as a resolution score.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

RERANK_SYSTEM = (
    "You classify why a customer called a mortgage servicer. You are given the customer's words and a short list of "
    "candidate issues. Reply with JSON only."
)


def rerank_prompt(customer_text: str, candidates: list[tuple[int, str, str]], *, multi: bool, max_chars: int = 3000) -> str:
    options = "\n".join(f"{cid}: {name}" + (f" - {desc}" if desc else "") for cid, name, desc in candidates)
    if multi:
        ask = ('Pick every candidate issue the customer actually raises (one or more). '
               'JSON: {"issues": [candidate ids]}')
    else:
        ask = 'Pick the single candidate issue that best describes why the customer called. JSON: {"issue": candidate id}'
    return f"{ask}\n\nCandidates:\n{options}\n\nCustomer said:\n{customer_text[:max_chars]}"


def parse_rerank(text: str, allowed: set[int], *, multi: bool) -> list[int] | None:
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    raw = data.get("issues") if multi else [data.get("issue")]
    if not isinstance(raw, list):
        return None
    picked = []
    for value in raw:
        try:
            value = int(value)
        except (TypeError, ValueError):
            continue
        if value in allowed and value not in picked:
            picked.append(value)
    return picked or None


def top_k(scores: np.ndarray, k: int) -> np.ndarray:
    return np.argsort(-scores, axis=1)[:, :k]


def run_rerank(task: str, keys: list[str], texts: list[str], candidates: list[list[tuple[int, str, str]]], judge, *,
               multi: bool, cache: Path, workers: int = 16, log=print) -> dict[str, list[int] | None]:
    """LLM picks among candidates for each row. Resumable: answers are appended to `cache` (JSONL)."""
    done: dict[str, list[int] | None] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["task"] == task:
                done[r["key"]] = r["picked"]
    todo = [i for i, k in enumerate(keys) if k not in done]
    log(f"{task}: {len(done)} cached, {len(todo)} to ask the LLM")

    def ask(i):
        allowed = {c[0] for c in candidates[i]}
        prompt = rerank_prompt(texts[i], candidates[i], multi=multi)
        for _ in range(2):
            try:
                picked = parse_rerank(judge(prompt), allowed, multi=multi)
            except Exception:  # noqa: BLE001 - count as no answer; the SVM fallback applies
                picked = None
            if picked:
                return i, picked
        return i, None

    with cache.open("a", encoding="utf-8", newline="\n") as sink, ThreadPoolExecutor(max_workers=workers) as pool:
        for n, (i, picked) in enumerate(pool.map(ask, todo), 1):
            done[keys[i]] = picked
            sink.write(json.dumps({"task": task, "key": keys[i], "picked": picked}) + "\n")
            if n % 500 == 0:
                sink.flush()
                log(f"  {task}: {n}/{len(todo)}")
    return done


LLM_STATUS_SCORE = {"resolved": 1.0, "partially_resolved": 0.5, "unresolved": 0.0, "escalated": 0.0}


def llm_judge_scores(statuses: list[str | None]) -> np.ndarray:
    """Ordinal resolution score from the LLM's in-call status (missing -> 0.5)."""
    return np.array([LLM_STATUS_SCORE.get(s or "", 0.5) for s in statuses], dtype=float)
