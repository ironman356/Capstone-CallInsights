import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, PlayCircle, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { SimulationResult, VoiceIntake } from "../insightTypes";

// Minimal typing for the browser Web Speech API (Chrome / Edge expose it as webkitSpeechRecognition).
interface SpeechResultEvent {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
}
interface SpeechRecognizer {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
type RecognizerCtor = new () => SpeechRecognizer;

function getRecognizer(): RecognizerCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognizerCtor; webkitSpeechRecognition?: RecognizerCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

// Made-up examples so the simulator can be tried without a microphone.
const EXAMPLES = [
  {
    label: "Frustrated repeat caller",
    customer: "I already called last week about this late fee and nobody fixed it. I'm really frustrated.",
    agent: "I understand why that is frustrating. I can see the payment posted on time, so I am removing the late fee today and you will get a confirmation letter.",
  },
  {
    label: "Escrow question",
    customer: "My payment went up and I got a letter about escrow that I don't understand.",
    agent: "Let me explain. Your tax bill increased, which created an escrow shortage. Next step, I can spread the shortage over twelve months.",
  },
];

const pct = (value: number) => `${Math.round(value * 100)}%`;

export default function CallSimulatorPage() {
  const Recognizer = getRecognizer();
  const recognizerRef = useRef<SpeechRecognizer | null>(null);
  const [listening, setListening] = useState(false);
  const [customer, setCustomer] = useState("");
  const [fromMic, setFromMic] = useState(false);
  const [agent, setAgent] = useState("");
  const [intake, setIntake] = useState<VoiceIntake | null>(null);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => recognizerRef.current?.stop(), []);

  const toggleMic = () => {
    if (!Recognizer) return;
    if (listening) {
      recognizerRef.current?.stop();
      return;
    }
    const recognizer = new Recognizer();
    recognizer.lang = "en-US";
    recognizer.continuous = true;
    recognizer.interimResults = false;
    recognizer.onresult = (event) => {
      let heard = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        if (event.results[i].isFinal) heard += event.results[i][0].transcript;
      }
      if (heard.trim()) {
        setCustomer((current) => `${current} ${heard.trim()}`.trim());
        setFromMic(true);
      }
    };
    recognizer.onerror = (event) => setError(`Microphone: ${event.error}`);
    recognizer.onend = () => setListening(false);
    recognizerRef.current = recognizer;
    setError(null);
    recognizer.start();
    setListening(true);
  };

  const run = async () => {
    if (!customer.trim() || !agent.trim()) return;
    setBusy(true);
    setError(null);
    try {
      // Voice-to-Insight: every customer utterance goes through the same PII redaction as batch ingestion.
      const redacted = await api.intakeVoiceTranscript(customer.trim(), fromMic ? "browser-microphone" : "typed");
      setIntake(redacted);
      setResult(await api.simulateCall(redacted.transcript_text, agent.trim()));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="grid-page sim-page">
      <div className="panel-card span-two">
        <div className="panel-heading">
          <div>
            <p className="section-kicker">Call Simulator · Voice-to-Insight</p>
            <h3>Speak or type a customer turn, try an agent reply, and see the predicted outcome</h3>
          </div>
          <PlayCircle size={18} />
        </div>
        <div className="tag-row">
          {EXAMPLES.map((example) => (
            <button key={example.label} type="button" className="tag action-tag" onClick={() => { setCustomer(example.customer); setAgent(example.agent); setFromMic(false); }}>
              {example.label}
            </button>
          ))}
        </div>
        <div className="sim-grid">
          <label className="sim-field">
            <span>Customer says</span>
            <textarea value={customer} onChange={(event) => setCustomer(event.target.value)} placeholder="e.g. My payment still shows pending…" />
            <button type="button" className={listening ? "primary-button" : "ghost-button"} onClick={toggleMic} disabled={!Recognizer}>
              {listening ? <><MicOff size={16} /> Stop listening</> : <><Mic size={16} /> Speak</>}
            </button>
            {!Recognizer ? <small>Voice input needs Chrome or Edge. You can still type.</small> : null}
          </label>
          <label className="sim-field">
            <span>Agent / Alex replies</span>
            <textarea value={agent} onChange={(event) => setAgent(event.target.value)} placeholder="e.g. I understand. Let me check the payment status…" />
          </label>
        </div>
        <button type="button" className="primary-button" onClick={run} disabled={busy || !customer.trim() || !agent.trim()}>
          {busy ? "Simulating…" : "Run simulation"}
        </button>
        {error ? <p className="alerts-error">{error}</p> : null}
      </div>

      {result && intake ? (
        <div className="panel-card span-two">
          <div className="panel-heading">
            <div>
              <p className="section-kicker">Simulated result</p>
              <h3>Predicted outcome: {result.simulated_outcome}</h3>
            </div>
            <ShieldCheck size={18} />
          </div>
          <div className="learning-grid">
            <div className="subpanel">
              <h4>Redacted transcript</h4>
              <p>{intake.transcript_text}</p>
              <small>PII redaction applied: {intake.redaction_applied ? "yes" : "no"}</small>
            </div>
            <div className="subpanel">
              <h4>Agent behaviors detected</h4>
              <div className="tag-row">
                {result.behaviors.length ? result.behaviors.map((behavior) => <span key={behavior} className="tag">{behavior}</span>) : <span>None detected</span>}
              </div>
            </div>
            <div className="subpanel">
              <h4>Risk</h4>
              <div className="line-row"><span>Escalation risk</span><strong>{pct(result.risk.escalation_risk)}</strong></div>
              <div className="line-row"><span>Repeat-contact risk</span><strong>{pct(result.risk.repeat_contact_risk)}</strong></div>
              <small>Based on: {result.risk.rules.join(", ")}</small>
            </div>
            <div className="subpanel">
              <h4>Sentiment</h4>
              <div className="line-row"><span>Opening</span><strong>{result.sentiment.opening}</strong></div>
              <div className="line-row"><span>Closing</span><strong>{result.sentiment.closing}</strong></div>
              <div className="line-row"><span>Shift</span><strong>{result.sentiment.shift}</strong></div>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
