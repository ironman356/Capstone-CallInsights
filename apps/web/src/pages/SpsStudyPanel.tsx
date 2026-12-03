import { useEffect, useState } from "react";
import { CheckCircle2, Database, MessageSquareQuote, ShieldAlert, Target, TrendingDown, TrendingUp } from "lucide-react";
import { api } from "../api";
import type { BehaviorVerdict, SpsStudy } from "../spsStudyTypes";

const VERDICT_STYLE: Record<BehaviorVerdict["verdict"], { label: string; color: string }> = {
  supported_positive: { label: "Replicated +", color: "#6ee7c8" },
  suggestive: { label: "Suggestive", color: "#ffc66b" },
  supported_negative: { label: "Replicated −", color: "#ff8b72" },
  no_reliable_effect: { label: "No reliable effect", color: "#8a99b5" },
};

const pct = (value: number | undefined) => (value === undefined ? "—" : `${(value * 100).toFixed(1)}%`);
const odds = (estimate: Partial<{ odds_ratio: number; or_ci: [number, number] }>) =>
  estimate.odds_ratio === undefined ? "—" : `${estimate.odds_ratio.toFixed(2)} [${estimate.or_ci?.[0]?.toFixed(2)}–${estimate.or_ci?.[1]?.toFixed(2)}]`;

export default function SpsStudyPanel() {
  const [study, setStudy] = useState<SpsStudy | null>(null);
  const [issue, setIssue] = useState<string>("");

  useEffect(() => {
    api.getSpsStudy().then(setStudy).catch(() => setStudy({ available: false, hint: "Study endpoint unavailable." }));
  }, []);

  if (!study) return null;
  if (!study.available) {
    return (
      <article className="panel-card model-notes-card">
        <div className="panel-heading"><div><p className="section-kicker">SPS report · aggregate findings</p><h3>Results from 10,000 historical calls</h3></div><Database size={19} /></div>
        <p>January–February: 5,973 calls for discovery. March: 4,027 held-out calls for replication. The issue-based coach was estimated to improve resolution by 6.9–9.7 percentage points in an offline evaluation, not a live pilot. Findings are observational and need prospective validation.</p>
      </article>
    );
  }

  const describe = study.describe!;
  const approaches = study.model_approaches ?? {};
  const playbook = study.playbook?.issues ?? [];
  const selected = playbook.find((item) => item.issue === issue) ?? playbook[0];

  return (
    <>
      <div className="model-hero panel-card">
        <div>
          <p className="section-kicker">Real SPS calls</p>
          <h3>What human agents do on calls that get resolved.</h3>
          <p>
            {describe.calls.toLocaleString()} masked SPS calls. Behaviors are found in the first 75% of agent turns only; the outcome is resolved in-call
            with no same-issue repeat contact within 7 days. Associations are estimated on {study.split?.discovery} calls and must hold again on{" "}
            {study.split?.replication} calls. They are adjusted for agent, issue and call difficulty, but they are still observational, not proven causes.
          </p>
        </div>
        <div className="model-hero-badge"><Target size={18} /><span>Resolved rate</span><strong>{pct(describe.resolved_rate)}</strong></div>
      </div>

      <div className="model-summary-grid">
        <article className="model-summary-card"><Database size={18} /><span>Calls</span><strong>{describe.calls.toLocaleString()}</strong><small>{study.split?.n_discovery} discovery / {study.split?.n_replication} replication</small></article>
        <article className="model-summary-card"><CheckCircle2 size={18} /><span>No same-issue repeat (7d)</span><strong>{pct(describe.fcr_7d_rate)}</strong><small>Objective repeat-contact outcome</small></article>
        <article className="model-summary-card"><TrendingUp size={18} /><span>Replicated behaviors</span><strong>{study.behavior_verdicts?.filter((v) => v.verdict === "supported_positive").length ?? 0}</strong><small>Adjusted OR CI &gt; 1 in both windows</small></article>
        <article className="model-summary-card"><ShieldAlert size={18} /><span>Issues</span><strong>{Object.keys(describe.issues).length}</strong><small>Taxonomy from SPS call reasons</small></article>
      </div>

      <article className="panel-card model-table-panel">
        <div className="panel-heading"><div><p className="section-kicker">Agent behaviors</p><h3>Adjusted odds of resolution (discovery → replication)</h3></div><TrendingUp size={19} /></div>
        <div className="model-table-scroll">
          <table className="model-results-table">
            <thead><tr><th>Behavior</th><th>Verdict</th><th>Prevalence</th><th>Odds ratio, Jan–Feb</th><th>Odds ratio, Mar</th></tr></thead>
            <tbody>
              {(study.behavior_verdicts ?? []).map((row) => (
                <tr key={row.behavior}>
                  <td><strong>{row.label}</strong><small>{row.behavior}</small></td>
                  <td><span className="model-family-pill" style={{ borderColor: VERDICT_STYLE[row.verdict].color, color: VERDICT_STYLE[row.verdict].color }}>{VERDICT_STYLE[row.verdict].label}</span></td>
                  <td>{pct(row.discovery.prevalence)}</td>
                  <td className="model-score-cell">{odds(row.discovery)}</td>
                  <td>{odds(row.replication)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      {(study.topic_approaches ?? []).length > 0 && (
        <article className="panel-card model-table-panel">
          <div className="panel-heading"><div><p className="section-kicker">Model approaches · topic · trained Jan–Feb, tested Mar</p><h3>Which issue is the customer calling about? (from their early turns)</h3></div><Target size={19} /></div>
          <div className="model-table-scroll">
            <table className="model-results-table">
              <thead><tr><th>Approach</th><th>Macro-F1</th><th>Accuracy</th><th>Runtime</th></tr></thead>
              <tbody>
                {study.topic_approaches!.map((row) => (
                  <tr key={row.id}>
                    <td><strong>{row.id}</strong> <small>{row.family}</small><small>{row.summary}</small></td>
                    <td className="model-score-cell">{row.macro_f1 === null ? "Not run" : pct(row.macro_f1)}</td>
                    <td>{row.accuracy === null ? "—" : pct(row.accuracy)}</td>
                    <td>{row.seconds === null ? "—" : `${row.seconds}s`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      )}

      <div className="model-dashboard-grid lower">
        {Object.entries(approaches).map(([target, rows]) => (
          <article className="panel-card model-table-panel" key={target}>
            <div className="panel-heading"><div><p className="section-kicker">Model approaches · trained Jan–Feb, tested Mar</p><h3>Predicting {target === "fcr_7d" ? "no same-issue repeat (7d)" : "resolution"}</h3></div><TrendingDown size={19} /></div>
            <table className="model-results-table">
              <thead><tr><th>Approach</th><th>AUC</th><th>PR-AUC</th><th>Brier</th><th>Bal. acc.</th></tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td><strong>{row.id}</strong> <small>{row.family}</small><small>{row.summary}</small></td>
                    <td className="model-score-cell">{row.auc?.toFixed(3) ?? "Not run"}</td>
                    <td>{row.pr_auc?.toFixed(3) ?? "—"}</td>
                    <td>{row.brier?.toFixed(3) ?? "—"}</td>
                    <td>{pct(row.balanced_accuracy ?? undefined)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
        ))}
      </div>

      {selected && (
        <article className="panel-card model-notes-card">
          <div className="panel-heading">
            <div><p className="section-kicker">Voice-agent playbook</p><h3>{selected.label}: {selected.calls} calls, {pct(selected.resolution_rate)} resolved</h3></div>
            <select value={selected.issue} onChange={(event) => setIssue(event.target.value)} aria-label="Issue">
              {playbook.map((item) => <option key={item.issue} value={item.issue}>{item.label} ({item.calls})</option>)}
            </select>
          </div>
          {selected.recommended_behaviors.length === 0 && <p>No behavior met the evidence bar for this issue.</p>}
          {selected.recommended_behaviors.map((rec) => (
            <div className="model-note" key={rec.behavior}>
              <span style={{ background: "#6ee7c8" }} />
              <div>
                <strong>{rec.label}: {pct(rec.rate_with)} resolved with vs {pct(rec.rate_without)} without (n={rec.n_with}, q={rec.q.toFixed(3)})</strong>
                {rec.examples.map((ex) => (
                  <p key={`${ex.call_id}-${ex.turn}`}><MessageSquareQuote size={13} /> “{ex.agent_said}” <small>{ex.call_id} · turn {ex.turn}</small></p>
                ))}
              </div>
            </div>
          ))}
          {selected.avoid.map((item) => (
            <div className="model-note" key={item.behavior}>
              <span style={{ background: "#ff8b72" }} />
              <div><strong>Watch: {item.label}</strong><p>{pct(item.rate_with)} resolved with vs {pct(item.rate_without)} without. This usually marks a harder call, not proof that the behavior causes failure.</p></div>
            </div>
          ))}
        </article>
      )}
    </>
  );
}
