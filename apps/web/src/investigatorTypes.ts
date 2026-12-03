export type CausalEffect = { verdict: string; effect_pts: number; ci_pts: number[]; replication_pts: number };

export type DerailCause = {
  feature: string;
  kind: "behavior" | "cue" | string;
  id: string | number;
  label: string;
  description?: string;
  speaker?: string;
  actionable?: boolean;
  causal?: CausalEffect | null;
  log_odds: number;
};

export type ComplianceFlag = { turn: number; rule: string; guidance: string };

export type InvestigatorCallCard = {
  call_id: string;
  loan_id: string | null;
  month: string;
  split: "train" | "test";
  resolved: boolean;
  turns: number;
  final_p: number;
  start_p: number;
  peak_p: number;
  slide: number;
  drop: number;
  derail_turn: number | null;
  issues: string[];
  compliance: boolean;
  top_cause?: string | null;
};

export type InvestigatorWeight = {
  feature: string;
  kind: string;
  label: string;
  log_odds_per_unit: number;
  causal?: CausalEffect | null;
};

export type InvestigatorSummary = {
  label: string;
  outcome: string;
  method: string;
  metrics: {
    test_calls: number;
    train_calls: number;
    auc_by_progress: Record<string, number>;
    auc_train_oof: number;
    threshold: number;
    accuracy: number;
    balanced_accuracy: number;
    precision_unresolved: number | null;
    recall_unresolved: number;
    brier: number;
    base_rate: number;
    max_calibration_gap: number;
    mean_calibration_gap: number;
  };
  calibration: Array<{ predicted: number; actual: number; calls: number }>;
  histogram: { bins: number; resolved: number[]; unresolved: number[] };
  validation: {
    test_calls_flagged: number;
    unresolved_rate_flagged: number | null;
    unresolved_rate_not_flagged: number | null;
    rule: string;
    by_starting_risk: Array<{ start_from: number; start_to: number; derailed_calls: number; unresolved_if_derailed: number | null; other_calls: number; unresolved_if_not: number | null }>;
  };
  acm_comparison: { acm_max_gap: number; ours_max_gap: number; note: string };
  weights: InvestigatorWeight[];
  compliance_flags: number;
  top100: InvestigatorCallCard[];
  loan_count: number;
  call_count: number;
};

export type InvestigatorCall = InvestigatorCallCard & {
  p: number[];
  causes: DerailCause[];
  compliance: ComplianceFlag | null;
  issue_base_rates: Record<string, number | null>;
  transcript: Array<{ speaker: string; text: string }>;
  behavior_turns: Record<string, number>;
  outcome_label: string;
  llm_in_call_status: string | null;
  same_issue_callback_7d: boolean | null;
  sps_summary: { reason?: string; not_addressed?: string; all_addressed?: boolean } | null;
  contact_history: {
    prior_contacts_30d?: number;
    days_since_prior_contact?: number | null;
    contact_legs?: number;
    followups?: Array<{ gap_hours: number; within_outcome_window: boolean; reasons: string[] }>;
  } | null;
  loan_calls: InvestigatorCallCard[];
  percentile_all: number;
  percentile_same_issue: number | null;
  threshold: number;
  masking: string;
};

export type ModelApproachesReport = {
  available: boolean;
  split?: { train: number; test: number };
  topic?: Array<{ id: string; family: string; summary: string; macro_f1: number; accuracy: number; seconds: number | null; candidate_recall_at_k?: number }>;
  outcome?: Record<string, Array<{ id: string; family: string; summary: string; auc: number; pr_auc: number; brier: number; balanced_accuracy: number; seconds: number | null }>>;
};
