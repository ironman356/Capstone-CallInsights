import { useEffect, useMemo, useRef, useState } from "react";
import { Bot, Camera, CheckCircle2, ChevronRight, ShieldCheck, Sparkles, UserRound, Volume2 } from "lucide-react";
import type { WorkspacePayload } from "../types";
import { titleCase } from "../utils";

interface AlexVoiceAgentPageProps {
  workspace: WorkspacePayload;
  onOpenCall: (callId: string) => void;
}

type CallState = "active" | "supervisor" | "complete";

const STAGES = ["Intent detected", "Clarify account context", "Offer approved next step", "Confirm resolution"];

export default function AlexVoiceAgentPage({ workspace, onOpenCall }: AlexVoiceAgentPageProps) {
  const issue = workspace.dashboard.issues[0] ?? null;
  const sourceCall = useMemo(
    () => workspace.dashboard.calls.find((call) => call.call_id === issue?.representative_calls[0]?.call_id) ?? workspace.dashboard.calls[0] ?? null,
    [issue, workspace.dashboard.calls],
  );
  const [state, setState] = useState<CallState>("active");
  const [stage, setStage] = useState(1);
  const [arOpen, setArOpen] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [prismPreview, setPrismPreview] = useState(false);
  const [isNarrating, setIsNarrating] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const narrationTimersRef = useRef<number[]>([]);

  const intent = titleCase(issue?.issue ?? "Payment posting question");
  const evidenceText = sourceCall?.summary ?? "The customer needs a clear explanation of the current servicing status and the next approved action.";
  const guardrail = state === "active"
    ? "Do not promise a posting date. Confirm the transaction status, explain the next step, and offer a human review if the customer disputes the result."
    : state === "supervisor"
      ? "Human supervisor owns the next response. Alex keeps the evidence packet visible and does not continue speaking."
      : "The customer received the approved next step. Capture the outcome for later evaluation.";

  useEffect(() => {
    if (!cameraOn || !videoRef.current) return;
    let cancelled = false;
    async function startCamera() {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = stream;
        videoRef.current!.srcObject = stream;
        await videoRef.current!.play().catch(() => undefined);
        setCameraError(null);
      } catch {
        setCameraOn(false);
        setCameraError("Camera access is unavailable. AR preview is still available without a camera background.");
      }
    }
    void startCamera();
    return () => { cancelled = true; };
  }, [cameraOn]);

  useEffect(() => () => {
    stopCamera(streamRef);
    stopNarration();
  }, []);

  function narrate() {
    if (!("speechSynthesis" in window)) return;
    stopNarration();
    const briefing = [
      `Alex has identified ${intent}.`,
      "The account context is ready. Alex will explain the approved next step without promising an unverified outcome.",
      "If the customer disputes the result or asks for an exception, Alex will pause and request a human supervisor.",
      "The handoff packet includes the call context, the evidence source, and the recommended next action.",
    ];
    const voices = window.speechSynthesis.getVoices();
    const preferredVoice = voices.find((voice) => /Samantha|Ava|Jenny|Aria|Zira|Guy|Davis/i.test(voice.name)) ?? voices.find((voice) => voice.lang.startsWith("en"));
    setIsNarrating(true);
    briefing.forEach((line, index) => {
      const timer = window.setTimeout(() => {
        setStage(index);
        const utterance = new SpeechSynthesisUtterance(line);
        if (preferredVoice) utterance.voice = preferredVoice;
        utterance.rate = 0.96;
        utterance.pitch = 1;
        if (index === briefing.length - 1) {
          utterance.onend = () => setIsNarrating(false);
          utterance.onerror = () => setIsNarrating(false);
        }
        window.speechSynthesis.speak(utterance);
      }, index * 3600);
      narrationTimersRef.current.push(timer);
    });
  }

  function stopNarration() {
    narrationTimersRef.current.forEach((timer) => window.clearTimeout(timer));
    narrationTimersRef.current = [];
    window.speechSynthesis?.cancel();
    setIsNarrating(false);
  }

  return (
    <section className="alex-agent-page">
      <header className="alex-agent-header">
        <div>
          <p className="section-kicker">AI Voice Agent</p>
          <h2>Alex is handling a live servicing conversation.</h2>
          <p>One calm operating view for the call state, the evidence behind it, and a safe handoff when a person needs to take over.</p>
        </div>
        <div className={`alex-agent-state ${state}`}>
          <i />
          {state === "active" ? "Alex is listening" : state === "supervisor" ? "Supervisor is connected" : "Call outcome recorded"}
        </div>
      </header>

      <div className="alex-agent-layout">
        <article className="alex-call-card">
          <div className="alex-card-heading">
            <div><span>Live call</span><h3>Customer servicing support</h3></div>
            <span className="alex-call-timer">02:18</span>
          </div>
          <div className="alex-wave" aria-label="Simulated voice activity">
            {Array.from({ length: 28 }, (_, index) => <i key={index} style={{ height: `${20 + ((index * 17) % 68)}%` }} />)}
          </div>
          <div className="alex-live-copy">
            <span>{state === "supervisor" ? "Supervisor message" : "Alex's current response"}</span>
            <p>{state === "supervisor" ? "I have the call context. I will review the payment history with you and explain the next available action." : "I can see why that is confusing. Let me confirm what happened with the payment and walk through the next step with you."}</p>
          </div>
          <div className="alex-call-actions">
            <button type="button" className="primary-button" onClick={() => setState("supervisor")} disabled={state !== "active"}><UserRound size={16} /> Request human handoff</button>
            <button type="button" className="ghost-button" onClick={() => setState("complete")} disabled={state === "complete"}><CheckCircle2 size={16} /> Mark outcome</button>
          </div>
        </article>

        <article className="alex-decision-card">
          <div className="alex-card-heading"><div><span>Alex decision state</span><h3>{intent}</h3></div><Bot size={20} /></div>
          <div className="alex-confidence"><span>Confidence to continue</span><strong>{state === "active" ? "82%" : state === "supervisor" ? "Human review" : "Closed"}</strong><div><i style={{ width: state === "active" ? "82%" : "100%" }} /></div></div>
          <div className="alex-stepper">
            {STAGES.map((label, index) => <button type="button" key={label} className={index <= stage ? "active" : ""} onClick={() => setStage(index)}><i>{index < stage ? <CheckCircle2 size={14} /> : index + 1}</i><span>{label}</span></button>)}
          </div>
          <div className="alex-guardrail"><ShieldCheck size={18} /><div><strong>Guardrail</strong><p>{guardrail}</p></div></div>
        </article>

        <article className="alex-evidence-card">
          <div className="alex-card-heading"><div><span>Evidence packet</span><h3>Why Alex chose this path</h3></div><Sparkles size={19} /></div>
          <p>{evidenceText}</p>
          <div className="alex-evidence-meta"><span>{issue?.count ?? 0} related calls</span><span>{sourceCall?.call_id ?? "Local evidence"}</span></div>
          <button type="button" className="text-action" onClick={() => sourceCall && onOpenCall(sourceCall.call_id)}>Open source call <ChevronRight size={15} /></button>
        </article>

        <article className="alex-ar-entry">
          <div><span>Spatial decision view</span><h3>Put the same handoff context on a tablet.</h3><p>Use browser AR to keep the call state, evidence, and supervisor cue visible while training or observing a handoff.</p></div>
          <button type="button" className="primary-button" onClick={() => setArOpen(true)}><Camera size={16} /> Open tablet AR</button>
          <small>Future hardware: this exact decision card can be mirrored into a Pepper's Ghost prism for shared supervisor training.</small>
        </article>
      </div>

      {arOpen ? <div className="alex-ar-modal" role="dialog" aria-modal="true" aria-label="Alex tablet AR view">
        <div className="alex-ar-modal-shell">
          <header><div><span>Alex · tablet AR</span><h3>Decision context stays visible during the handoff.</h3></div><button type="button" className="ghost-button" onClick={() => { setArOpen(false); setCameraOn(false); stopCamera(streamRef); }}>Close</button></header>
          <div className="alex-ar-toolbar"><button type="button" className="ghost-button" onClick={() => setCameraOn((value) => !value)}><Camera size={15} /> {cameraOn ? "Disable camera" : "Enable camera"}</button><button type="button" className="ghost-button" onClick={() => setPrismPreview((value) => !value)}><Sparkles size={15} /> {prismPreview ? "Show tablet view" : "Show prism preview"}</button><button type="button" className="ghost-button" onClick={isNarrating ? stopNarration : narrate}><Volume2 size={15} /> {isNarrating ? "Stop narration" : "Run narrated handoff"}</button></div>
          {cameraError ? <p className="alex-camera-error">{cameraError}</p> : null}
          <div className={`alex-ar-stage ${prismPreview ? "prism" : ""}`}>
            {cameraOn && !prismPreview ? <video ref={videoRef} autoPlay muted playsInline /> : null}
            <div className="alex-ar-grid" />
            <div className="alex-ar-card">
              <div><span>Alex handoff</span><strong>{intent}</strong></div>
              <p>{state === "supervisor" ? "Human supervisor is reviewing the active call." : "Alex has prepared an evidence-linked next step for supervisor review."}</p>
              <div><small>Source</small><b>{sourceCall?.call_id ?? "Evidence packet"}</b><small>State</small><b>{state === "active" ? "Review ready" : state === "supervisor" ? "Human connected" : "Outcome recorded"}</b></div>
            </div>
            {prismPreview ? <div className="alex-prism-label">Future training display · Pepper's Ghost prism mirrors this card for a shared team view</div> : <div className="alex-ar-instruction">Move the tablet to place the decision card near the call team. The camera is optional for this Beta preview.</div>}
          </div>
        </div>
      </div> : null}
    </section>
  );
}

function stopCamera(ref: React.MutableRefObject<MediaStream | null>) {
  ref.current?.getTracks().forEach((track) => track.stop());
  ref.current = null;
}
