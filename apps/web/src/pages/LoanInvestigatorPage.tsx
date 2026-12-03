import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Dice5, Info, Search, ShieldAlert, TrendingDown } from "lucide-react";
import { api, isPublicDemo } from "../api";
import type { DerailCause, InvestigatorCall, InvestigatorCallCard, InvestigatorSummary } from "../investigatorTypes";
import "./investigator.css";

const GOOD = "#2f6fd8";
const BAD = "#c2417f";
const pct = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? "–" : `${(v * 100).toFixed(digits)}%`);
const pts = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(1)} pts`;

function verdictText(verdict: string) {
  return verdict.replace(/_/g, " ").replace("supported", "Supported").replace("suggestive", "Suggestive").replace("no reliable effect", "No reliable effect");
}

/* ------------------------------------------------------------------ risk trace (resolution chance after every turn) */

function RiskTrace({ call, onPickTurn }: { call: InvestigatorCall; onPickTurn: (turn: number) => void }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 860, H = 260, L = 46, R = 16, T = 18, B = 34;
  const n = call.p.length;
  const x = (turn: number) => L + ((turn - 1) / Math.max(n - 1, 1)) * (W - L - R);
  const y = (p: number) => T + (1 - p) * (H - T - B);
  const path = call.p.map((p, i) => `${i ? "L" : "M"}${x(i + 1).toFixed(1)},${y(p).toFixed(1)}`).join(" ");
  const markers = Object.entries(call.behavior_turns).filter(([, t]) => t >= 1 && t <= n);
  const causeLabels = new Set(call.causes.map((c) => c.label));
  return (
    <div className="inv-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Predicted chance this call ends resolved, after every turn"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const box = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = ((e.clientX - box.left) / box.width) * W;
          const turn = Math.round(((px - L) / (W - L - R)) * (n - 1)) + 1;
          setHover(Math.min(n, Math.max(1, turn)));
        }}
        onClick={() => hover && onPickTurn(hover)}>
        {[0, 0.25, 0.5, 0.75, 1].map((g) => (
          <g key={g}>
            <line x1={L} x2={W - R} y1={y(g)} y2={y(g)} className="inv-grid" />
            <text x={L - 8} y={y(g) + 4} textAnchor="end" className="inv-axis">{g * 100}%</text>
          </g>
        ))}
        <line x1={L} x2={W - R} y1={y(call.threshold)} y2={y(call.threshold)} className="inv-threshold" />
        <text x={W - R} y={y(call.threshold) - 6} textAnchor="end" className="inv-axis">threshold {pct(call.threshold)}</text>
        {call.derail_turn ? (
          <g>
            <rect x={x(call.derail_turn) - 7} width={14} y={T} height={H - T - B} fill={BAD} opacity={0.12} rx={4} />
            <text x={x(call.derail_turn)} y={T - 4} textAnchor="middle" className="inv-derail-label">derailed · turn {call.derail_turn}</text>
          </g>
        ) : null}
        <path d={path} fill="none" stroke={GOOD} strokeWidth={2.5} strokeLinejoin="round" />
        {markers.map(([name, t]) => (
          <circle key={name} cx={x(t)} cy={y(call.p[t - 1])} r={causeLabels.has(name) ? 6 : 4.5}
            fill={causeLabels.has(name) ? BAD : "#fff"} stroke={causeLabels.has(name) ? "#fff" : GOOD} strokeWidth={2}>
            <title>{`Turn ${t}: ${name}`}</title>
          </circle>
        ))}
        {hover ? (
          <g pointerEvents="none">
            <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} className="inv-crosshair" />
            <circle cx={x(hover)} cy={y(call.p[hover - 1])} r={5} fill={GOOD} stroke="#fff" strokeWidth={2} />
          </g>
        ) : null}
        <text x={L} y={H - 8} className="inv-axis">turn 1</text>
        <text x={W - R} y={H - 8} textAnchor="end" className="inv-axis">turn {n}</text>
      </svg>
      <div className="inv-chart-foot">
        {hover ? (
          <span><strong>Turn {hover}</strong> · {call.transcript[hover - 1]?.speaker ?? ""} · chance of resolution {pct(call.p[hover - 1])} · click to jump to it</span>
        ) : (
          <span className="inv-legend">
            <i style={{ background: GOOD }} /> Chance this call ends resolved
            <i className="ring" /> Agent behavior first used
            <i style={{ background: BAD }} /> Behavior blamed for the drop
          </span>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ distribution of end-of-call scores (March) */

function Distribution({ summary, value }: { summary: InvestigatorSummary; value: number }) {
  const W = 420, H = 190, L = 10, R = 10, T = 14, B = 26;
  const { resolved, unresolved, bins } = summary.histogram;
  const max = Math.max(...resolved, ...unresolved, 1);
  const bw = (W - L - R) / bins;
  const mid = T + (H - T - B) / 2;
  const half = (H - T - B) / 2 - 4;
  const xv = (p: number) => L + p * (W - L - R);
  return (
    <div className="inv-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="End-of-call scores for resolved and unresolved March calls">
        {resolved.map((c, i) => <rect key={`r${i}`} x={L + i * bw + 1} width={bw - 2} y={mid - (c / max) * half - 1} height={(c / max) * half} rx={2} fill={GOOD}><title>{`${c} resolved calls scored ${i * 5}-${i * 5 + 5}%`}</title></rect>)}
        {unresolved.map((c, i) => <rect key={`u${i}`} x={L + i * bw + 1} width={bw - 2} y={mid + 1} height={(c / max) * half} rx={2} fill={BAD}><title>{`${c} unresolved calls scored ${i * 5}-${i * 5 + 5}%`}</title></rect>)}
        <line x1={L} x2={W - R} y1={mid} y2={mid} stroke="#c9cfe3" />
        <line x1={xv(summary.metrics.threshold)} x2={xv(summary.metrics.threshold)} y1={T} y2={H - B} className="inv-threshold" />
        <line x1={xv(value)} x2={xv(value)} y1={T - 4} y2={H - B} stroke="#1d2659" strokeWidth={2.5} />
        <text x={xv(value)} y={T - 4} textAnchor={value > 0.8 ? "end" : "start"} dx={value > 0.8 ? -4 : 4} className="inv-axis strong">this call {pct(value)}</text>
        <text x={L} y={H - 8} className="inv-axis">0%</text>
        <text x={W - R} y={H - 8} textAnchor="end" className="inv-axis">100%</text>
      </svg>
      <div className="inv-chart-foot"><span className="inv-legend"><i style={{ background: GOOD }} /> Resolved (above line) <i style={{ background: BAD }} /> Not resolved (below) <i className="dash" /> Threshold</span></div>
    </div>
  );
}

/* ------------------------------------------------------------------ calibration (predicted vs actual, ACM 8% band) */

function Calibration({ summary }: { summary: InvestigatorSummary }) {
  const S = 220, P = 30;
  const s = (v: number) => P + v * (S - 2 * P);
  const band = summary.acm_comparison.acm_max_gap;
  const within = summary.calibration.filter((b) => Math.abs(b.actual - b.predicted) <= band).length;
  return (
    <div className="inv-calib">
      <svg viewBox={`0 0 ${S} ${S}`} role="img" aria-label="Predicted versus actual resolution rate for ten groups of March calls">
        <polygon points={`${s(0)},${S - s(band)} ${s(1 - band)},${S - s(1)} ${s(1)},${S - s(1)} ${s(1)},${S - s(1 - band)} ${s(band)},${S - s(0)} ${s(0)},${S - s(0)}`} fill="#ddf5f3" />
        <line x1={s(0)} y1={S - s(0)} x2={s(1)} y2={S - s(1)} stroke="#9aa3c7" strokeDasharray="4 4" />
        {summary.calibration.map((b, i) => (
          <circle key={i} cx={s(b.predicted)} cy={S - s(b.actual)} r={5} fill={Math.abs(b.actual - b.predicted) <= band ? GOOD : BAD} stroke="#fff" strokeWidth={1.5}>
            <title>{`Group ${i + 1}: predicted ${pct(b.predicted, 1)}, actual ${pct(b.actual, 1)} (${b.calls} calls)`}</title>
          </circle>
        ))}
        <text x={S / 2} y={S - 6} textAnchor="middle" className="inv-axis">predicted</text>
        <text x={10} y={S / 2} textAnchor="middle" transform={`rotate(-90 10 ${S / 2})`} className="inv-axis">actual</text>
      </svg>
      <p><strong>{within} of {summary.calibration.length}</strong> groups land inside the ±{band * 100}% band the ACM uses (green). Largest gap {pct(summary.metrics.max_calibration_gap, 1)}, average {pct(summary.metrics.mean_calibration_gap, 1)}.</p>
    </div>
  );
}

/* ------------------------------------------------------------------ page */

function CauseCard({ cause }: { cause: DerailCause }) {
  return (
    <article className="inv-cause">
      <div className="inv-cause-head">
        <span className={`inv-chip ${cause.kind}`}>{cause.kind === "behavior" ? "Agent behavior" : cause.speaker === "Customer" ? "Customer signal" : "Agent signal"}</span>
        <strong>{cause.label}</strong>
      </div>
      {cause.description ? <p>{cause.description}</p> : null}
      {cause.causal ? (
        <p className="inv-causal">Causal study (Double ML, 10,000 calls): <b>{pts(cause.causal.effect_pts)}</b> resolution
          (95% CI {cause.causal.ci_pts[0]} to {cause.causal.ci_pts[1]}; March replication {pts(cause.causal.replication_pts)}) · {verdictText(cause.causal.verdict)}</p>
      ) : <p className="inv-causal">Warning sign learned by the risk model (not a causal estimate).</p>}
    </article>
  );
}

function CallList({ calls, active, onPick }: { calls: InvestigatorCallCard[]; active?: string; onPick: (id: string) => void }) {
  return (
    <ol className="inv-list">
      {calls.map((c, i) => (
        <li key={c.call_id}>
          <button type="button" className={c.call_id === active ? "active" : ""} onClick={() => onPick(c.call_id)}>
            <span className="rank">{i + 1}</span>
            <span className="body">
              <strong>{c.loan_id ?? c.call_id}</strong>
              <small>{c.issues[0] ?? "Other"}{c.top_cause ? ` · ${c.top_cause}` : ""}</small>
            </span>
            <span className="slide">{pct(c.peak_p)} → {pct(c.final_p)}</span>
            {c.compliance ? <ShieldAlert size={14} className="flag" aria-label="Compliance flag" /> : null}
          </button>
        </li>
      ))}
    </ol>
  );
}

const DEMO_CALLS = [
  { id: "DEMO-001", issue: "Payment posting", outcome: "Follow-up needed", turns: [
    { speaker: "Customer", text: "My payment still shows pending. Can you check what happened?" },
    { speaker: "Agent", text: "I understand the concern. Let me review the payment status and explain the next step." },
    { speaker: "Customer", text: "Will I be charged a late fee while it is pending?" },
    { speaker: "Agent", text: "I cannot confirm a fee yet. I will request a review and explain when you can expect an update." },
  ] },
  { id: "DEMO-002", issue: "Payoff request", outcome: "Resolved", turns: [
    { speaker: "Customer", text: "I need a payoff quote for an upcoming closing." },
    { speaker: "Agent", text: "I can help with that. Let us confirm the account and the date you need the quote." },
    { speaker: "Customer", text: "The closing is next week." },
    { speaker: "Agent", text: "I will explain how to request the quote and where you can find it." },
  ] },
];

function DemoInvestigator() {
  const [selected, setSelected] = useState(0);
  const [turn, setTurn] = useState(0);
  const call = DEMO_CALLS[selected];
  return <div className="inv-page">
    <section className="inv-hero"><p className="inv-kicker">Synthetic local demonstration</p><h2>Explore a sample conversation</h2><p>These fictional calls and illustrative turn markers demonstrate the workflow. They are not SPS records or model predictions.</p></section>
    <div className="inv-layout"><aside className="inv-side"><div className="inv-card"><h3>Sample calls</h3>{DEMO_CALLS.map((item, index) => <button type="button" className="pill" key={item.id} onClick={() => { setSelected(index); setTurn(0); }}>{item.id} · {item.issue}</button>)}</div></aside>
      <main className="inv-main"><section className="inv-card"><p className="inv-kicker">{call.id} · {call.outcome}</p><h3>{call.issue}</h3><p className="inv-note">Select a turn to inspect the conversation. No probability, compliance finding, or causal effect is inferred in demo mode.</p><div className="detail-tags">{call.turns.map((_, index) => <button key={index} type="button" className="pill" onClick={() => setTurn(index)} aria-pressed={turn === index}>Turn {index + 1}</button>)}</div></section>
      <section className="inv-card"><h3>Conversation</h3><ol>{call.turns.map((item, index) => <li key={index}><button type="button" className="pill" onClick={() => setTurn(index)} aria-pressed={turn === index}><strong>{item.speaker}</strong> · {item.text}</button></li>)}</ol></section>
      <section className="inv-card"><h3>Selected turn {turn + 1}</h3><p><strong>{call.turns[turn].speaker}:</strong> {call.turns[turn].text}</p><p className="inv-note">A supervisor can use this view to review the dialogue and decide what to investigate next.</p></section></main></div></div>;
}

export function LoanInvestigatorPage() {
  const summaryQuery = useQuery({ queryKey: ["investigator-summary"], queryFn: api.getInvestigatorSummary, staleTime: Infinity, enabled: !isPublicDemo });
  const summary = summaryQuery.data;
  const [callId, setCallId] = useState<string | null>(null);
  const [loanInput, setLoanInput] = useState("");
  const [loanError, setLoanError] = useState<string | null>(null);
  const [loanCalls, setLoanCalls] = useState<InvestigatorCallCard[] | null>(null);
  const turnRefs = useRef<Record<number, HTMLLIElement | null>>({});

  useEffect(() => {
    if (!callId && summary?.top100.length) setCallId(summary.top100[0].call_id);
  }, [summary, callId]);

  const callQuery = useQuery({ queryKey: ["investigator-call", callId], queryFn: () => api.getInvestigatorCall(callId!), enabled: Boolean(callId) });
  const call = callQuery.data;

  const turnBehaviors = useMemo(() => {
    const out: Record<number, string[]> = {};
    Object.entries(call?.behavior_turns ?? {}).forEach(([name, t]) => { (out[t] ??= []).push(name); });
    return out;
  }, [call]);

  const jumpTo = (turn: number) => turnRefs.current[turn]?.scrollIntoView({ behavior: "smooth", block: "center" });

  async function openLoan(id: string) {
    setLoanError(null);
    try {
      const loan = await api.getInvestigatorLoan(id.trim());
      setLoanCalls(loan.calls);
      setCallId(loan.calls[0].call_id);
    } catch {
      setLoanError("That loan is not in the study sample (10,000 calls, Jan-Mar 2026). Try a random loan.");
    }
  }
  async function randomLoan(unresolvedOnly: boolean) {
    const pick = await api.getRandomInvestigatorCall(unresolvedOnly);
    setLoanInput(pick.loan_id);
    await openLoan(pick.loan_id);
  }

  if (isPublicDemo || summaryQuery.isError) {
    return <DemoInvestigator />;
  }
  if (!summary) return <section className="inv-empty"><p>Loading 10,000 scored calls…</p></section>;
  const m = summary.metrics;

  return (
    <div className="inv-page">
      <section className="inv-hero">
        <form className="inv-search" onSubmit={(e) => { e.preventDefault(); if (loanInput.trim()) void openLoan(loanInput); }}>
          <Search size={18} />
          <input value={loanInput} onChange={(e) => setLoanInput(e.target.value)} placeholder="Loan ID, e.g. L-3f9a…" aria-label="Loan ID" />
          <button type="submit" className="pill primary">Open loan</button>
          <button type="button" className="pill" onClick={() => void randomLoan(false)}><Dice5 size={16} /> Random loan</button>
          <button type="button" className="pill" onClick={() => void randomLoan(true)}><TrendingDown size={16} /> Random unresolved</button>
        </form>
        {loanError ? <p className="inv-error">{loanError}</p> : null}
        <div className="inv-kpis">
          <div><strong>{pct(m.accuracy, 1)}</strong><span>accuracy on held-out March calls</span></div>
          <div><strong>{m.auc_by_progress["100%"].toFixed(2)}</strong><span>AUC at end of call ({m.auc_by_progress["25%"].toFixed(2)} after only 25% of the turns)</span></div>
          <div><strong>{pct(m.precision_unresolved, 0)}</strong><span>of calls flagged "won't resolve" really didn't</span></div>
          <div><strong>{summary.compliance_flags}</strong><span>foreclosure calls where assistance was offered before the customer asked</span></div>
        </div>
      </section>

      <div className="inv-layout">
        <aside className="inv-side">
          {loanCalls && loanCalls.length ? (
            <div className="inv-card">
              <h3>This loan</h3>
              <CallList calls={loanCalls} active={callId ?? undefined} onPick={setCallId} />
            </div>
          ) : null}
          <div className="inv-card">
            <h3>Top 100 derailed calls</h3>
            <p className="inv-note">March calls (never seen in training) that did not resolve, ranked by how far the chance of resolution fell from its peak.</p>
            <CallList calls={summary.top100} active={callId ?? undefined} onPick={(id) => { setLoanCalls(null); setCallId(id); }} />
          </div>
        </aside>

        <main className="inv-main">
          {!call ? <div className="inv-card"><p>Loading call…</p></div> : (
            <>
              <section className="inv-card inv-call-head">
                <div>
                  <p className="inv-kicker">Loan {call.loan_id} · {call.month} · {call.split === "test" ? "held-out March" : "Jan–Feb (out-of-fold)"}</p>
                  <h3>{call.issues.join(" + ") || "Other"}</h3>
                  <div className="inv-tags">
                    <span className={`inv-outcome ${call.resolved ? "good" : "bad"}`}>{call.resolved ? "Resolved" : `Not resolved · ${call.outcome_label}`}</span>
                    {call.same_issue_callback_7d ? <span className="inv-tag">Called back about the same issue within 7 days</span> : null}
                    <span className="inv-tag">{call.turns} turns</span>
                  </div>
                </div>
                <div className="inv-journey">
                  <div><span>Start</span><strong>{pct(call.start_p)}</strong></div>
                  <div><span>Peak</span><strong>{pct(call.peak_p)}</strong></div>
                  <div><span>End</span><strong style={{ color: call.final_p >= call.threshold ? GOOD : BAD }}>{pct(call.final_p)}</strong></div>
                  <div><span>Derailed at</span><strong>{call.derail_turn ? `turn ${call.derail_turn}` : "–"}</strong></div>
                </div>
              </section>

              <section className="inv-card">
                <h3>Chance of resolution, turn by turn</h3>
                <RiskTrace call={call} onPickTurn={jumpTo} />
              </section>

              {call.derail_turn ? (
                <section className="inv-card">
                  <h3>Why it went south at turn {call.derail_turn}</h3>
                  <p className="inv-note">The inputs that changed at that turn, ranked by how much they lowered the chance of resolution.</p>
                  <div className="inv-causes">
                    {call.causes.length ? call.causes.map((cause) => <CauseCard key={cause.feature} cause={cause} />) : <p>The drop came from the accumulated call context rather than one new signal.</p>}
                  </div>
                  <button type="button" className="pill" onClick={() => jumpTo(call.derail_turn!)}>Show turn {call.derail_turn} in the transcript</button>
                </section>
              ) : (
                <section className="inv-card"><h3>No derail</h3><p className="inv-note">The chance of resolution never fell {summary.validation.rule.match(/\d+/)?.[0] ?? 15}+ points from its peak in this call.</p></section>
              )}

              {call.compliance ? (
                <section className="inv-card inv-compliance">
                  <ShieldAlert size={20} />
                  <div><h3>Compliance flag · turn {call.compliance.turn}</h3><p>{call.compliance.rule}.</p><p className="inv-note">{call.compliance.guidance}</p></div>
                </section>
              ) : null}

              <div className="inv-two">
                <section className="inv-card">
                  <h3>Prior and follow-up conversations</h3>
                  <ul className="inv-facts">
                    <li><span>Contacts in the 30 days before</span><strong>{call.contact_history?.prior_contacts_30d ?? 0}</strong></li>
                    <li><span>Days since the previous contact</span><strong>{call.contact_history?.days_since_prior_contact ?? "–"}</strong></li>
                    <li><span>Same-issue callback within 7 days</span><strong>{call.same_issue_callback_7d ? "Yes" : "No"}</strong></li>
                  </ul>
                  {call.contact_history?.followups?.length ? (
                    <ol className="inv-followups">
                      {call.contact_history.followups.map((f, i) => (
                        <li key={i}><strong>{Math.round(f.gap_hours)} h later</strong>{f.reasons.length ? ` · ${f.reasons.join("; ")}` : ""}</li>
                      ))}
                    </ol>
                  ) : <p className="inv-note">No follow-up contact in the 7-day window.</p>}
                  {call.loan_calls.length ? <p className="inv-note">{call.loan_calls.length} other call(s) on this loan are in the study.</p> : null}
                </section>
                <section className="inv-card">
                  <h3>SPS call summary</h3>
                  <p><b>Reason:</b> {call.sps_summary?.reason || "–"}</p>
                  <p><b>Not yet addressed:</b> {call.sps_summary?.not_addressed || "Nothing listed"}</p>
                  <p className="inv-note">LLM judge (Qwen3-32B on the SPS GPU): {call.llm_in_call_status?.replace("_", " ") ?? "–"}</p>
                </section>
              </div>

              <section className="inv-card">
                <h3>How this call compares</h3>
                <div className="inv-two">
                  <div>
                    <Distribution summary={summary} value={call.final_p} />
                  </div>
                  <ul className="inv-facts">
                    <li><span>Threshold for "will resolve"</span><strong>{pct(call.threshold)}</strong></li>
                    <li><span>Percentile among all March calls</span><strong>{call.percentile_all}th</strong></li>
                    <li><span>Percentile among same-issue calls</span><strong>{call.percentile_same_issue ?? "–"}th</strong></li>
                    {Object.entries(call.issue_base_rates).map(([name, rate]) => <li key={name}><span>{name}: usual resolution rate</span><strong>{pct(rate)}</strong></li>)}
                  </ul>
                </div>
              </section>

              <section className="inv-card">
                <h3>Transcript <small>· {call.masking}</small></h3>
                <ol className="inv-transcript">
                  {call.transcript.map((t, i) => {
                    const turn = i + 1;
                    const isDerail = turn === call.derail_turn;
                    const delta = i ? call.p[i] - call.p[i - 1] : 0;
                    return (
                      <li key={i} ref={(el) => { turnRefs.current[turn] = el; }} className={`${t.speaker.toLowerCase()} ${isDerail ? "derail" : ""}`}>
                        <span className="turn-no">{turn}</span>
                        <div>
                          <div className="turn-meta">
                            <b>{t.speaker}</b>
                            <span className={`turn-p ${delta < -0.02 ? "down" : delta > 0.02 ? "up" : ""}`}>{pct(call.p[i])}{Math.abs(delta) > 0.02 ? ` (${delta > 0 ? "+" : ""}${(delta * 100).toFixed(0)})` : ""}</span>
                            {(turnBehaviors[turn] ?? []).map((b) => <span key={b} className="inv-chip behavior">{b}</span>)}
                            {isDerail ? <span className="inv-chip bad">Derailed here</span> : null}
                          </div>
                          <p>{t.text}</p>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              </section>
            </>
          )}
        </main>
      </div>

      <section className="inv-card inv-method">
        <h3><Info size={18} /> How the accuracy numbers were measured</h3>
        <div className="inv-two">
          <div>
            <p>{summary.method}</p>
            <p><b>Outcome:</b> {summary.outcome}.</p>
            <table className="inv-table">
              <thead><tr><th>Measure (March, {m.test_calls.toLocaleString()} unseen calls)</th><th>Value</th></tr></thead>
              <tbody>
                <tr><td>Accuracy at threshold {pct(m.threshold)} (picked on Jan–Feb)</td><td>{pct(m.accuracy, 1)}</td></tr>
                <tr><td>Balanced accuracy</td><td>{pct(m.balanced_accuracy, 1)}</td></tr>
                <tr><td>AUC after 25% / 50% / 75% / 100% of turns</td><td>{["25%", "50%", "75%", "100%"].map((k) => m.auc_by_progress[k].toFixed(2)).join(" / ")}</td></tr>
                <tr><td>Flagged "won't resolve" that really didn't</td><td>{pct(m.precision_unresolved, 1)}</td></tr>
                <tr><td>Unresolved calls caught</td><td>{pct(m.recall_unresolved, 1)}</td></tr>
                <tr><td>Brier score (lower is better)</td><td>{m.brier.toFixed(3)}</td></tr>
              </tbody>
            </table>
            <h4>Does "derailed" mean anything?</h4>
            <p className="inv-note">{summary.validation.rule}. Same starting risk, compared on March:</p>
            <table className="inv-table">
              <thead><tr><th>Starting chance</th><th>Unresolved if derailed</th><th>Unresolved otherwise</th></tr></thead>
              <tbody>
                {summary.validation.by_starting_risk.map((r) => (
                  <tr key={r.start_from}><td>{pct(r.start_from)}–{pct(r.start_to)}</td><td>{pct(r.unresolved_if_derailed)} <small>({r.derailed_calls})</small></td><td>{pct(r.unresolved_if_not)} <small>({r.other_calls})</small></td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <h4>Calibration vs the ACM's 8% bound</h4>
            <Calibration summary={summary} />
            <p className="inv-note">We cannot deploy behaviors to the live voice agent, so the test is replay: score calls the model never saw and check predictions against what actually happened. A live A/B pilot is the next step.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
