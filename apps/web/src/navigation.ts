export type PageKey = "results" | "compare-approaches" | "approach-matrix" | "approach-portfolio" | "overview" | "issues" | "calls" | "solutions" | "strategies" | "learning" | "model-approaches" | "ask-ci" | "live-command" | "alex-agent" | "alex-coach" | "knowledge-graph" | "simulator" | "field" | "governance" | "visual-lab" | "reports" | "investigator" | "alex-talk";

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
  "alex-agent": "/alex-agent",
  "alex-coach": "/alex-coach",
  "knowledge-graph": "/knowledge-graph",
  simulator: "/simulator",
  field: "/field",
  governance: "/governance",
  "visual-lab": "/visual-lab",
  reports: "/reports",
  investigator: "/investigator",
  "alex-talk": "/talk-to-alex",
};

export function pageFromPath(pathname: string): PageKey {
  const match = Object.entries(PAGE_PATHS).find(([, path]) => path === pathname);
  return (match?.[0] as PageKey | undefined) ?? "overview";
}

export function pathFromPage(page: PageKey): string {
  return PAGE_PATHS[page] ?? "/";
}
