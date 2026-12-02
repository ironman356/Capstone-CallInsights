# SPS resolution study (real data)

Goal: find human-agent behaviors that go with resolved calls, so the voice agent can follow them.

## Pipeline

| Step | Command | Output (all under gitignored `data_sps/`) |
|---|---|---|
| 1. Export | `powershell -ExecutionPolicy Bypass -File tools\export_sps_study.ps1 -Top 11000` | `_private/study_export.jsonl` (raw, unmasked) |
| 1b. Prepare | `.venv\Scripts\python scripts\prepare_sps_study.py` | `raw/transcripts/sps_study.jsonl` (masked, pseudonymized), `study/manifest.json` |
| 2-5. Label | `.venv\Scripts\python scripts\run_sps_study.py label` | `study/calls_labeled.jsonl` |
| 4. LLM judge (optional) | `... run_sps_study.py llm --backend openai` | `study/llm_labels.jsonl` |
| 6-7. Analyze | `... run_sps_study.py analyze [--apply-llm]` | `study/study_report.json`, `study/voice_agent_playbook.json` |

Results appear at the top of **Model Approaches** in the web app (`GET /api/rank1/sps-study`).

## Labels

- **Issue**: ordered rules over the SPS summary's "Reason for the call" (`apps/api/app/services/sps/issues.py`), built from clusters of the 10K reasons. Coverage 96%.
- **Same-issue repeat (objective)**: a later contact on the same loan within 7 days whose reason maps to the same issue. Calls within 15 minutes are one contact (transfer legs).
- **In-call status**: SPS summary "Customer issues not yet addressed" + customer closing language + onward transfer; or the LLM judge when applied.
- **resolved** = in-call resolved AND no same-issue repeat AND not escalated.

## Behaviors

Regex lexicon over agent turns in the first 75% of the call, skipping closing pleasantries, with evidence turn numbers (`behaviors.py`). The SPS summary is never used for behaviors because it is written with knowledge of the outcome.

## Statistics

Discovery = Jan-Feb 2026, replication = Mar 2026. Adjusted logistic regression with agent fixed effects, issue, call length, prior contacts, talk share; agent-clustered bootstrap CIs. A behavior is "replicated" only if the odds-ratio CI excludes 1 in both windows. These are associations: negative behaviors (empathy, explaining why, stating limits) mostly flag harder calls rather than causing failure. The proof step is a controlled script A/B test (`/script-experiments`).

## LLM judge on the SPS GPU

The judge talks to any OpenAI-compatible endpoint (vLLM is standard). Once the non-prod GPU server is up:

```powershell
$env:CI_LLM_BASE_URL = "http://<gpu-host>:8000/v1"   # internal hosts only; public URLs are refused
$env:CI_LLM_MODEL = "<served model name>"
.venv\Scripts\python scripts\run_sps_study.py llm --backend openai
.venv\Scripts\python scripts\run_sps_study.py analyze            # check heuristic_vs_llm agreement first
.venv\Scripts\python scripts\run_sps_study.py analyze --apply-llm
```

Ask for an instruction model of at least ~7-8B parameters (a 30B-class model is better for this judgment task) served with vLLM and JSON output support. A 1.5B model tested on CPU here took ~40 s per call and gave invalid judgments (claimed same-issue follow-ups on calls with no follow-up), so local CPU labeling is not recommended.

Real transcripts must not be sent to external APIs (Gemini/public endpoints). The app disables Gemini whenever `CALLINSIGHTS_DATA_DIR` is set.
