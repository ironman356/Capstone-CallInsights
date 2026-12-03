import type {
  AskCiChatResponse,
  CallDetail,
  IssueDetail,
  StrategyBoard,
  StrategyCreateInput,
  StrategyRecord,
  StrategyUpdateInput,
  WorkspacePayload,
} from "./types";
import type { Annotation, InsightAlert, KnowledgeGraph, SimulationResult, VoiceIntake } from "./insightTypes";

const API_ROOT = import.meta.env.VITE_API_ROOT ?? "/api/rank1";
export const isPublicDemo = import.meta.env.VITE_PUBLIC_DEMO === "true";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_ROOT}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    if (isPublicDemo && response.status === 403) {
      throw new Error("Changes cannot be saved in the public demo.");
    }
    const text = await response.text();
    throw new Error(text || `Request failed with ${response.status}`);
  }

  return (await response.json()) as T;
}

export interface ExportReportResponse {
  status: string;
  generated_at: string;
  report: WorkspacePayload["reports"];
}

export const api = {
  getAlerts: () => request<{ alerts: InsightAlert[] }>("/alerts"),
  dismissAlert: (alertId: string) => request<InsightAlert>(`/alerts/${encodeURIComponent(alertId)}/dismiss`, { method: "POST" }),
  getKnowledgeGraph: () => request<KnowledgeGraph>("/knowledge-graph"),
  getAnnotations: (nodeId?: string) =>
    request<{ annotations: Annotation[] }>(`/annotations${nodeId ? `?${new URLSearchParams({ node_id: nodeId })}` : ""}`),
  addAnnotation: (payload: { node_id: string; text: string; author: string }) =>
    request<Annotation>("/annotations", { method: "POST", body: JSON.stringify(payload) }),
  intakeVoiceTranscript: (transcript_text: string, source_reference: string) =>
    request<VoiceIntake>("/voice-transcripts", { method: "POST", body: JSON.stringify({ transcript_text, source_reference }) }),
  simulateCall: (customer_text: string, agent_response: string) =>
    request<SimulationResult>("/simulate-call", { method: "POST", body: JSON.stringify({ customer_text, agent_response }) }),
  getCoachMeta: (label: import("./coachTypes").CoachLabel) => request<import("./coachTypes").CoachMeta>(`/sps-coach/meta?${new URLSearchParams({ label })}`),
  coachRecommend: (turns: import("./coachTypes").CoachTurn[], label: import("./coachTypes").CoachLabel) =>
    request<import("./coachTypes").CoachRecommendation>("/sps-coach/recommend", { method: "POST", body: JSON.stringify({ turns, label }) }),
  getSpsStudy: () => request<import("./spsStudyTypes").SpsStudy>("/sps-study"),
  getModelApproaches: () => request<import("./investigatorTypes").ModelApproachesReport>("/model-approaches"),
  getInvestigatorSummary: () => request<import("./investigatorTypes").InvestigatorSummary>("/loan-investigator/summary"),
  getInvestigatorCall: (callId: string) => request<import("./investigatorTypes").InvestigatorCall>(`/loan-investigator/calls/${encodeURIComponent(callId)}`),
  getInvestigatorLoan: (loanId: string) =>
    request<{ loan_id: string; calls: import("./investigatorTypes").InvestigatorCallCard[] }>(`/loan-investigator/loans/${encodeURIComponent(loanId)}`),
  getRandomInvestigatorCall: (unresolvedOnly: boolean) =>
    request<{ call_id: string; loan_id: string }>(`/loan-investigator/random?unresolved_only=${unresolvedOnly}`),
  getSolutions: () => request<import("./solutionTypes").DiscoveryReport>("/solutions"),
  getScriptExperiments: () => request<{ experiments: import("./solutionTypes").ScriptExperiment[] }>("/script-experiments"),
  createScriptExperiment: (issue_slug: string) => request<import("./solutionTypes").ScriptExperiment>("/script-experiments", { method: "POST", body: JSON.stringify({ issue_slug }) }),
  assignScript: (id: string, unit_id: string) => request<import("./solutionTypes").ScriptAssignment>(`/script-experiments/${id}/assignments`, { method: "POST", body: JSON.stringify({ unit_id }) }),
  recordScriptOutcome: (id: string, assignment: string, payload: { resolved: boolean; repeat_contact_7d: boolean; delivered: boolean; source_reference: string }) => request<import("./solutionTypes").ScriptExperiment>(`/script-experiments/${id}/assignments/${assignment}/outcome`, { method: "POST", body: JSON.stringify(payload) }),
  getWorkspace: () => request<WorkspacePayload>("/workspace"),
  askCiChat: (payload: { question: string; current_page?: string; history?: Array<{ role: string; text: string }> }) =>
    request<AskCiChatResponse>("/ask-ci/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getIssue: (issueSlug: string) => request<IssueDetail>(`/issues/${issueSlug}`),
  getCall: (callId: string) => request<CallDetail>(`/calls/${callId}`),
  getCommonPhrases: (issue: string, approach: string) =>
    request<{ call_count: number; phrases: Array<{ text: string; speaker: string; call_ids: string[] }> }>(
      `/common-phrases?${new URLSearchParams({ issue, approach })}`,
    ),
  getStrategies: () => request<StrategyBoard>("/strategies"),
  createStrategy: (payload: StrategyCreateInput) =>
    request<StrategyRecord>("/strategies", {
      method: "POST",
      body: JSON.stringify({ ...payload, due_date: payload.due_date || null }),
    }),
  updateStrategy: (strategyId: string, payload: StrategyUpdateInput) =>
    request<StrategyRecord>(`/strategies/${strategyId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteStrategy: (strategyId: string) =>
    request<StrategyRecord>(`/strategies/${strategyId}`, {
      method: "DELETE",
    }),
  rerunPipeline: () =>
    request<{ status: string; call_count: number; segment_count: number; output_files: Record<string, string> }>(
      "/run",
      { method: "POST" },
    ),
  recalibrate: () => request<WorkspacePayload>("/recalibrate", { method: "POST" }),
  exportReport: () => request<ExportReportResponse>("/reports/export", { method: "POST" }),
  downloadReportPdf: async () => {
    const url = `${API_ROOT}/reports/export.pdf`;
    const filename = "call-insights-report.pdf";
    const response = await fetch(url);

    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || `Request failed with ${response.status}`);
    }

    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement("a");

    try {
      anchor.href = objectUrl;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      return filename;
    } finally {
      anchor.remove();
      URL.revokeObjectURL(objectUrl);
    }
  },
};
