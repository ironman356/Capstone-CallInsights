import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Mic, MessageSquareText, PhoneCall, SearchCheck, ShieldAlert } from "lucide-react";
import { api } from "../api";
import type { PageKey } from "../navigation";
import type { WorkspacePayload } from "../types";

type Props = { dashboard: WorkspacePayload["dashboard"]; onNavigate: (page: PageKey) => void };

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/* App home: quick actions, key numbers and the work queue, all read from the data the app is running on. */
export function StoryHome({ dashboard, onNavigate }: Props) {
  const investigator = useQuery({ queryKey: ["investigator-summary"], queryFn: api.getInvestigatorSummary, staleTime: Infinity, retry: false });
  const calls = dashboard.calls;
  const resolvedShare = calls.length ? calls.filter((c) => c.outcome === "resolved").length / calls.length : null;
  const issues = dashboard.issues.filter((i) => i.issue !== "Other");
  const behaviors = new Set(calls.flatMap((c) => c.behaviors)).size;
  const summary = investigator.data;

  const tiles = [
    { label: "Calls analysed", value: calls.length.toLocaleString(), note: "Masked SPS calls, Jan–Mar 2026" },
    { label: "Resolved", value: pct(resolvedShare), note: "In-call and no same-issue callback in 7 days" },
    { label: "Issues · behaviors", value: `${issues.length} · ${behaviors}`, note: "Discovered from the calls" },
    { label: "Risk model accuracy", value: summary ? pct(summary.metrics.accuracy) : "–", note: "On unseen March calls" },
    { label: "Compliance flags", value: summary ? String(summary.compliance_flags) : "–", note: "Assistance offered before asked" },
  ];

  return (
    <div className="ci-home">
      <section className="ci-home-head">
        <div>
          <h2>{greeting()}</h2>
          <p>Here is what is happening across your calls.</p>
        </div>
        <div className="ci-quick">
          <button type="button" className="primary-button" onClick={() => onNavigate("alex-talk")}><Mic size={16} /> Talk to Alex</button>
          <button type="button" className="ghost-button" onClick={() => onNavigate("investigator")}><SearchCheck size={16} /> Investigate a loan</button>
          <button type="button" className="ghost-button" onClick={() => onNavigate("alex-coach")}><MessageSquareText size={16} /> Coach a live call</button>
        </div>
      </section>

      <section className="ci-tiles">
        {tiles.map((t) => (
          <article key={t.label} className="ci-tile">
            <span>{t.label}</span>
            <strong>{t.value}</strong>
            <small>{t.note}</small>
          </article>
        ))}
      </section>

      <div className="ci-home-grid">
        <section className="ci-widget">
          <header><h3>Calls that derailed</h3><button type="button" className="ci-link" onClick={() => onNavigate("investigator")}>Open investigator <ArrowRight size={14} /></button></header>
          {summary ? (
            <ul className="ci-rows">
              {summary.top100.slice(0, 6).map((c) => (
                <li key={c.call_id}>
                  <button type="button" onClick={() => onNavigate("investigator")}>
                    <span className="main"><b>{c.loan_id ?? c.call_id}</b><small>{c.issues[0] ?? "Other"}{c.top_cause ? ` · ${c.top_cause}` : ""}</small></span>
                    {c.compliance ? <ShieldAlert size={15} className="flag" aria-label="Compliance flag" /> : null}
                    <span className="drop">{pct(c.peak_p)} → {pct(c.final_p)}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="ci-muted">Scores load from the real-data study on the SPS laptop.</p>}
        </section>

        <section className="ci-widget">
          <header><h3>Top issues</h3><button type="button" className="ci-link" onClick={() => onNavigate("issues")}>All issues <ArrowRight size={14} /></button></header>
          <ul className="ci-rows">
            {issues.slice(0, 6).map((issue) => {
              const resolved = issue.outcome_breakdown.resolved ?? 0;
              const rate = issue.count ? resolved / issue.count : 0;
              return (
                <li key={issue.slug}>
                  <button type="button" onClick={() => onNavigate("results")}>
                    <span className="main"><b>{issue.issue}</b><small>{issue.count.toLocaleString()} calls</small></span>
                    <span className="bar"><i style={{ width: `${Math.round(rate * 100)}%` }} /></span>
                    <span className="rate">{pct(rate)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="ci-widget ci-alex-widget">
          <img src="/brand/alex_bust.jpg" alt="Alex, the AI voice agent" />
          <div>
            <h3>Alex is ready</h3>
            <p>Ask a question out loud, get the approach that resolves calls like it, and see the evidence.</p>
            <div className="ci-quick">
              <button type="button" className="primary-button" onClick={() => onNavigate("alex-talk")}><Mic size={16} /> Talk to Alex</button>
              <button type="button" className="ghost-button" onClick={() => onNavigate("simulator")}><PhoneCall size={16} /> Simulate a call</button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
