export type PageKey = "results" | "compare-approaches" | "approach-matrix" | "approach-portfolio" | "overview" | "issues" | "calls" | "solutions" | "strategies" | "learning" | "model-approaches" | "ask-ci" | "live-command" | "field" | "governance" | "visual-lab" | "reports";

const PAGE_PATHS: Record<PageKey, string> = {
  results: "/results",
  "compare-approaches": "/compare-approaches",
  "approach-matrix": "/approach-matrix",
  "approach-portfolio": "/approach-portfolio",
  overview: "/",
  issues: "/issues",
  calls: "/calls",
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

export const NAV_ITEMS: Array<[PageKey, string]> = [
  ["overview", "Overview"],
  ["results", "Issue Deep Dive"],
  ["compare-approaches", "Compare approaches"],
  ["approach-matrix", "Approach Effectiveness Matrix"],
  ["approach-portfolio", "Approach Portfolio"],
  ["issues", "Issues"],
  ["calls", "Calls"],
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
