import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps' / 'api'))
from app.services.sps.demo_coach import meta, recommend


def test_demo_coach_uses_illustrative_payoff_guidance():
    result = recommend([{'speaker': 'Customer', 'text': 'I need a payoff quote'}], 'llm')
    assert result['demo'] is True
    assert result['detected_issues'][0]['name'] == 'Payoff request'
    assert result['do'][0]['odds_ratio'] is None
    assert result['issue_mix'] is None


def test_demo_coach_meta_does_not_claim_real_outcomes():
    result = meta('observed')
    assert result['demo'] is True
    assert result['outcome'].startswith('Synthetic')
