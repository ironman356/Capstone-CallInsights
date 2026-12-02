from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("ENVIRONMENT", "test")
REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.services.sps.study import mask_text, parse_summary, prepare_study, pseudonym  # noqa: E402

TRANSCRIPT = "\n".join(
    [
        "Agent: Thank you for calling, how can I help?",
        "Customer: My payment still shows pending.",
        "Agent: Can you confirm the loan number?",
        "Customer: It is 0012345678.",
        "Agent: I see the payment, it will post tomorrow.",
        "Customer: Okay, that helps, thank you.",
    ]
)


def summary(reason: str, not_addressed: str = "NA") -> str:
    return json.dumps(
        {
            "Reason for the call": reason,
            "Actions taken by the Agent": "Reviewed payment history.",
            "Solutions offered by the Agent": "Explained posting timeline.",
            "Customer issues not yet addressed": not_addressed,
        }
    )


def row(log_id: int, loan: str, when: str, *, sample: bool, reason: str = "Payment pending", not_addressed: str = "NA", text: str = TRANSCRIPT) -> dict:
    return {
        "transcription_log_id": log_id,
        "loan_no": loan,
        "created_by": "agent.one",
        "created_date": when,
        "is_sample": sample,
        "transcript_text": text if sample else None,
        "summary": summary(reason, not_addressed),
        "data_end": "2026-04-10T12:00:00",
    }


class MaskingTests(unittest.TestCase):
    def test_masks_identifiers_but_keeps_amounts(self) -> None:
        masked = mask_text("Loan 0012345678, call 801-555-1234, email a.b@x.com, owe $1,234.56, ssn 123-45-6789")
        self.assertNotIn("0012345678", masked)
        self.assertIn("[PHONE]", masked)
        self.assertIn("[EMAIL]", masked)
        self.assertIn("[SSN]", masked)
        self.assertIn("$1,234.56", masked)

    def test_masks_last_four_but_keeps_years_and_amounts(self) -> None:
        masked = mask_text("last four 4821, in 2026 I paid $1500 or 1500 dollars")
        self.assertNotIn("4821", masked)
        self.assertIn("2026", masked)
        self.assertIn("$1500", masked)
        self.assertIn("1500 dollars", masked)

    def test_masks_spelled_digits_and_addresses(self) -> None:
        self.assertIn("[NUM]", mask_text("it is one two three four five six"))
        self.assertIn("[ADDRESS]", mask_text("I live at 1234 North Maple Street now"))

    def test_pseudonym_is_stable_and_salted(self) -> None:
        self.assertEqual(pseudonym("L", "123", "s1"), pseudonym("L", " 123 ", "s1"))
        self.assertNotEqual(pseudonym("L", "123", "s1"), pseudonym("L", "123", "s2"))
        self.assertIsNone(pseudonym("L", "", "s1"))


class SummaryTests(unittest.TestCase):
    def test_parses_sps_summary_fields(self) -> None:
        parsed = parse_summary(summary("Escrow shortage", "Customer still wants a refund"))
        self.assertTrue(parsed["available"])
        self.assertEqual(parsed["reason"], "Escrow shortage")
        self.assertFalse(parsed["all_addressed"])
        self.assertTrue(parse_summary(summary("x", "NA"))["all_addressed"])

    def test_no_summary_and_garbage(self) -> None:
        self.assertFalse(parse_summary('{"No Summary Available": "too short"}')["available"])
        self.assertFalse(parse_summary("not json")["available"])


class PrepareStudyTests(unittest.TestCase):
    def test_contacts_followups_and_privacy(self) -> None:
        rows = [
            row(1, "L1", "2026-02-01T10:00:00", sample=True),
            row(2, "L1", "2026-02-01T10:10:00", sample=False, reason="Transferred leg"),  # same contact
            row(3, "L1", "2026-02-04T09:00:00", sample=False, reason="Payment still pending"),  # repeat in 7d
            row(4, "L1", "2026-01-20T09:00:00", sample=False, reason="Earlier call"),  # prior contact
            row(5, "L2", "2026-04-08T09:00:00", sample=True),  # window runs past data end
            row(6, "L3", "2026-02-01T09:00:00", sample=True, text="Agent: hi\nCustomer: hi"),  # too short
        ]
        records, manifest = prepare_study(rows, salt="test-salt", target=10)
        self.assertEqual(len(records), 2)
        self.assertEqual(manifest["drops"]["under_6_turns"], 1)
        first = next(r for r in records if r["timestamp_start"].startswith("2026-02-01"))
        history = first["metadata"]["contact_history"]
        self.assertEqual(history["contact_legs"], 2)
        self.assertEqual(history["prior_contacts_30d"], 1)
        self.assertTrue(history["followup_window_complete"])
        self.assertTrue(history["any_contact_within_window"])
        self.assertEqual(history["followups"][0]["reasons"], ["Payment still pending"])
        late = next(r for r in records if r["timestamp_start"].startswith("2026-04-08"))
        self.assertFalse(late["metadata"]["contact_history"]["followup_window_complete"])
        blob = json.dumps(records)
        for secret in ("L1", "agent.one", "0012345678"):
            self.assertNotIn(f'"{secret}"', blob)
        self.assertNotIn("0012345678", blob)
        self.assertIn("Customer: My payment still shows pending.", first["transcript_text"])

    def test_target_selection_is_deterministic(self) -> None:
        rows = [row(i, f"L{i}", "2026-02-01T10:00:00", sample=True) for i in range(1, 21)]
        a, _ = prepare_study(rows, salt="s", target=5)
        b, _ = prepare_study(list(reversed(rows)), salt="s", target=5)
        self.assertEqual(sorted(r["call_id"] for r in a), sorted(r["call_id"] for r in b))


if __name__ == "__main__":
    unittest.main()
