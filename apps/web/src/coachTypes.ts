export type CoachLabel = "llm" | "observed";

export interface CoachTurn {
  speaker: "Agent" | "Customer";
  text: string;
}

export interface CoachDo {
  type_id: number;
  name: string;
  description: string;
  verdict: string;
  odds_ratio: number | null;
  or_ci: [number, number] | null;
  replication_odds_ratio: number | null;
  scope: "issue_mix" | "overall";
  already_used: boolean;
  used_at_turn: number | null;
  example: string | null;
}

export interface CoachAvoid {
  type_id: number;
  name: string;
  description: string;
  verdict: string;
  actionable: boolean;
  odds_ratio: number | null;
  or_ci: [number, number] | null;
  already_used: boolean;
  used_at_turn: number | null;
}

export interface CoachGuardrail {
  rule: string;
  state: "do_not_offer" | "customer_asked";
  message: string;
  options: string[];
  violation: boolean;
}

export interface CoachRecommendation {
  demo?: boolean;
  label: CoachLabel;
  guardrails?: CoachGuardrail[];
  detected_issues: Array<{ issue_id: number; name: string; probability: number }>;
  issue_mix: { issues: number[]; names: string[]; calls: number; resolved_rate: number } | null;
  do: CoachDo[];
  avoid: CoachAvoid[];
  suggested_line: string | null;
  suggested_behavior: string | null;
  used_behaviors: Array<{ type_id: number; name: string; turn: number }>;
}

export interface CoachMeta {
  demo?: boolean;
  label: CoachLabel;
  outcome: string;
  grouping: { approach: string; k: number } | null;
  named_by_llm: boolean;
  issue_detector?: { model: string; march_held_out: { macro_f1: number; samples_f1: number } };
  issues: Array<{ issue_id: number; name: string; description: string; calls: number }>;
  behaviors: Array<{ type_id: number; name: string; description: string; actionable: boolean; note: string; call_coverage: number }>;
  mixes: Array<{ issues: number[]; calls: number; resolved_rate: number }>;
}
