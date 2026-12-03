from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool

from app.core.config import settings
from app.schemas.rank1 import (
    AskCiChatRequest,
    AskCiChatResponse,
    CallDetailResponse,
    DashboardResponse,
    ExportReportResponse,
    GovernanceResponse,
    IssueDetailResponse,
    PipelineRunResponse,
    StrategyBoardResponse,
    StrategyCreateRequest,
    StrategyRecord,
    StrategyUpdateRequest,
    WorkspaceResponse,
)
from app.services.rank1.pipeline import Rank1PipelineService
from app.services.rank1.phrases import common_phrases
from app.services.sps.study_workspace import transcript_text

router = APIRouter(prefix="/rank1", tags=["rank1"])
service = Rank1PipelineService()


def _display_path(path: Path) -> str:
    try:
        return path.relative_to(settings.REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard() -> DashboardResponse:
    bundle = service.load_or_run()
    return DashboardResponse(
        overview=bundle["overview"],
        issues=bundle["issues"],
        calls=bundle["calls"],
    )


@router.get("/issues/{issue_slug}", response_model=IssueDetailResponse)
def get_issue_detail(issue_slug: str) -> IssueDetailResponse:
    bundle = service.load_or_run()
    issue = next((item for item in bundle["issues"] if item["slug"] == issue_slug), None)
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return IssueDetailResponse(
        issue=issue["issue"],
        count=issue["count"],
        summary=issue["summary"],
        top_behaviors=issue["top_behaviors"],
        outcome_breakdown=issue["outcome_breakdown"],
        evidence_calls=issue["representative_calls"],
    )


@router.get("/common-phrases")
def get_common_phrases(issue: str, approach: str) -> dict:
    bundle = service.load_or_run()
    calls = [call for call in bundle["call_details"].values()
             if call["issue"] == issue and approach in call["behaviors"]]
    return {"call_count": len(calls), "phrases": common_phrases(calls)}


@router.get("/calls/{call_id}", response_model=CallDetailResponse)
def get_call_detail(call_id: str) -> CallDetailResponse:
    bundle = service.load_or_run()
    call = bundle["call_details"].get(call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="Call not found")
    return CallDetailResponse(
        call_id=call["call_id"],
        source_file=call["source_file"],
        issue=call["issue"],
        outcome=call["outcome"],
        behaviors=call["behaviors"],
        sentiments=call["sentiments"],
        summary=call["summary"],
        transcript_text=transcript_text(call),
        turns=call["turns"],
        segments=call["segments"],
    )


@router.post("/run", response_model=PipelineRunResponse)
def run_pipeline() -> PipelineRunResponse:
    bundle = service.load_or_run(force=True)
    return PipelineRunResponse(
        status="ok",
        call_count=len(bundle["calls"]),
        segment_count=sum(len(call["segments"]) for call in bundle["call_details"].values()),
        output_files={
            **{
                name: _display_path(service.processed_dir / f"{name}.jsonl")
                for name in ("calls", "segments", "issues", "behaviors", "sentiment", "outcomes")
            },
            "triple_engine": _display_path(service.outputs_dir / "triple_engine_summary.json"),
        },
    )


@router.get("/workspace", response_model=WorkspaceResponse)
def get_workspace() -> WorkspaceResponse:
    workspace = service.build_workspace()
    return WorkspaceResponse(**workspace)


@router.get("/alerts")
def get_alerts() -> dict:
    from app.services.rank1.alerts import load_alerts
    alerts = load_alerts(service.outputs_dir / "alerts.json", service.load_or_run())
    return {"alerts": alerts}


@router.post("/alerts/{alert_id}/dismiss")
def dismiss_alert(alert_id: str) -> dict:
    from app.services.rank1.alerts import dismiss_alert as dismiss
    try:
        return dismiss(service.outputs_dir / "alerts.json", alert_id, service.load_or_run())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/solutions")
def get_solutions() -> dict:
    return service.solution_report()


class ScriptExperimentRequest(BaseModel):
    issue_slug: str = Field(min_length=1, max_length=200)


class ScriptAssignmentRequest(BaseModel):
    unit_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,80}$")


class ScriptOutcomeRequest(BaseModel):
    resolved: StrictBool
    repeat_contact_7d: StrictBool
    delivered: StrictBool
    source_reference: str = Field(min_length=3, max_length=200)


class VoiceTranscriptRequest(BaseModel):
    transcript_text: str = Field(min_length=1)
    source_reference: str = Field(min_length=1, max_length=200)


class StrategyMeasurementRequest(BaseModel):
    resolution_rate: float = Field(ge=0, le=1)
    repeat_contact_rate: float = Field(ge=0, le=1)


class SimulationRequest(BaseModel):
    customer_text: str = Field(min_length=1)
    agent_response: str = Field(min_length=1)


@router.get("/script-experiments")
def script_experiments() -> dict:
    from app.services.rank1.script_experiments import list_experiments
    return list_experiments(service.outputs_dir / "script_experiments.json")


@router.post("/script-experiments")
def create_script_experiment(payload: ScriptExperimentRequest) -> dict:
    from app.services.rank1.script_experiments import create_experiment
    report = get_solutions()
    cluster = next((c for c in report["conversations"]["clusters"] if c["slug"] == payload.issue_slug), None)
    if cluster is None:
        raise HTTPException(404, "Cluster not found")
    baseline = next(c["baseline"] for c in report["clusters"] if c["slug"] == payload.issue_slug)
    try:
        return create_experiment(service.outputs_dir / "script_experiments.json", cluster, baseline)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/script-experiments/{experiment_id}/assignments")
def assign_script(experiment_id: str, payload: ScriptAssignmentRequest) -> dict:
    from app.services.rank1.script_experiments import assign
    try:
        return assign(service.outputs_dir / "script_experiments.json", experiment_id, payload.unit_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/script-experiments/{experiment_id}/assignments/{assignment_id}/outcome")
def observe_script(experiment_id: str, assignment_id: str, payload: ScriptOutcomeRequest) -> dict:
    from app.services.rank1.script_experiments import record_outcome
    try:
        return record_outcome(service.outputs_dir / "script_experiments.json", experiment_id, assignment_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/voice-transcripts")
def intake_voice_transcript(payload: VoiceTranscriptRequest) -> dict:
    from app.services.rank1.rank2 import intake_voice_transcript as intake
    return intake(payload.transcript_text, payload.source_reference)


@router.get("/evidence-packs")
def get_evidence_pack(issue_slug: str | None = None, outcome: str | None = None) -> dict:
    from app.services.rank1.rank2 import build_evidence_pack
    return build_evidence_pack(service.load_or_run(), issue_slug, outcome)


@router.post("/strategies/{strategy_id}/measurements")
def record_strategy_measurement(strategy_id: str, baseline: StrategyMeasurementRequest, observed: StrategyMeasurementRequest) -> dict:
    from app.services.rank1.rank2 import record_strategy_measurement as record
    if not any(item["strategy_id"] == strategy_id for item in service.build_strategy_board(service.load_or_run())["strategies"]):
        raise HTTPException(404, "Strategy not found")
    return record(service.outputs_dir / "strategy_measurements.json", strategy_id, baseline.model_dump(), observed.model_dump())


@router.get("/knowledge-graph")
def knowledge_graph() -> dict:
    from app.services.rank1.knowledge_graph import build_knowledge_graph
    return build_knowledge_graph(service.load_or_run())


class AnnotationRequest(BaseModel):
    node_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)
    author: str = Field(min_length=1, max_length=80)


@router.get("/annotations")
def get_annotations(node_id: str | None = None) -> dict:
    """Team comments and tags attached to knowledge-graph nodes (calls, issues, behaviors)."""
    from app.services.rank1.knowledge_graph import list_annotations
    return {"annotations": list_annotations(service.outputs_dir / "annotations.json", node_id)}


@router.post("/annotations")
def create_annotation(payload: AnnotationRequest) -> dict:
    from app.services.rank1.knowledge_graph import add_annotation, build_knowledge_graph
    node_ids = {node["id"] for node in build_knowledge_graph(service.load_or_run())["nodes"]}
    if payload.node_id not in node_ids:
        raise HTTPException(404, "Graph node not found")
    if not payload.text.strip() or not payload.author.strip():
        raise HTTPException(422, "Text and author are required")
    return add_annotation(service.outputs_dir / "annotations.json", payload.node_id, payload.text, payload.author)


@router.get("/calls/{call_id}/transparency")
def call_transparency(call_id: str) -> dict:
    from app.services.rank1.rank3 import transparency_report
    call = service.load_or_run()["call_details"].get(call_id)
    if call is None:
        raise HTTPException(404, "Call not found")
    return transparency_report(call)


@router.post("/simulate-call")
def simulate_call(payload: SimulationRequest) -> dict:
    from app.services.rank1.rank3 import simulate_call as simulate
    return simulate(payload.customer_text, payload.agent_response)


@router.post("/ask-ci/chat", response_model=AskCiChatResponse)
def ask_ci_chat(payload: AskCiChatRequest) -> AskCiChatResponse:
    response = service.answer_ask_ci(
        question=payload.question,
        current_page=payload.current_page,
        history=payload.history,
    )
    return AskCiChatResponse(**response)


@router.get("/strategies", response_model=StrategyBoardResponse)
def get_strategies() -> StrategyBoardResponse:
    board = service.build_strategy_board(service.load_or_run())
    return StrategyBoardResponse(**board)


@router.post("/strategies", response_model=StrategyRecord)
def create_strategy(payload: StrategyCreateRequest) -> StrategyRecord:
    bundle = service.load_or_run()
    try:
        strategy = service.create_strategy(
            bundle,
            issue_slug=payload.issue_slug,
            title=payload.title,
            owner=payload.owner,
            hypothesis=payload.hypothesis,
            notes=payload.notes,
            kpi_focus=payload.kpi_focus,
            evidence_call_ids=payload.evidence_call_ids,
            due_date=payload.due_date.isoformat() if payload.due_date else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return StrategyRecord(**strategy)


@router.patch("/strategies/{strategy_id}", response_model=StrategyRecord)
def update_strategy(strategy_id: str, payload: StrategyUpdateRequest) -> StrategyRecord:
    strategy = service.update_strategy(service.load_or_run(), strategy_id, payload.model_dump(mode="json", exclude_unset=True))
    if strategy is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return StrategyRecord(**strategy)


@router.delete("/strategies/{strategy_id}", response_model=StrategyRecord)
def delete_strategy(strategy_id: str) -> StrategyRecord:
    strategy = service.delete_strategy(service.load_or_run(), strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return StrategyRecord(**strategy)


@router.post("/recalibrate", response_model=WorkspaceResponse)
def recalibrate_workspace() -> WorkspaceResponse:
    workspace = service.build_workspace(force=True)
    return WorkspaceResponse(**workspace)


@router.post("/reports/export", response_model=ExportReportResponse)
def export_report() -> ExportReportResponse:
    report = service.build_report_summary(service.load_or_run())
    return ExportReportResponse(status="ok", generated_at=report["generated_at"], report=report)


@router.get("/reports/export.pdf")
def download_report_pdf() -> Response:
    bundle = service.load_or_run()
    report = service.build_report_summary(bundle)
    pdf_bytes = service.build_report_pdf(bundle)
    generated_at = report["generated_at"].replace(":", "-")
    filename = f"call-insights-report-{generated_at}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)


@router.get("/governance", response_model=GovernanceResponse)
def get_governance() -> GovernanceResponse:
    return GovernanceResponse(**service.build_governance_summary(service.load_or_run()))


SPS_STUDY_DIR = settings.REPO_ROOT / "data_sps" / "study"


@router.get("/sps-study")
def get_sps_study() -> dict:
    """Real-data resolution study (scripts/run_sps_study.py). Served only from the local data_sps/ folder."""
    import json

    report_path = SPS_STUDY_DIR / "study_report.json"
    if not report_path.exists():
        return {"available": False, "hint": "Run scripts/run_sps_study.py label + analyze on the SPS export."}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    playbook_path = SPS_STUDY_DIR / "voice_agent_playbook.json"
    playbook = json.loads(playbook_path.read_text(encoding="utf-8")) if playbook_path.exists() else {"issues": []}
    return {
        "available": True,
        "generated_at": report.get("generated_at"),
        "target": report.get("target"),
        "split": report.get("split"),
        "labels": report.get("labels"),
        "describe": report.get("describe"),
        "behavior_verdicts": report.get("behavior_verdicts", []),
        "model_approaches": report.get("model_approaches", {}),
        "topic_approaches": report.get("topic_approaches", []),
        "top_comparisons": [row for row in report.get("raw_comparisons", []) if row.get("q", 1) <= 0.05][:40],
        "playbook": playbook,
    }


@router.get("/model-approaches")
def get_model_approaches() -> dict:
    """Real-data model comparison (scripts/run_sps_study.py approaches): topic mapping + resolution prediction."""
    import json

    path = SPS_STUDY_DIR / "approaches_report.json"
    if not path.exists():
        return {"available": False}
    report = json.loads(path.read_text(encoding="utf-8"))
    typed = SPS_STUDY_DIR / "typed_report_qwen3-32b.json"
    return {"available": True, **report, "typed_llm": json.loads(typed.read_text(encoding="utf-8")) if typed.exists() else None}


# ------------------------------------------------------------------------------------------- loan investigator

_DERAIL: dict = {}


def _derail() -> dict:
    """derail_llm.json from `run_sps_study.py derail`, cached until the file changes."""
    import json

    path = SPS_STUDY_DIR / "derail_llm.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Run: python scripts/run_sps_study.py derail")
    stamp = path.stat().st_mtime_ns
    if _DERAIL.get("stamp") != stamp:
        data = json.loads(path.read_text(encoding="utf-8"))
        by_loan: dict[str, list[str]] = {}
        for cid, c in data["calls"].items():
            if c.get("loan_id"):
                by_loan.setdefault(c["loan_id"], []).append(cid)
        _DERAIL.update(stamp=stamp, data=data, by_loan=by_loan)
    return _DERAIL


def _issue_label(report: dict, ids: list[int]) -> list[str]:
    return [report["issue_names"].get(str(i), f"issue {i}") for i in ids]


def _call_card(report: dict, c: dict) -> dict:
    return {k: c.get(k) for k in ("call_id", "loan_id", "month", "split", "resolved", "turns", "final_p", "start_p", "peak_p",
                                  "slide", "drop", "derail_turn")} | {
        "issues": _issue_label(report, c.get("issue_ids", [])), "compliance": bool(c.get("compliance")),
        "top_cause": (c.get("causes") or [{}])[0].get("label")}


@router.get("/loan-investigator/summary")
def loan_investigator_summary() -> dict:
    d = _derail()["data"]
    report = d["report"]
    return {
        **{k: report[k] for k in ("label", "outcome", "method", "metrics", "calibration", "histogram", "validation",
                                  "acm_comparison", "weights", "compliance_flags")},
        "top100": [_call_card(report, d["calls"][cid]) for cid in report["top100"]],
        "loan_count": len(_derail()["by_loan"]),
        "call_count": len(d["calls"]),
    }


@router.get("/loan-investigator/random")
def loan_investigator_random(unresolved_only: bool = False) -> dict:
    import random

    calls = _derail()["data"]["calls"]
    pool = [c for c in calls.values() if not unresolved_only or not c["resolved"]]
    pick = random.choice(pool)
    return {"call_id": pick["call_id"], "loan_id": pick["loan_id"]}


@router.get("/loan-investigator/loans/{loan_id}")
def loan_investigator_loan(loan_id: str) -> dict:
    d = _derail()
    ids = d["by_loan"].get(loan_id.strip())
    if not ids:
        raise HTTPException(status_code=404, detail="Loan not found in the study (10,000 calls, Jan-Mar 2026)")
    report = d["data"]["report"]
    calls = sorted((d["data"]["calls"][cid] for cid in ids), key=lambda c: c["call_id"])
    return {"loan_id": loan_id, "calls": [_call_card(report, c) for c in calls]}


@router.get("/loan-investigator/calls/{call_id}")
def loan_investigator_call(call_id: str) -> dict:
    import bisect

    d = _derail()
    report, c = d["data"]["report"], d["data"]["calls"].get(call_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Call not found")
    detail = service.load_or_run()["call_details"].get(call_id) or {}
    meta = detail.get("metadata", {})
    test_sorted = report["test_final_p_sorted"]
    pct = round(100 * bisect.bisect_left(test_sorted, c["final_p"]) / max(len(test_sorted), 1), 1)
    same_issue = sorted(x["final_p"] for x in d["data"]["calls"].values()
                        if x["split"] == "test" and set(x["issue_ids"]) & set(c["issue_ids"]))
    pct_issue = round(100 * bisect.bisect_left(same_issue, c["final_p"]) / max(len(same_issue), 1), 1) if same_issue else None
    loan_calls = [_call_card(report, d["data"]["calls"][cid]) for cid in d["by_loan"].get(c.get("loan_id") or "", []) if cid != call_id]
    return {
        **c,
        "issues": _issue_label(report, c["issue_ids"]),
        "issue_base_rates": {report["issue_names"].get(str(i), str(i)): report["issue_base_rates"].get(str(i)) for i in c["issue_ids"]},
        "transcript": detail.get("turns", []),
        "behavior_turns": detail.get("behavior_turns", {}),
        "outcome_label": detail.get("outcome"),
        "llm_in_call_status": meta.get("llm_in_call_status"),
        "same_issue_callback_7d": meta.get("same_issue_callback_7d"),
        "sps_summary": meta.get("sps_summary"),
        "contact_history": meta.get("contact_history"),
        "loan_calls": loan_calls,
        "percentile_all": pct,
        "percentile_same_issue": pct_issue,
        "threshold": report["metrics"]["threshold"],
        "masking": "Names, spelled names, dates of birth, account/loan numbers, phones, emails and addresses are masked.",
    }


# ------------------------------------------------------------------------------------------- Alex turn coach

class CoachTurn(BaseModel):
    speaker: str = Field(pattern="^(Agent|Customer)$")
    text: str = Field(max_length=4000)


class CoachRequest(BaseModel):
    turns: list[CoachTurn] = Field(max_length=400)
    label: str = Field(default="llm", pattern="^(llm|observed)$")


_COACHES: dict = {}


def _coach(label: str):
    """Lazy-load the coach built by `run_sps_study.py coach` (first load ~20 s: MiniLM + models)."""
    from app.services.sps.coach import load_coach

    if label not in _COACHES:
        if not (SPS_STUDY_DIR / "models" / f"coach_{label}.joblib").exists():
            raise HTTPException(status_code=404, detail=f"Coach not built. Run: python scripts/run_sps_study.py coach --label {label}")
        _COACHES[label] = load_coach(SPS_STUDY_DIR, label)
    return _COACHES[label]


@router.get("/sps-coach/meta")
def get_sps_coach_meta(label: str = "llm") -> dict:
    if label not in ("llm", "observed"):
        raise HTTPException(status_code=400, detail="label must be llm or observed")
    if not (SPS_STUDY_DIR / "models" / f"coach_{label}.joblib").exists():
        from app.services.sps.demo_coach import meta
        return meta(label)
    coach = _coach(label)
    cfg = coach.config
    return {
        "label": label,
        "outcome": cfg["outcome"],
        "grouping": cfg["grouping"],
        "named_by_llm": cfg["named_by_llm"],
        "issue_detector": cfg.get("issue_detector"),
        "issues": list(cfg["issues"].values()),
        "behaviors": [{k: t[k] for k in ("type_id", "name", "description", "actionable", "note", "call_coverage")} for t in cfg["types"].values()],
        "overall": cfg["overall"],
        "mixes": [{k: m[k] for k in ("issues", "calls", "resolved_rate")} for m in cfg["mixes"]],
    }


@router.post("/sps-coach/recommend")
def post_sps_coach_recommend(payload: CoachRequest) -> dict:
    """Run on every customer turn: issue mix so far, behaviors to use next / avoid, and a suggested line."""
    turns = [t.model_dump() for t in payload.turns]
    if not (SPS_STUDY_DIR / "models" / f"coach_{payload.label}.joblib").exists():
        from app.services.sps.demo_coach import recommend
        return recommend(turns, payload.label)
    return _coach(payload.label).recommend(turns)
