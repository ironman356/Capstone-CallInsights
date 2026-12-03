"""Offline, synthetic coaching for local demonstrations; never substitutes for SPS inference."""

ISSUES = [
    (0, 'Payoff request', ('payoff', 'refinanc', 'closing')),
    (1, 'Escrow or insurance', ('escrow', 'insurance', 'tax')),
    (2, 'Late fee', ('late fee', 'late charge')),
    (3, 'Payment question', ('payment', 'autopay', 'paid')),
]

def meta(label):
    return {'demo': True, 'label': label, 'outcome': 'Synthetic demonstration only; no measured outcome',
            'grouping': None, 'named_by_llm': False, 'issues': [
                {'issue_id': i, 'name': name, 'description': 'Illustrative local category', 'calls': 0}
                for i, name, _ in ISSUES], 'behaviors': [], 'mixes': [], 'overall': {}}

def recommend(turns, label):
    text = ' '.join(t['text'].lower() for t in turns if t['speaker'] == 'Customer')
    matched = next(((i, name) for i, name, words in ISSUES if any(word in text for word in words)), (4, 'General servicing question'))
    line = "I understand your concern. Let me review the details and explain the next step."
    behavior = {'type_id': 0, 'name': 'Clarify the request and next step',
                'description': 'Demonstration guidance; confirm account details and policy with a human.',
                'verdict': 'illustrative', 'odds_ratio': None, 'or_ci': None, 'replication_odds_ratio': None,
                'scope': 'overall', 'already_used': False, 'used_at_turn': None, 'example': line}
    return {'demo': True, 'label': label, 'guardrails': [],
            'detected_issues': [{'issue_id': matched[0], 'name': matched[1], 'probability': 1.0}],
            'issue_mix': None, 'do': [behavior], 'avoid': [], 'suggested_line': line,
            'suggested_behavior': behavior['name'], 'used_behaviors': []}
