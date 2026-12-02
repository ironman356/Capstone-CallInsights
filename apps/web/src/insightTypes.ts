// Response shapes for the alert, knowledge-graph, annotation, voice-intake and simulation endpoints.

export interface InsightAlert {
  alert_id: string;
  severity: string;
  title: string;
  summary: string;
  evidence_call_ids: string[];
  dismissed: boolean;
  dismissed_at?: string;
}

export interface GraphNode {
  id: string;
  kind: "call" | "issue" | "behavior";
  label: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: "has_issue" | "shows_behavior";
}

export interface KnowledgeGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface Annotation {
  annotation_id: string;
  node_id: string;
  text: string;
  author: string;
}

export interface VoiceIntake {
  source_type: string;
  source_reference: string;
  transcript_text: string;
  redaction_applied: boolean;
}

export interface SimulationResult {
  simulated_outcome: string;
  behaviors: string[];
  sentiment: { opening: number; mid: number; closing: number; shift: number };
  risk: { escalation_risk: number; repeat_contact_risk: number; rules: string[] };
}
