export type PageKey = "results" | "compare-approaches" | "approach-matrix" | "approach-portfolio" | "overview" | "issues" | "calls" | "transcript-review" | "solutions" | "strategies" | "learning" | "model-approaches" | "ask-ci" | "live-command" | "field" | "governance" | "visual-lab" | "reports";

const PAGE_PATHS: Record<PageKey, string> = {
  results: "/results",
  "compare-approaches": "/compare-approaches",
  "approach-matrix": "/approach-matrix",
  "approach-portfolio": "/approach-portfolio",
  overview: "/",
  issues: "/issues",
  calls: "/calls",
  "transcript-review": "/transcript-review",
  solutions: "/solutions",
  strategies: "/strategies",
  learning: "/learning",
  "model-approaches": "/model-approaches",
  "ask-ci": "/ask-ci",
  "live-command": "/live-command",
  field: "/field",
  governance: "/governance",
  "visual-lab": "/visual-lab",
  reports: "/reports",
};

export const PAGE_META: Record<PageKey, { title: string; description: string }> = {
  "transcript-review": { title: "Call Review", description: "Review agent behavior and compare responses against the transcript." },
  "compare-approaches": {
    title: "Compare approaches",
    description: "Compare call outcomes for up to four agent behaviors.",
  },
  results: {
    title: "Issue Deep Dive",
    description: "Explore an issue, inspect agent approaches, and read supporting transcripts.",
  },
  "approach-matrix": {
    title: "Approach Effectiveness Matrix",
    description: "Compare approach outcomes across issues and inspect the evidence behind each signal.",
  },
  "approach-portfolio": {
    title: "Approach Portfolio",
    description: "Explore modeled adoption, consistency, and outcome impact to prioritize approaches.",
  },
  overview: {
    title: "Overview",
    description: "Executive view of call drivers, outcomes, sentiment movement, and active action plans.",
  },
  issues: {
    title: "Issues",
    description: "Track recurring customer problems, supporting evidence, and patterns across calls.",
  },
  calls: {
    title: "Calls",
    description: "Review representative calls, transcript details, and signal extraction for specific interactions.",
  },
  solutions: {
    title: "Story → Solution",
    description: "Compare response behaviors within an issue cluster, inspect evidence, and turn promising signals into a valid test.",
  },
  strategies: {
    title: "Action Plans",
    description: "Manage improvement plans, ownership, and progress against the issues driving performance.",
  },
  learning: {
    title: "Monitoring",
    description: "See refresh status, control checks, and the operating health of the analytics workflow.",
  },
  "model-approaches": {
    title: "Model Approaches",
    description: "Compare topic-mapping and agent-approach extraction methods on the same frozen benchmark.",
  },
  "ask-ci": {
    title: "Ask CI",
    description: "Use the assistant to find the right page, explain a metric, or navigate directly to supporting detail.",
  },
  "live-command": {
    title: "Live Incident Command",
    description: "Review active risks, briefings, and supporting evidence in the incident command center.",
  },
  field: {
    title: "Field Mode",
    description: "Phone-first issue field with camera-gated AR controls.",
  },
  governance: {
    title: "Governance",
    description: "Review architecture, evidence policy, and control surfaces in one governed workspace.",
  },
  "visual-lab": {
    title: "Visual Lab",
    description: "Design exploration workspace.",
  },
  reports: {
    title: "Reports",
    description: "Leadership-ready export package with totals, highlights, and issue-level reporting.",
  },
};

export const NAV_ITEMS: Array<[PageKey, string]> = [
  ["overview", "Overview"],
  ["results", "Issue Deep Dive"],
  ["compare-approaches", "Compare approaches"],
  ["approach-matrix", "Approach Effectiveness Matrix"],
  ["approach-portfolio", "Approach Portfolio"],
  ["issues", "Issues"],
  ["calls", "Calls"],
  ["transcript-review", "Call Review"],
  ["solutions", "Story → Solution"],
  ["strategies", "Action Plans"],
  ["learning", "Monitoring"],
  ["model-approaches", "Model Approaches"],
  ["ask-ci", "Ask CI"],
  ["live-command", "Live Command"],
  ["governance", "Governance"],
  ["reports", "Reports"],
];

export function pageFromPath(pathname: string): PageKey {
  const match = Object.entries(PAGE_PATHS).find(([, path]) => path === pathname);
  return (match?.[0] as PageKey | undefined) ?? "overview";
}

export function pathFromPage(page: PageKey): string {
  return PAGE_PATHS[page] ?? "/";
}
