export type OddsEstimate = { odds_ratio: number; or_ci: [number, number]; prevalence: number };

export type BehaviorVerdict = {
  behavior: string;
  label: string;
  verdict: "supported_positive" | "suggestive" | "supported_negative" | "no_reliable_effect";
  discovery: OddsEstimate;
  replication: Partial<OddsEstimate>;
};

export type ApproachResult = { id: string; family: string; summary: string; auc: number | null; pr_auc?: number | null; brier: number | null; balanced_accuracy: number | null; seconds?: number | null };

export type TopicApproachResult = { id: string; family: string; summary: string; macro_f1: number | null; accuracy: number | null; seconds: number | null };

export type PlaybookIssue = {
  issue: string;
  label: string;
  calls: number;
  resolution_rate: number;
  recommended_behaviors: Array<{ behavior: string; label: string; rate_with: number; rate_without: number; n_with: number; q: number; examples: Array<{ call_id: string; turn: number; agent_said: string }> }>;
  avoid: Array<{ behavior: string; label: string; rate_with: number; rate_without: number }>;
};

export type SpsStudy = {
  available: boolean;
  hint?: string;
  generated_at?: string;
  target?: string;
  split?: { discovery: string; replication: string; n_discovery: number; n_replication: number };
  labels?: Record<string, unknown>;
  describe?: { calls: number; outcomes: Record<string, number>; resolved_rate: number; fcr_7d_rate: number; issues: Record<string, number> };
  behavior_verdicts?: BehaviorVerdict[];
  model_approaches?: Record<string, ApproachResult[]>;
  topic_approaches?: TopicApproachResult[];
  playbook?: { target: string; issues: PlaybookIssue[] };
};
