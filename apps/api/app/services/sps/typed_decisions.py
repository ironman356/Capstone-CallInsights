"""Typed one-step decisions (Nimble / "System One" style) on the internal GPU LLM.

The model answers a fixed question with ONE token from an allowed set, with no reasoning written out, and we read
the probability of every allowed answer from the token log-probabilities. It cannot return an empty or malformed
answer, and the probabilities can be stacked with classic ML scores or used to train a small fast student model.
"""

from __future__ import annotations

import json
import math
import string
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .llm_labeler import _is_internal

LETTERS = string.ascii_uppercase
TYPED_SYSTEM = "You make fast, accurate decisions about mortgage-servicing phone calls. Answer with a single letter."
PROMPT_VERSION = "typed-v1"


class LogprobClient:
    """OpenAI-compatible chat endpoint (vLLM) returning first-token log-probabilities. Internal hosts only."""

    def __init__(self, base_url: str, model: str, api_key: str | None = None, timeout: int = 300, top_k: int = 20) -> None:
        if not _is_internal(base_url):
            raise ValueError(f"Refusing non-internal LLM endpoint for SPS data: {base_url}")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.api_key, self.timeout, self.top_k = model, api_key, timeout, top_k
        self.name = f"openai:{model}"

    def __call__(self, prompt: str) -> dict[str, float]:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": TYPED_SYSTEM}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 1,
            "logprobs": True,
            "top_logprobs": self.top_k,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            content = json.loads(resp.read())["choices"][0]["logprobs"]["content"]
        return {t["token"]: t["logprob"] for t in content[0]["top_logprobs"]} if content else {}


def choice_distribution(top_logprobs: dict[str, float], allowed: list[str], floor: float = 1e-6) -> list[float]:
    """Probability of each allowed answer, renormalized over the allowed set (case/space-insensitive tokens)."""
    mass = {a: 0.0 for a in allowed}
    for token, logprob in top_logprobs.items():
        key = token.strip().upper()
        if key in mass:
            mass[key] += math.exp(logprob)
    probs = [max(mass[a], floor) for a in allowed]
    total = sum(probs)
    return [p / total for p in probs]


# --------------------------------------------------------------------------------------------- questions


def issue_options(issues: list[tuple[int, str, str]]) -> tuple[str, list[str]]:
    """Lettered option block (fixed order so the prefix is cached) + allowed letters; last option = none/other."""
    lines = [f"{LETTERS[i]}: {name}" + (f" - {desc}" if desc else "") for i, (_, name, desc) in enumerate(issues)]
    none = LETTERS[len(issues)]
    lines.append(f"{none}: none of these / something else")
    return "\n".join(lines), [LETTERS[i] for i in range(len(issues) + 1)]


def issue_prompt(options_block: str, customer_text: str, max_chars: int = 3000) -> str:
    return (
        "Issues a customer can call a mortgage servicer about:\n"
        f"{options_block}\n\n"
        f"Customer said (start of the call):\n{customer_text[:max_chars]}\n\n"
        "Which issue is the customer's main reason for calling? Answer with one letter."
    )


RESOLUTION_DEFINITION = (
    "Resolved means the customer's main request was fully answered or completed during this call. It is NOT resolved "
    "if something remains pending (documents, review, callback, waiting), the request was not answered, or the call "
    "was handed to another person or department to finish. Do not assume resolution from politeness alone."
)


def transcript_block(text: str, max_chars: int = 16000, line_chars: int = 500) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    lines = [ln if len(ln) <= line_chars else ln[: line_chars - 3] + "..." for ln in lines]
    if sum(len(ln) + 1 for ln in lines) <= max_chars:
        return "\n".join(lines)
    head, tail, used = [], [], 0
    for i in range(len(lines)):
        line = lines[i // 2] if i % 2 == 0 else lines[-1 - i // 2]
        if used + len(line) + 1 > max_chars:
            break
        (head if i % 2 == 0 else tail).append(line)
        used += len(line) + 1
    return "\n".join(head + ["... (middle of call omitted) ..."] + tail[::-1])


def resolution_prompt(transcript_text: str) -> str:
    return (
        f"{RESOLUTION_DEFINITION}\n\nCall transcript:\n{transcript_block(transcript_text)}\n\n"
        "Was the customer's main request fully resolved during this call? A: yes, resolved  B: no, not resolved\n"
        "Answer with one letter."
    )


# --------------------------------------------------------------------------------------------- batch runner


def run_typed(task: str, keys: list[str], prompts: list[str], allowed: list[str], client, *, cache: Path, workers: int = 24,
              log=print) -> dict[str, list[float]]:
    """Ask every prompt once; resumable JSONL cache of the probability vectors."""
    done: dict[str, list[float]] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["task"] == task and r.get("probs"):
                done[r["key"]] = r["probs"]
    todo = [i for i, k in enumerate(keys) if k not in done]
    log(f"{task}: {len(done)} cached, {len(todo)} to ask")

    def ask(i):
        for _ in range(3):
            try:
                return i, choice_distribution(client(prompts[i]), allowed)
            except Exception:  # noqa: BLE001 - retried, then left for the next resumable run
                continue
        return i, None

    errors = 0
    with cache.open("a", encoding="utf-8", newline="\n") as sink, ThreadPoolExecutor(max_workers=workers) as pool:
        for n, (i, probs) in enumerate(pool.map(ask, todo), 1):
            if probs is None:
                errors += 1
                continue
            done[keys[i]] = probs
            sink.write(json.dumps({"task": task, "key": keys[i], "version": PROMPT_VERSION, "probs": [round(p, 6) for p in probs]}) + "\n")
            if n % 1000 == 0:
                sink.flush()
                log(f"  {task}: {n}/{len(todo)}")
    if errors:
        log(f"  {task}: {errors} failed (rerun to retry)")
    return done
