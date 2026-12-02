"""LLM resolution judge (Phase 4).

Backends:
- ``openai``: any OpenAI-compatible /v1/chat/completions endpoint, e.g. vLLM on the SPS
  non-prod GPU server. Configure CI_LLM_BASE_URL, CI_LLM_MODEL, CI_LLM_API_KEY.
- ``local``: a Hugging Face model run in-process with transformers (CPU fallback).
  Configure CI_LLM_LOCAL_MODEL (repo id already in the HF cache).

Only internal endpoints are allowed: a base URL on a public host is refused, because these
are real SPS transcripts.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from urllib.parse import urlparse

PROMPT_VERSION = "resolution-judge-v2-transcript"
SYSTEM = (
    "You audit mortgage servicing phone calls. Judge only from the evidence given. "
    "Reply with a single JSON object and nothing else."
)
SCHEMA_HINT = (
    '{"in_call_status": "resolved|partially_resolved|unresolved|escalated", '
    '"followup_same_issue": true|false|null, '
    '"closing_sentiment": "positive|neutral|negative", '
    '"evidence": "<=20 word quote from the call"}'
)
DEFINITIONS = (
    "Definitions:\n"
    "- resolved: the customer's main request was fully answered or completed during this call.\n"
    "- partially_resolved: some progress, but something remains pending (documents, review, callback, waiting).\n"
    "- unresolved: the main request was not answered or completed.\n"
    "- escalated: handed to a supervisor, specialist, or another department to finish.\n"
    "- followup_same_issue: true if any LATER CALL below is about the same problem; false if they are about "
    "different problems; null if there are no later calls.\n"
    "Judge from the transcript itself. Do not assume resolution from politeness alone: check whether the "
    "customer's request was actually answered or completed."
)
STATUSES = {"resolved", "partially_resolved", "unresolved", "escalated"}
SENTIMENTS = {"positive", "neutral", "negative"}


def build_prompt(call: dict, *, max_chars: int = 16000, line_chars: int = 500) -> str:
    """Full transcript (middle trimmed only if very long) + reasons of later calls within 7 days.

    The SPS call summary is deliberately NOT shown: the observed-fact labels already use it, so the
    LLM must give an independent judgment from the conversation itself.
    """
    meta = call.get("metadata", {})
    lines = [line.strip() for line in (call.get("transcript_text") or "").splitlines() if line.strip()]
    lines = [l if len(l) <= line_chars else l[: line_chars - 3] + "..." for l in lines]
    if sum(len(l) + 1 for l in lines) > max_chars:
        head, tail, used = [], [], 0
        for i in range(len(lines)):
            # Alternate: keep the opening (the request) and the ending (the outcome) first.
            for side, line in ((head, lines[i // 2] if i % 2 == 0 else None), (tail, lines[-1 - i // 2] if i % 2 else None)):
                if line is not None and used + len(line) + 1 <= max_chars:
                    side.append(line)
                    used += len(line) + 1
        lines = head + ["... (middle of call omitted) ..."] + tail[::-1]
    later = [
        f"- {f['gap_hours']:.0f} hours later: " + " | ".join(f.get("reasons") or ["(no summary)"])
        for f in meta.get("contact_history", {}).get("followups", [])
        if f.get("within_outcome_window")
    ]
    return "\n".join(
        [
            DEFINITIONS,
            "",
            "Call transcript:",
            *lines,
            "",
            "LATER CALLS from the same customer within 7 days (reason for each call):",
            *(later or ["(none)"]),
            "",
            f"Return JSON exactly in this shape: {SCHEMA_HINT}",
        ]
    )


def parse_response(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    status = str(data.get("in_call_status", "")).strip().lower()
    if status not in STATUSES:
        return None
    same = data.get("followup_same_issue")
    if isinstance(same, str):
        same = {"true": True, "false": False}.get(same.strip().lower())
    sentiment = str(data.get("closing_sentiment", "neutral")).strip().lower()
    return {
        "in_call_status": status,
        "followup_same_issue": same if isinstance(same, bool) else None,
        "closing_sentiment": sentiment if sentiment in SENTIMENTS else "neutral",
        "evidence": str(data.get("evidence", ""))[:300],
    }


def _is_internal(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in {"localhost", "127.0.0.1"} or "." not in host:
        return True
    return host.endswith((".local", ".sps.local", ".spservicing.com")) or re.match(r"^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", host) is not None


class OpenAICompatibleJudge:
    def __init__(self, base_url: str, model: str, api_key: str | None = None, timeout: int = 300, *, system: str | None = None, max_tokens: int = 200) -> None:
        if not _is_internal(base_url):
            raise ValueError(f"Refusing non-internal LLM endpoint for SPS data: {base_url}")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.api_key, self.timeout = model, api_key, timeout
        self.system, self.max_tokens = system or SYSTEM, max_tokens
        self.name = f"openai:{model}"

    def __call__(self, prompt: str) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
            # Qwen3-style models: answer directly, no hidden reasoning (other templates ignore this).
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read())["choices"][0]["message"]["content"]


class LocalTransformersJudge:
    def __init__(self, model_id: str, threads: int | None = None) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if threads:
            torch.set_num_threads(threads)
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, local_files_only=True, torch_dtype=getattr(torch, os.getenv("CI_LLM_LOCAL_DTYPE", "float32")))
        self.model.eval()
        self.name = f"local:{model_id}"

    def __call__(self, prompt: str) -> str:
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True) + "{"
        inputs = self.tokenizer(text, return_tensors="pt")
        with self.torch.inference_mode():
            output = self.model.generate(**inputs, max_new_tokens=110, do_sample=False, pad_token_id=self.tokenizer.eos_token_id)
        return "{" + self.tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)


def judge_from_env(backend: str):
    if backend == "openai":
        base_url = os.getenv("CI_LLM_BASE_URL")
        model = os.getenv("CI_LLM_MODEL")
        if not base_url or not model:
            raise SystemExit("Set CI_LLM_BASE_URL and CI_LLM_MODEL for the SPS GPU endpoint.")
        return OpenAICompatibleJudge(base_url, model, os.getenv("CI_LLM_API_KEY"))
    return LocalTransformersJudge(os.getenv("CI_LLM_LOCAL_MODEL", "Qwen/Qwen2.5-1.5B-Instruct"))


def _label_one(call: dict, judge) -> dict:
    started = time.perf_counter()
    raw, parsed, error = "", None, None
    for _ in range(2):
        try:
            raw = judge(build_prompt(call))
            parsed = parse_response(raw)
            if parsed:
                break
        except Exception as exc:  # network or model failure: record, keep going
            error = f"{type(exc).__name__}: {exc}"[:200]
    return {
        "call_id": call["call_id"],
        "label": parsed,
        "raw": None if parsed else raw[:500],
        "error": None if parsed else error,
        "model": judge.name,
        "prompt_version": PROMPT_VERSION,
        "seconds": round(time.perf_counter() - started, 2),
    }


def label_calls(calls: list[dict], judge, done: set[str], sink, workers: int = 1) -> dict:
    """Label calls not in ``done``; ``sink`` receives one dict per call (called from this thread).

    ``workers`` > 1 sends requests concurrently (vLLM batches them on the GPU).
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    stats = {"labeled": 0, "invalid": 0, "errors": 0, "seconds": 0.0}
    todo = [c for c in calls if c["call_id"] not in done]
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(_label_one, call, judge) for call in todo]
        for future in as_completed(futures):
            record = future.result()
            stats["labeled" if record["label"] else ("errors" if record["error"] else "invalid")] += 1
            sink(record)
    stats["seconds"] = round(time.perf_counter() - started, 1)
    return stats
