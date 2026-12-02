import { useEffect, useRef, useState } from "react";
import { Menu, X } from "lucide-react";
import { NAV_ITEMS, PAGE_META, type PageKey } from "../navigation";

export interface WorkspaceSidebarProps {
  page: PageKey;
  theme: "light" | "dark";
  onNavigate: (page: PageKey) => void;
  onToggleTheme: () => void;
  summary?: { topIssue: string; openActionPlans: number; generatedAt: string };
}

export default function WorkspaceSidebar({ page, theme, onNavigate, onToggleTheme, summary }: WorkspaceSidebarProps) {
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  useEffect(() => setOpen(false), [page]);
  return <aside className="dashboard-sidebar" onKeyDown={(event) => {
    if (event.key === "Escape" && open) { setOpen(false); toggleRef.current?.focus(); }
  }}>
    <div className="brand-block">
      <h1><img className="brand-logo" src={`${import.meta.env.BASE_URL}call-insights-logo.svg`} alt="" width="32" height="32" />Call Insights</h1>
      <button ref={toggleRef} type="button" className="ghost-button navigation-toggle" aria-expanded={open} aria-controls="workspace-navigation" onClick={() => setOpen(!open)}>{open ? <X size={18} /> : <Menu size={18} />}{open ? "Close menu" : "Menu"}</button>
    </div>
    <div id="workspace-navigation" className={`sidebar-navigation ${open ? "is-open" : ""}`}>
      <nav className="dashboard-nav" aria-label="Main navigation">
        {NAV_ITEMS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={`nav-card ${page === key ? "active" : ""}`}
            aria-current={page === key ? "page" : undefined}
            aria-labelledby={`nav-label-${key}`}
            aria-describedby={`nav-description-${key}`}
            title={PAGE_META[key].description}
            onClick={() => {
              onNavigate(key);
              setOpen(false);
              if (toggleRef.current?.offsetParent) toggleRef.current.focus();
            }}
          >
            <strong id={`nav-label-${key}`}>{label}</strong>
            <span id={`nav-description-${key}`} className="nav-description">{PAGE_META[key].description}</span>
          </button>
        ))}
      </nav>
      <div className="sidebar-footer">
        {summary && <div className="sidebar-summary">
          <div className="sidebar-summary-row"><span>Top issue</span><strong>{summary.topIssue}</strong></div>
          <div className="sidebar-summary-row"><span>Open action plans</span><strong>{summary.openActionPlans}</strong></div>
          <div className="sidebar-summary-row"><span>Last refresh</span><strong><time dateTime={summary.generatedAt} title={summary.generatedAt}>{new Date(summary.generatedAt).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</time></strong></div>
        </div>}
        <div className="sidebar-controls"><button type="button" className="ghost-button" onClick={onToggleTheme}>{theme === "dark" ? "Switch to light" : "Switch to dark"}</button></div>
      </div>
    </div>
  </aside>;
}
