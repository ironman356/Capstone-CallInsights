import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Bot, CheckCircle2, Lightbulb, MessageSquare, RotateCcw, Send, ThumbsDown, ThumbsUp, UserRound } from "lucide-react";
import { api, isPublicDemo } from "../api";
import type { CoachLabel, CoachMeta, CoachRecommendation, CoachTurn } from "../coachTypes";
import "./alexTurnCoach.css";

// Made-up openings (not real calls) so the page can be tried without typing.
const SAMPLES: Array<{ label: string; turns: CoachTurn[] }> = [
  {
    label: "Payoff quote",
    turns: [
      { speaker: "Agent", text: "Thank you for calling, this is Alex. How can I help you today?" },
      { speaker: "Customer", text: "Hi, I'm refinancing and I need a payoff quote for my loan." },
    ],
  },
  {
    label: "Escrow + insurance",
    turns: [
      { speaker: "Agent", text: "Thank you for calling, how can I help?" },
      { speaker: "Customer", text: "My escrow payment went up and I think it's because of my homeowners insurance policy. I switched carriers." },
    ],
  },
  {
    label: "Late fee",
    turns: [
      { speaker: "Agent", text: "Thanks for calling, what can I do for you?" },
      { speaker: "Customer", text: "I got charged a late fee but I made my payment on time last month." },
    ],
  },
];

const odds = (value?: number | null, ci?: [number, number] | null) =>
  value == null ? "—" : `${value.toFixed(2)}×${ci ? ` [${ci[0].toFixed(2)}–${ci[1].toFixed(2)}]` : ""}`;
const pct = (value: number) => `${(value * 100).toFixed(0)}%`;

export default function AlexTurnCoachPage() {
  const [label, setLabel] = useState<CoachLabel>("llm");
  const [meta, setMeta] = useState<CoachMeta | null>(null);
  const [turns, setTurns] = useState<CoachTurn[]>(SAMPLES[0].turns);
  const [draft, setDraft] = useState("");
  const [speaker, setSpeaker] = useState<CoachTurn["speaker"]>("Agent");
  const [rec, setRec] = useState<CoachRecommendation | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  useEffect(() => {
    setMeta(null);
    api.getCoachMeta(label).then(setMeta).catch((err: Error) => setError(err.message));
  }, [label]);

  // Re-run the coach whenever the conversation ends on a customer turn (every customer turn).
  useEffect(() => {
    if (!turns.length || turns[turns.length - 1].speaker !== "Customer") return;
    const id = ++requestId.current;
    setLoading(true);
    setError(null);
    api
      .coachRecommend(turns, label)
      .then((result) => { if (id === requestId.current) setRec(result); })
      .catch((err: Error) => { if (id === requestId.current) setError(err.message); })
      .finally(() => { if (id === requestId.current) setLoading(false); });
  }, [turns, label]);

  function addTurn(text: string, who: CoachTurn["speaker"]) {
    const clean = text.trim();
    if (!clean) return;
    setTurns((prev) => [...prev, { speaker: who, text: clean }]);
    setDraft("");
    setSpeaker(who === "Agent" ? "Customer" : "Agent");
  }

  const nextBest = rec?.do.find((item) => !item.already_used);
  const demo = isPublicDemo || meta?.demo;

  return (
    <div className="coach-page">
      <div className="model-hero panel-card">
        <div>
          <p className="section-kicker">Alex turn coach · {demo ? "synthetic demo" : "real SPS calls"}</p>
          <h3>What should the agent do next to get this call resolved?</h3>
          <p>
            {demo ? "Try the sample dialogue to see how the coach matches an issue and suggests the agent’s next line." : <>On every customer turn the coach detects the issue mix from the customer's words, then suggests the behaviors that were linked to
            resolution for that mix in {meta ? "10,000" : "the"} SPS calls (found in Jan–Feb, checked again on March). Behavior groups were
            discovered by {meta?.grouping ? `${meta.grouping.approach.replace("_", " + ")} (K=${meta.grouping.k})` : "clustering"}; names come from the
            internal GPU LLM. These are associations adjusted for agent, issue and call difficulty, not proven causes.</>}
          </p>
        </div>
        {!demo ? <div className="coach-label-toggle" role="group" aria-label="Outcome label">
          <span>Outcome label</span>
          {(["llm", "observed"] as CoachLabel[]).map((key) => (
            <button key={key} type="button" className={label === key ? "active" : ""} onClick={() => setLabel(key)}>
              {key === "llm" ? "GPU LLM judge" : "Observed (SPS summary)"}
            </button>
          ))}
        </div> : null}
      </div>

      <div className="coach-grid">
        <article className="panel-card coach-conversation">
          <div className="panel-heading">
            <div><p className="section-kicker">Conversation</p><h3>Type the call as it happens</h3></div>
            <MessageSquare size={19} />
          </div>
          <div className="coach-samples">
            {SAMPLES.map((sample) => (
              <button key={sample.label} type="button" onClick={() => { setTurns(sample.turns); setSpeaker("Agent"); }}>{sample.label}</button>
            ))}
            <button type="button" onClick={() => { setTurns([]); setRec(null); setSpeaker("Agent"); }}><RotateCcw size={14} /> Clear</button>
          </div>
          <ol className="coach-turns">
            {turns.map((turn, index) => (
              <li key={index} className={turn.speaker === "Agent" ? "agent" : "customer"}>
                <span className="coach-turn-who">{turn.speaker === "Agent" ? <Bot size={14} /> : <UserRound size={14} />} {turn.speaker} · {index + 1}</span>
                <p>{turn.text}</p>
                {rec?.used_behaviors.filter((u) => u.turn === index + 1).map((u) => <small key={u.type_id} className="coach-used-tag">{u.name}</small>)}
              </li>
            ))}
          </ol>
          <form className="coach-compose" onSubmit={(event) => { event.preventDefault(); addTurn(draft, speaker); }}>
            <select value={speaker} onChange={(event) => setSpeaker(event.target.value as CoachTurn["speaker"])} aria-label="Speaker">
              <option>Agent</option>
              <option>Customer</option>
            </select>
            <input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder={`${speaker} says…`} maxLength={4000} />
            <button type="submit" disabled={!draft.trim()}><Send size={15} /></button>
          </form>
          {nextBest?.example ? (
            <button type="button" className="coach-use-line" onClick={() => addTurn(nextBest.example!, "Agent")}>
              Use suggested line as the agent's next turn
            </button>
          ) : null}
        </article>

        <article className="panel-card coach-panel" aria-busy={loading}>
          <div className="panel-heading">
            <div><p className="section-kicker">Coach {loading ? "· thinking…" : ""}</p><h3>{rec?.issue_mix ? rec.issue_mix.names.join(" + ") : "Waiting for the customer"}</h3></div>
            <Lightbulb size={19} />
          </div>
          {error ? <p className="coach-error">{error}</p> : null}
          {!rec && !error ? <p className="coach-muted">{demo ? "Add a sample customer turn to see a suggested response." : "Add a customer turn to get a recommendation. The first request loads the models (~20 s)."}</p> : null}
          {rec ? (
            <>
              <div className="coach-issues">
                {rec.detected_issues.slice(0, 3).map((issue) => (
                  <div key={issue.issue_id} className="coach-issue">
                    <span>{issue.name}</span>
                    <div className="coach-bar"><i style={{ width: pct(issue.probability) }} /></div>
                    <small>{rec.demo ? "rule match" : pct(issue.probability)}</small>
                  </div>
                ))}
                {rec.issue_mix ? (
                  <p className="coach-muted">
                    Matched issue mix: {rec.issue_mix.calls.toLocaleString()} past calls, {pct(rec.issue_mix.resolved_rate)} resolved.
                  </p>
                ) : <p className="coach-muted">{rec.demo ? "Illustrative rules only; no SPS model or measured outcomes were used." : "No issue mix matched; showing behaviors that helped across all calls."}</p>}
              </div>

              {rec.suggested_line ? (
                <div className="coach-say-next">
                  <span><Lightbulb size={15} /> Say next · {rec.suggested_behavior}</span>
                  <blockquote>{rec.suggested_line}</blockquote>
                  <small>{rec.demo ? "Illustrative line written for the local demo." : "A real agent line from a resolved call with this issue mix, chosen to fit what the customer just said."}</small>
                </div>
              ) : null}

              <h4 className="coach-subhead"><ThumbsUp size={15} /> Do</h4>
              <ul className="coach-list">
                {rec.do.map((item) => (
                  <li key={item.type_id} className={item.already_used ? "done" : ""}>
                    <div>
                      <strong>{item.already_used ? <CheckCircle2 size={14} /> : null} {item.name}</strong>
                      <small>{item.description}</small>
                    </div>
                    <div className="coach-meta">
                      <span className={`coach-pill ${item.verdict.startsWith("supported") ? "good" : "maybe"}`}>{rec.demo ? "Illustrative" : item.verdict.startsWith("supported") ? "Replicated" : "Suggestive"}</span>
                      <span title="Adjusted odds of resolution when the agent does this (Jan–Feb, 95% CI)">{odds(item.odds_ratio, item.or_ci)}</span>
                      <small>{item.already_used ? `done at turn ${item.used_at_turn}` : item.scope === "issue_mix" ? "for this issue mix" : "across all calls"}</small>
                    </div>
                  </li>
                ))}
              </ul>

              <h4 className="coach-subhead"><ThumbsDown size={15} /> Avoid</h4>
              <ul className="coach-list">
                {rec.avoid.map((item) => (
                  <li key={item.type_id} className={item.already_used ? "warn" : ""}>
                    <div>
                      <strong>{item.already_used ? <AlertTriangle size={14} /> : null} {item.name}</strong>
                      <small>{item.actionable ? item.description : "Warning sign of a hard call rather than a choice the agent makes."}</small>
                    </div>
                    <div className="coach-meta">
                      <span className="coach-pill bad">{item.verdict.startsWith("supported") ? "Replicated" : "Suggestive"}</span>
                      <span>{odds(item.odds_ratio, item.or_ci)}</span>
                      <small>{item.already_used ? `said at turn ${item.used_at_turn}` : "not yet in this call"}</small>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {meta ? (
            <p className="coach-footnote">
              Outcome: {meta.outcome}. Issue detector on held-out March calls: macro-F1 {meta.issue_detector?.march_held_out.macro_f1.toFixed(2)}.
            </p>
          ) : null}
        </article>
      </div>
    </div>
  );
}
