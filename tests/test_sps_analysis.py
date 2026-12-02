from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

os.environ.setdefault("ENVIRONMENT", "test")
API_ROOT = Path(__file__).resolve().parents[1] / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.services.sps import analysis  # noqa: E402
from app.services.sps.behaviors import extract_behaviors  # noqa: E402
from app.services.sps.issues import classify_reason  # noqa: E402
from app.services.sps.llm_labeler import _is_internal, build_prompt, parse_response  # noqa: E402
from app.services.sps.outcomes import combine, compute_signals  # noqa: E402


def call(reason="The customer called to request a payoff quote.", not_addressed="NA", followups=(), legs=1, leg=1, text=None):
    return {
        "call_id": "C1",
        "transcript_text": text or "Agent: Hello\nCustomer: I need a payoff quote\nAgent: I understand\nCustomer: Thank you, that helps",
        "metadata": {
            "sps_summary": {"reason": reason, "actions": "", "solutions": "", "not_addressed": not_addressed, "all_addressed": not_addressed == "NA"},
            "contact_history": {"followups": list(followups), "contact_legs": legs, "leg_index": leg, "prior_contacts_30d": 0, "followup_window_complete": True},
        },
    }


class IssueTests(unittest.TestCase):
    def test_specific_issues_win_over_generic_payment_language(self) -> None:
        self.assertEqual(classify_reason("Called about the foreclosure sale and a payment"), "foreclosure_legal")
        self.assertEqual(classify_reason("Wanted to confirm the payment was received"), "payment_confirmation")
        self.assertEqual(classify_reason("Escrow shortage after analysis"), "escrow")
        self.assertEqual(classify_reason("NA"), "other")


class OutcomeTests(unittest.TestCase):
    def test_resolved_without_same_issue_repeat(self) -> None:
        signals = compute_signals(call())
        self.assertEqual(signals["issue"], "payoff")
        self.assertTrue(combine(signals)["resolved"])

    def test_same_issue_repeat_is_not_resolved(self) -> None:
        followup = {"gap_hours": 30, "within_outcome_window": True, "reasons": ["Needs the payoff statement again"]}
        label = combine(compute_signals(call(followups=[followup])))
        self.assertFalse(label["resolved"])
        self.assertEqual(label["outcome"], "repeat_contact")

    def test_different_issue_repeat_does_not_count(self) -> None:
        followup = {"gap_hours": 30, "within_outcome_window": True, "reasons": ["Homeowner insurance policy question"]}
        self.assertTrue(combine(compute_signals(call(followups=[followup])))["fcr_7d"])

    def test_onward_transfer_is_escalated_even_if_llm_says_resolved(self) -> None:
        label = combine(compute_signals(call(legs=2, leg=1)), {"in_call_status": "resolved", "followup_same_issue": None})
        self.assertEqual(label["outcome"], "escalated")

    def test_llm_overrides_in_call_status(self) -> None:
        label = combine(compute_signals(call()), {"in_call_status": "unresolved", "followup_same_issue": None})
        self.assertEqual((label["outcome"], label["in_call_source"]), ("unresolved", "llm"))


class BehaviorTests(unittest.TestCase):
    def test_closing_and_late_turns_are_excluded(self) -> None:
        turns = [
            {"speaker": "Agent", "text": "I understand, let me verify your name."},
            {"speaker": "Customer", "text": "Sure."},
            {"speaker": "Agent", "text": "It will post within 3 business days."},
            {"speaker": "Customer", "text": "Ok."},
            {"speaker": "Agent", "text": "You're all set, have a great day."},
            {"speaker": "Customer", "text": "Bye."},
            {"speaker": "Agent", "text": "Does that make sense?"},
            {"speaker": "Customer", "text": "Yes."},
        ]
        result = extract_behaviors(turns)
        self.assertIn("empathy", result["behaviors"])
        self.assertIn("give_timeline", result["behaviors"])
        self.assertNotIn("check_understanding", result["behaviors"])  # last 25%
        self.assertEqual(result["evidence_turns"]["empathy"], [1])


class LlmLabelerTests(unittest.TestCase):
    def test_parse_and_validate(self) -> None:
        self.assertEqual(parse_response('x {"in_call_status": "Resolved", "followup_same_issue": "false"} y')["followup_same_issue"], False)
        self.assertIsNone(parse_response('{"in_call_status": "great"}'))
        self.assertIsNone(parse_response("no json"))

    def test_only_internal_endpoints(self) -> None:
        self.assertTrue(_is_internal("http://gpu01.sps.local:8000/v1"))
        self.assertTrue(_is_internal("http://10.18.1.5:8000/v1"))
        self.assertFalse(_is_internal("https://api.openai.com/v1"))

    def test_prompt_includes_followups(self) -> None:
        prompt = build_prompt(call(followups=[{"gap_hours": 5, "within_outcome_window": True, "reasons": ["payoff again"]}]))
        self.assertIn("5 hours later: payoff again", prompt)

    def test_prompt_is_transcript_only_and_trims_middle(self) -> None:
        prompt = build_prompt(call(not_addressed="still waiting on refund"))
        self.assertIn("Customer: I need a payoff quote", prompt)
        self.assertNotIn("still waiting on refund", prompt)  # summary withheld: independent judgment
        long_text = "\n".join(f"Agent: line {i} " + "x" * 80 for i in range(400))
        trimmed = build_prompt(call(text=long_text), max_chars=4000)
        self.assertIn("Agent: line 0 ", trimmed)
        self.assertIn("Agent: line 399 ", trimmed)
        self.assertIn("middle of call omitted", trimmed)
        self.assertLess(len(trimmed), 6000)


class StatsTests(unittest.TestCase):
    def test_wilson_and_bh(self) -> None:
        lo, hi = analysis.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        self.assertEqual(analysis.bh([0.01, 0.04, 0.03]), [0.03, 0.04, 0.04])

    def test_adjusted_effects_recover_planted_effect(self) -> None:
        rng = random.Random(0)
        rows = []
        for i in range(1200):
            helps = rng.random() < 0.5
            rows.append(
                {
                    "agent_id": f"A{i % 20}", "issue": "payoff", "month": "2026-02", "turn_count": 30,
                    "prior_contacts_30d": 0, "agent_word_share": 0.5,
                    "behaviors": ["give_timeline"] if helps else [],
                    "resolved": rng.random() < (0.7 if helps else 0.3),
                }
            )
        effects = analysis.adjusted_effects(rows, "resolved", boot=30)
        self.assertGreater(effects["give_timeline"]["or_ci"][0], 1.5)


if __name__ == "__main__":
    unittest.main()
