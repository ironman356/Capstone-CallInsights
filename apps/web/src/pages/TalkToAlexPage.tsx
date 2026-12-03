import { useEffect, useMemo, useRef, useState } from "react";
import { Hand, Mic, MicOff, PhoneForwarded, ShieldAlert, Square, Volume2 } from "lucide-react";
import { api, isPublicDemo } from "../api";
import AlexGestureCamera from "../components/AlexGestureCamera";
import type { CoachRecommendation } from "../coachTypes";
import type { CallCard } from "../types";
import "./talkToAlex.css";

/* The poster's "Talk to Alex" scene, working: a visitor asks out loud, Alex answers aloud from the real-call results,
   a floating insight compares the best and worst approach for that issue, and the evidence opens on request
   ("show evidence", raise-hand button). Speech uses the browser's built-in Web Speech API (Chrome / Edge). */

type Insight = {
  demo?: boolean;
  issue: string;
  a: { name: string; rate: number | null; n: number } | null;
  b: { name: string; rate: number | null; n: number } | null;
  evidence: CallCard[];
  guardrail: NonNullable<CoachRecommendation["guardrails"]>[number] | null;
  handoff: boolean;
  answer: string;
};

const HANDOFF = /supervisor|manager|real person|human|representative|agent please|complain/i;
const EXAMPLES = [
  "What works best for payoff questions?",
  "I got a foreclosure notice letter, what does it mean?",
  "My payment isn't showing, what should the agent do?",
  "I want to talk to a supervisor.",
];

type SpeechRec = { lang: string; interimResults: boolean; continuous: boolean; start: () => void; stop: () => void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null; onerror: (() => void) | null };

function getRecognizer(): SpeechRec | null {
  const w = window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec };
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return Ctor ? new Ctor() : null;
}

function rate(calls: CallCard[]) {
  return calls.length ? calls.filter((c) => c.outcome === "resolved").length / calls.length : null;
}

export function TalkToAlexPage({ calls }: { calls: CallCard[] }) {
  const [question, setQuestion] = useState("");
  const [heard, setHeard] = useState("");
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [insight, setInsight] = useState<Insight | null>(null);
  const [showEvidence, setShowEvidence] = useState(false);
  const [compareB, setCompareB] = useState(false);
  const recRef = useRef<SpeechRec | null>(null);
  const speechSupported = useMemo(() => Boolean(getRecognizer()), []);

  useEffect(() => () => { window.speechSynthesis?.cancel(); recRef.current?.stop(); }, []);

  function say(text: string) {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 1.02;
    u.onstart = () => setSpeaking(true);
    u.onend = () => setSpeaking(false);
    window.speechSynthesis.speak(u);
  }
  function stopAll() {
    window.speechSynthesis?.cancel();
    setSpeaking(false);
    recRef.current?.stop();
  }

  function voiceCommand(text: string): boolean {
    const t = text.toLowerCase();
    if (/\b(show|open) (the )?evidence\b/.test(t)) { setShowEvidence(true); say(isPublicDemo || insight?.demo ? "This demo uses illustrative responses." : "Here are the calls behind that number."); return true; }
    if (/^\s*(stop|pause|quiet)\b/.test(t)) { stopAll(); return true; }
    if (/\bcompare\b/.test(t) && insight) { setCompareB((v) => !v); return true; }
    return false;
  }

  async function ask(text: string) {
    const q = text.trim();
    if (!q || voiceCommand(q)) return;
    setBusy(true);
    setShowEvidence(false);
    setHeard(q);
    try {
      const rec = await api.coachRecommend([{ speaker: "Customer", text: q }], "llm");
      if (rec.demo) {
        const handoff = HANDOFF.test(q);
        const answer = handoff
          ? "This is a simulated handoff. In a real deployment, a supervisor would receive the call context."
          : `For ${rec.detected_issues[0]?.name.toLowerCase() ?? "this question"}, an illustrative next step is to clarify the request and explain the next action. ${rec.suggested_line ?? ""}`;
        setInsight({ demo: true, issue: rec.detected_issues[0]?.name ?? "Demo",
          a: { name: "Clarify the issue and explain the next step", rate: null, n: 0 },
          b: { name: "Leave the next step unclear", rate: null, n: 0 },
          evidence: [], guardrail: null, handoff, answer });
        say(answer);
        return;
      }
      const top = rec.detected_issues[0];
      const issueName = top?.name ?? "this issue";
      const inIssue = calls.filter((c) => (c.issues ?? [c.issue]).some((name) => name === issueName || name.startsWith(`${issueName} (`)));
      const pool = inIssue.length >= 30 ? inIssue : calls;
      const doItem = rec.do.find((d) => !d.already_used) ?? rec.do[0] ?? null;
      const avoidItem = rec.avoid.find((a) => a.actionable) ?? rec.avoid[0] ?? null;
      const withA = doItem ? pool.filter((c) => c.behaviors.includes(doItem.name)) : [];
      const withB = avoidItem ? pool.filter((c) => c.behaviors.includes(avoidItem.name)) : [];
      const a = doItem ? { name: doItem.name, rate: rate(withA), n: withA.length } : null;
      const b = avoidItem ? { name: avoidItem.name, rate: rate(withB), n: withB.length } : null;
      const guardrail = rec.guardrails?.[0] ?? null;
      const handoff = HANDOFF.test(q);
      const pctTxt = (v: number | null) => (v === null ? "not enough calls" : `${Math.round(v * 100)} percent`);
      let answer = "";
      if (handoff) {
        answer = "I hear that you'd like a person. I'm handing you to a specialist now and passing along what you've told me, so you won't have to repeat it.";
      } else if (guardrail?.state === "do_not_offer") {
        answer = `This sounds like a foreclosure-notice call. I'll explain the notice first, and I won't push assistance options unless you ask for them. ${a ? `On calls like this, agents who ${a.name.toLowerCase()} resolved ${pctTxt(a.rate)} of the time.` : ""}`;
      } else if (guardrail?.state === "customer_asked") {
        answer = `You asked for help, so here are your options: ${guardrail.options.slice(0, 4).join(", ")}. I can walk you through any of them.`;
      } else if (a) {
        answer = `For ${issueName.toLowerCase()} calls, the approach that works best is to ${a.name.toLowerCase()}: those calls resolved ${pctTxt(a.rate)} of the time across ${a.n.toLocaleString()} real calls.${b && b.rate !== null ? ` When agents ${b.name.toLowerCase()}, it was ${pctTxt(b.rate)}.` : ""} Say "show evidence" to see the calls.`;
      } else {
        answer = "I don't have enough similar calls to recommend an approach for that yet, so I'd hand this to a specialist.";
      }
      const evidence = (withA.length ? withA : pool).filter((c) => c.outcome === "resolved").slice(0, 4);
      setInsight({ issue: issueName, a, b, evidence, guardrail, handoff, answer });
      setCompareB(false);
      say(answer);
    } catch {
      setInsight({ issue: "", a: null, b: null, evidence: [], guardrail: null, handoff: false,
        answer: "Alex's coach model isn't loaded on this machine. Run it from the SPS laptop where the study models live." });
    } finally {
      setBusy(false);
    }
  }

  function listen() {
    if (listening || busy) return;
    const rec = getRecognizer();
    if (!rec) return;
    recRef.current = rec;
    rec.lang = "en-US";
    rec.interimResults = true;
    rec.continuous = false;
    let finalText = "";
    rec.onresult = (e) => {
      const parts = Array.from(e.results as ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>);
      const text = parts.map((r) => r[0].transcript).join(" ");
      setQuestion(text);
      if (parts.some((r) => r.isFinal)) finalText = text;
    };
    rec.onend = () => { setListening(false); if (finalText) void ask(finalText); };
    rec.onerror = () => setListening(false);
    setListening(true);
    rec.start();
  }

  const shown = compareB ? insight?.b : insight?.a;

  return (
    <div className="alex-talk">
      <section className="alex-stage">
        <div className="alex-prism" aria-hidden="true">
          <svg viewBox="0 0 900 1000">
            <defs>
              <linearGradient id="ta-g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#11999f" /><stop offset="0.4" stopColor="#4d8fe6" /><stop offset="0.72" stopColor="#7b55d9" /><stop offset="1" stopColor="#b04ac9" /></linearGradient>
              <linearGradient id="ta-f" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#d9f6f4" /><stop offset="0.5" stopColor="#eef2ff" /><stop offset="1" stopColor="#f1e5fd" /></linearGradient>
              <radialGradient id="ta-fade" cx="0.5" cy="0.42" r="0.5"><stop offset="0.62" stopColor="#fff" /><stop offset="1" stopColor="#000" /></radialGradient>
              <clipPath id="ta-c"><path d="M70 120 Q440 50 810 120 L650 840 L230 840 Z" /></clipPath>
              <mask id="ta-m"><rect x="150" y="78" width="580" height="762" fill="url(#ta-fade)" /></mask>
            </defs>
            <path d="M70 120 Q440 50 810 120 L650 840 L230 840 Z" fill="url(#ta-f)" />
            <g clipPath="url(#ta-c)"><image href={`${import.meta.env.BASE_URL}brand/alex_bust.jpg`} x="150" y="78" width="580" height="762" preserveAspectRatio="xMidYMid slice" mask="url(#ta-m)" className={speaking ? "alex-speaking" : ""} /></g>
            <path d="M70 120 Q440 50 810 120 Q440 175 70 120 Z" fill="#fff" fillOpacity="0.55" stroke="url(#ta-g)" strokeWidth="6" />
            <path d="M70 120 Q440 50 810 120 L650 840 L230 840 Z" fill="none" stroke="url(#ta-g)" strokeWidth="12" strokeLinejoin="round" />
            <rect x="170" y="858" width="540" height="64" rx="20" fill="#fff" stroke="url(#ta-g)" strokeWidth="6" />
            <g fill="url(#ta-g)" className={`alex-wave ${speaking || listening ? "live" : ""}`}>
              {[24, 36, 48, 36, 24, 12].map((h, i) => <rect key={i} x={384 + i * 20} y={890 - h / 2} width="10" height={h} rx="5" />)}
            </g>
          </svg>
          <p className="alex-state">{listening ? "Listening…" : busy ? "Thinking…" : speaking ? "Speaking" : isPublicDemo ? "Hi, I'm Alex. Try a sample question." : "Hi, I'm Alex. Ask me anything about your loan call."}</p>
        </div>

        <div className="alex-panels">
          <div className="alex-glass alex-ask">
            <div className="alex-tag violet"><Mic size={16} /> VISITOR ASKS</div>
            <form onSubmit={(e) => { e.preventDefault(); void ask(question); }}>
              <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Type or press Speak: “What works best for payoff questions?”" aria-label="Your question for Alex" />
              {speechSupported ? (
                <button type="button" className={`pill ${listening ? "primary" : ""}`} onClick={listening ? () => recRef.current?.stop() : listen}>
                  {listening ? <MicOff size={16} /> : <Mic size={16} />} {listening ? "Stop" : "Speak"}
                </button>
              ) : null}
              <button type="submit" className="pill primary" disabled={busy}>Ask</button>
            </form>
            <div className="alex-examples">{EXAMPLES.map((ex) => <button key={ex} type="button" onClick={() => { setQuestion(ex); void ask(ex); }}>{ex}</button>)}</div>
          </div>

          {insight ? (
            <>
              <div className="alex-glass alex-say">
                <div className="alex-tag"><Volume2 size={16} /> ALEX SAYS ALOUD {speaking ? <span className="alex-mini-wave"><i /><i /><i /><i /><i /></span> : null}</div>
                {heard ? <p className="alex-heard">“{heard}”</p> : null}
                <p>{insight.answer}</p>
                {insight.handoff ? <p className="alex-handoff"><PhoneForwarded size={16} /> {insight.demo ? "Handoff demonstration" : "Human handoff requested · context passed to the specialist"}</p> : null}
              </div>

              {insight.guardrail ? (
                <div className={`alex-glass alex-guard ${insight.guardrail.state}`}>
                  <div className="alex-tag violet"><ShieldAlert size={16} /> GUARDRAIL · {insight.guardrail.rule.toUpperCase()}</div>
                  <p>{insight.guardrail.message}</p>
                  {insight.guardrail.options.length ? <div className="alex-options">{insight.guardrail.options.map((o) => <span key={o}>{o}</span>)}</div> : null}
                </div>
              ) : null}

              {insight.a && !insight.handoff ? (
                <div className="alex-glass alex-insight">
                  <div className="alex-tag">FLOATING INSIGHT · {insight.demo ? "ILLUSTRATIVE DEMO" : "REAL SPS CALLS"}</div>
                  <h3>{insight.issue}</h3>
                  {[insight.a, insight.b].filter(Boolean).map((row, i) => (
                    <div key={row!.name} className={`alex-row ${i === 0 ? "a" : "b"} ${shown?.name === row!.name ? "focus" : ""}`}>
                      <div className="alex-row-label"><span>{i === 0 ? "A · Do" : "B · Avoid"} · {row!.name}</span><b>{row!.rate === null ? "–" : `${Math.round(row!.rate * 100)}%`}</b></div>
                      <div className="alex-bar"><i style={{ width: `${Math.round((row!.rate ?? 0) * 100)}%` }} /></div>
                      <small>{insight.demo ? "Example only · no measured rate" : `${row!.n.toLocaleString()} calls · share resolved`}</small>
                    </div>
                  ))}
                  <div className="alex-ev">
                    <span>{insight.demo ? "No SPS call evidence is loaded" : <>Evidence: <b>{(insight.a?.n ?? 0).toLocaleString()}</b> calls</>}</span>
                    <button type="button" className="alex-hand" onClick={() => setShowEvidence((v) => !v)}><Hand size={16} /> {showEvidence ? "Hide evidence" : "Raise your hand to view evidence"}</button>
                  </div>
                  {showEvidence ? (
                    <ul className="alex-evidence">
                      {insight.demo ? <li>Demonstration mode: connect an approved SPS dataset to inspect real supporting calls.</li> : null}
                      {insight.evidence.map((c) => (
                        <li key={c.call_id}><b>{c.call_id}</b> · {c.outcome} · {c.turn_count ?? "?"} turns<br /><small>{c.summary}</small></li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </section>

      <section className="alex-controls">
        <span className="alex-controls-label">Gestures &amp; voice commands</span>
        <button type="button" className="chip" onClick={() => setCompareB((v) => !v)} disabled={!insight?.b}>Swipe · compare</button>
        <button type="button" className="chip" onClick={stopAll}>Open palm · pause</button>
        <button type="button" className="chip" onClick={() => insight?.a && say(`Do this: ${insight.a.name}.`)} disabled={!insight?.a}>Point · select</button>
        <button type="button" className="chip v" onClick={() => setShowEvidence(true)} disabled={!insight?.a}>“Show evidence”</button>
        <button type="button" className="chip v" onClick={stopAll}><Square size={12} /> “Stop”</button>
        <span className="alex-note">{isPublicDemo || insight?.demo ? "Demo responses are illustrative." : "When connected to the SPS study, rates are the share of SPS calls (Jan–Mar 2026) that resolved."} The buttons remain available alongside camera and voice controls.</span>
      </section>
      <AlexGestureCamera onGesture={(gesture) => {
        if (gesture === "Open_Palm") stopAll();
        if (gesture === "Pointing_Up" && insight?.a) setShowEvidence(true);
        if (gesture === "Victory" && insight?.b) setCompareB((value) => !value);
        if (gesture === "Closed_Fist" && speechSupported && !listening && !busy) listen();
      }} />
    </div>
  );
}
