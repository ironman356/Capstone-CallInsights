from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.api import rank1 as rank1_api  # noqa: E402
from app.main import app  # noqa: E402

from tests._rank1_test_utils import (  # noqa: E402
    make_workspace_temp_dir,
    remove_workspace_temp_dir,
    write_sample_transcripts,
)


class Rank1ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_base = make_workspace_temp_dir(REPO_ROOT / "tests", "tmp_api")
        base = self.temp_base
        raw_dir = base / "raw" / "transcripts"
        write_sample_transcripts(raw_dir)

        self.original_dirs = (
            rank1_api.service.raw_dir,
            rank1_api.service.processed_dir,
            rank1_api.service.outputs_dir,
        )
        rank1_api.service.raw_dir = raw_dir
        rank1_api.service.processed_dir = base / "processed"
        rank1_api.service.outputs_dir = base / "outputs"

        self.client = TestClient(app)

    def tearDown(self) -> None:
        rank1_api.service.raw_dir, rank1_api.service.processed_dir, rank1_api.service.outputs_dir = self.original_dirs
        remove_workspace_temp_dir(self.temp_base)

    def test_root_endpoint_returns_welcome_message(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Welcome to CallInsights API")

    def test_health_endpoint_returns_ok_status(self) -> None:
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "service": "call-insights-api"})

    def test_cors_preflight_allows_frontend_origin(self) -> None:
        response = self.client.options(
            "/api/rank1/dashboard",
            headers={
                "Origin": "http://127.0.0.1:4173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "http://127.0.0.1:4173")

    def test_dashboard_endpoint_returns_overview_and_calls(self) -> None:
        response = self.client.get("/rank1/dashboard")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertIn("overview", payload)
        self.assertIn("issues", payload)
        self.assertIn("calls", payload)
        self.assertGreater(len(payload["calls"]), 0)

    def test_dashboard_endpoint_also_available_under_api_prefix(self) -> None:
        response = self.client.get("/api/rank1/dashboard")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertIn("overview", payload)
        self.assertIn("issues", payload)
        self.assertIn("calls", payload)

    def test_issue_detail_endpoint_returns_matching_issue(self) -> None:
        dashboard = self.client.get("/rank1/dashboard").json()
        issue_slug = dashboard["issues"][0]["slug"]
        response = self.client.get(f"/rank1/issues/{issue_slug}")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["issue"], dashboard["issues"][0]["issue"])
        self.assertIn("evidence_calls", payload)

    def test_issue_detail_endpoint_returns_404_for_unknown_issue(self) -> None:
        response = self.client.get("/rank1/issues/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Issue not found")

    def test_call_detail_endpoint_returns_matching_call(self) -> None:
        dashboard = self.client.get("/rank1/dashboard").json()
        call_id = dashboard["calls"][0]["call_id"]
        response = self.client.get(f"/rank1/calls/{call_id}")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["call_id"], call_id)
        self.assertIn("turns", payload)
        self.assertIn("segments", payload)

    def test_call_detail_endpoint_returns_404_for_unknown_call(self) -> None:
        response = self.client.get("/rank1/calls/CALL-9999")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Call not found")

    def test_run_endpoint_forces_pipeline_and_reports_artifacts(self) -> None:
        response = self.client.post("/rank1/run")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertGreater(payload["call_count"], 0)
        self.assertGreater(payload["segment_count"], 0)
        self.assertIn("triple_engine", payload["output_files"])

    def test_workspace_endpoint_returns_extended_payload(self) -> None:
        response = self.client.get("/api/rank1/workspace")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertIn("dashboard", payload)
        self.assertIn("pulse_insights", payload)
        self.assertIn("strategy_board", payload)
        self.assertIn("governance", payload)

    def test_solution_graph_endpoint_has_grounded_signal_counts(self) -> None:
        response = self.client.get("/api/rank1/solutions")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertGreater(payload["call_count"], 0)
        for cluster in payload["clusters"]:
            for signal in cluster["signals"]:
                self.assertEqual(signal["support"] + signal["comparison_count"], cluster["count"])
                self.assertEqual(signal["resolved"] + signal["other"], signal["support"])
                self.assertTrue(all(e["quotes"] for e in signal["examples"]))

    def test_alerts_endpoint_returns_persisted_alerts(self) -> None:
        response = self.client.get("/api/rank1/alerts")
        self.assertEqual(response.status_code, 200)
        self.assertIn("alerts", response.json())

    def test_rank_two_voice_intake_endpoint_redacts_text(self) -> None:
        response = self.client.post("/api/rank1/voice-transcripts", json={"transcript_text": "Customer: 801-555-0199", "source_reference": "sample-audio"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("[REDACTED_PHONE]", response.json()["transcript_text"])

    def test_strategy_create_and_update_endpoints_work(self) -> None:
        dashboard = self.client.get("/api/rank1/dashboard").json()
        issue_slug = dashboard["issues"][0]["slug"]

        create_response = self.client.post(
            "/api/rank1/strategies",
            json={
                "issue_slug": issue_slug,
                "title": "Reduce repeat confusion",
                "owner": "QA",
                "hypothesis": "Standardize agent framing earlier in the call.",
                "notes": "Seeded from API test",
                "kpi_focus": ["AHT", "FCR"],
                "evidence_call_ids": [dashboard["calls"][0]["call_id"]],
                "due_date": "2026-10-15",
            },
        )
        created = create_response.json()
        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(created["status"], "Proposed")
        self.assertEqual(created["due_date"], "2026-10-15")
        initiated_at = created["created_at"]

        update_response = self.client.patch(
            f"/api/rank1/strategies/{created['strategy_id']}",
            json={
                "title": "Updated API strategy",
                "owner": "Quality Operations",
                "hypothesis": "A clearer timeline should reduce repeat calls.",
                "notes": "Updated after reviewing additional evidence.",
                "kpi_focus": ["FCR", "Repeat Calls"],
                "status": "Accepted",
                "due_date": "2026-10-22",
                "created_at": "2000-01-01T00:00:00Z",
            },
        )
        updated = update_response.json()
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(updated["title"], "Updated API strategy")
        self.assertEqual(updated["owner"], "Quality Operations")
        self.assertEqual(updated["kpi_focus"], ["FCR", "Repeat Calls"])
        self.assertEqual(updated["status"], "Accepted")
        self.assertEqual(updated["due_date"], "2026-10-22")
        self.assertEqual(updated["created_at"], initiated_at)

        clear_response = self.client.patch(
            f"/api/rank1/strategies/{created['strategy_id']}",
            json={"due_date": None},
        )
        self.assertEqual(clear_response.status_code, 200)
        self.assertIsNone(clear_response.json()["due_date"])
        self.assertEqual(clear_response.json()["created_at"], initiated_at)

    def test_report_export_endpoint_returns_report_payload(self) -> None:
        response = self.client.post("/api/rank1/reports/export")
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertIn("report", payload)
        self.assertIn("issue_table", payload["report"])

    def test_report_pdf_endpoint_returns_downloadable_pdf(self) -> None:
        response = self.client.get("/api/rank1/reports/export.pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("content-type"), "application/pdf")
        self.assertIn("attachment; filename=", response.headers.get("content-disposition", ""))
        self.assertTrue(response.content.startswith(b"%PDF-1.4"))
        self.assertGreater(len(response.content), 200)

    def test_annotations_attach_to_graph_nodes_and_persist(self) -> None:
        graph = self.client.get("/api/rank1/knowledge-graph").json()
        issue_node = next(node for node in graph["nodes"] if node["kind"] == "issue")

        created = self.client.post(
            "/api/rank1/annotations",
            json={"node_id": issue_node["id"], "text": "#coaching-priority review this", "author": "QA"},
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.json()["node_id"], issue_node["id"])

        listed = self.client.get("/api/rank1/annotations", params={"node_id": issue_node["id"]}).json()["annotations"]
        self.assertEqual([item["text"] for item in listed], ["#coaching-priority review this"])
        self.assertEqual(self.client.get("/api/rank1/annotations", params={"node_id": "issue:none"}).json()["annotations"], [])

    def test_annotation_rejects_unknown_node_and_blank_text(self) -> None:
        missing = self.client.post("/api/rank1/annotations", json={"node_id": "issue:does-not-exist", "text": "x", "author": "QA"})
        self.assertEqual(missing.status_code, 404)
        graph = self.client.get("/api/rank1/knowledge-graph").json()
        blank = self.client.post("/api/rank1/annotations", json={"node_id": graph["nodes"][0]["id"], "text": "   ", "author": "QA"})
        self.assertEqual(blank.status_code, 422)

    def test_alerts_voice_intake_and_simulation_endpoints(self) -> None:
        self.assertIn("alerts", self.client.get("/api/rank1/alerts").json())
        intake = self.client.post(
            "/api/rank1/voice-transcripts",
            json={"transcript_text": "My payment still shows pending", "source_reference": "browser-microphone"},
        ).json()
        self.assertTrue(intake["redaction_applied"])
        simulated = self.client.post(
            "/api/rank1/simulate-call",
            json={"customer_text": intake["transcript_text"], "agent_response": "I understand. Next step, I will review the payment today."},
        ).json()
        self.assertIn(simulated["simulated_outcome"], {"resolved", "unresolved", "follow-up needed", "escalated", "callback requested"})
        self.assertIn("escalation_risk", simulated["risk"])


if __name__ == "__main__":
    unittest.main()
