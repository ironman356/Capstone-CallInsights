import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import WorkspaceSidebar, { type WorkspaceSidebarProps } from "../components/WorkspaceSidebar";
import { reviewCalls, type ReviewCall, type ReviewTurn } from "./transcriptReviewData";
import "./transcriptReview.css";

type Connection = { id: string; title: string; turns: number[]; side: "agent" | "analysis"; tone: string };
type EvidencePath = { id: string; d: string; x: number; y: number; startX: number; startY: number; tone: string; offscreen: string; sourceId: string; sourceSide: string; sourceOffscreen: string; clipTop: number; clipBottom: number };

function formatSeconds(seconds: number) { return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`; }

function EvidenceConnections({ workspace, connections, turn, call }: { workspace: RefObject<HTMLDivElement | null>; connections: Connection[]; turn: number | null; call: ReviewCall }) {
  const [paths, setPaths] = useState<EvidencePath[]>([]);

  useEffect(() => {
    const root = workspace.current;
    if (!root) return;
    let frame = 0;
    function measure() {
      if (!root) return;
      const bounds = root.getBoundingClientRect();
      const transcript = root.querySelector(".tr-turns")!.getBoundingClientRect();
      const panel = root.querySelector(".tr-transcript-panel")!.getBoundingClientRect();
      const next: EvidencePath[] = [];
      for (const connection of connections) {
        const item = root.querySelector<HTMLElement>(`[data-connection-id="${connection.id}"]`);
        if (!item || !item.getClientRects().length) continue;
        const source = item.getBoundingClientRect();
        const clip = item.closest(".tr-panel-content")!.getBoundingClientRect();
        const sourceOffscreen = source.bottom <= clip.top ? "above" : source.top >= clip.bottom ? "below" : "";
        const left = connection.side === "agent";
        const startX = (left ? source.right : source.left) - bounds.left;
        const startY = Math.max(clip.top + 8, Math.min(source.top + 33, clip.bottom - 8)) - bounds.top;
        for (const index of turn === null ? connection.turns : [turn]) {
          const message = root.querySelector<HTMLElement>(`[data-turn="${index}"] .tr-message`);
          if (!message || !message.getClientRects().length) continue;
          const target = message.getBoundingClientRect();
          const siblings = connections.filter((item) => item.side === connection.side);
          const portOffset = turn === null ? 0 : (siblings.indexOf(connection) - (siblings.length - 1) / 2) * 8;
          const visibleTop = Math.max(transcript.top + 6, target.top + 4);
          const visibleBottom = Math.min(transcript.bottom - 6, target.bottom - 4);
          const offscreen = visibleTop > visibleBottom ? `${call.turns[index].time} ${target.top < transcript.top ? "above" : "below"}` : "";
          const corridor = (left ? panel.left + 10 : panel.right - 10) - bounds.left;
          const x = offscreen ? corridor : (left ? target.left : target.right) - bounds.left;
          const y = (offscreen ? Math.max(transcript.top + 12, Math.min(target.top + target.height / 2, transcript.bottom - 12)) : Math.max(visibleTop, Math.min(target.top + target.height / 2 + portOffset, visibleBottom))) - bounds.top;
          const direction = left ? 1 : -1;
          const vertical = y >= startY ? 1 : -1;
          const radius = Math.min(8, Math.abs(y - startY) / 2, Math.abs(corridor - startX) / 2, Math.abs(x - corridor) / 2);
          // The vertical run stays in the gutter so links never cross another message.
          const d = `M ${startX} ${startY} H ${corridor - direction * radius} Q ${corridor} ${startY} ${corridor} ${startY + vertical * radius} V ${y - vertical * radius} Q ${corridor} ${y} ${corridor + direction * radius} ${y} H ${x}`;
          next.push({ id: `${connection.id}-${index}`, d, x, y, startX, startY, tone: connection.tone, offscreen, sourceId: connection.id, sourceSide: connection.side, sourceOffscreen, clipTop: clip.top - bounds.top, clipBottom: clip.bottom - bounds.top });
        }
      }
      setPaths(next);
    }
    function schedule() { cancelAnimationFrame(frame); frame = requestAnimationFrame(measure); }
    measure();
    const observer = new ResizeObserver(schedule);
    observer.observe(root);
    root.querySelectorAll("[data-connection-id], .tr-message, .tr-panel-content").forEach((element) => observer.observe(element));
    root.addEventListener("scroll", schedule, true);
    window.addEventListener("resize", schedule);
    return () => { observer.disconnect(); root.removeEventListener("scroll", schedule, true); window.removeEventListener("resize", schedule); cancelAnimationFrame(frame); };
  }, [workspace, connections, turn, call]);

  const clipped = new Map<string, EvidencePath[]>();
  paths.filter((path) => path.sourceOffscreen).forEach((path) => { const key = `${path.sourceSide}-${path.sourceOffscreen}`; clipped.set(key, [...(clipped.get(key) ?? []), path]); });
  return <><svg className="tr-connections" aria-hidden="true">{paths.map((path) => <g key={path.id} data-edge={path.id} data-tone={path.tone} data-source-position={path.sourceOffscreen} className="tr-connection">
    <path className="tr-connection-halo" d={path.d} /><path className="tr-connection-line" d={path.d} />
    <circle cx={path.startX} cy={path.startY} r="3" /><circle cx={path.x} cy={path.y} r="4" />
    {path.offscreen && <text x={path.x} y={path.y - 9} textAnchor="middle">{path.offscreen}</text>}
  </g>)}</svg>{[...clipped].map(([key, group]) => <span className="tr-hidden-links" key={key} style={{ left: group[0].startX + (group[0].sourceSide === "agent" ? -132 : 6), top: group[0].sourceOffscreen === "above" ? group[0].clipTop + 3 : group[0].clipBottom - 26 }}>{new Set(group.map((path) => path.sourceId)).size} linked {new Set(group.map((path) => path.sourceId)).size === 1 ? "note" : "notes"} {group[0].sourceOffscreen}</span>)}</>;
}

function HighlightedText({ turn, active }: { turn: ReviewTurn; active: boolean }) {
  const index = turn.highlight ? turn.text.indexOf(turn.highlight) : -1;
  if (!active || !turn.highlight || index < 0) return turn.text;
  return <>{turn.text.slice(0, index)}<mark>{turn.highlight}</mark>{turn.text.slice(index + turn.highlight.length)}</>;
}

function EvidenceLinks({ call, turns, onSelect }: { call: ReviewCall; turns: number[]; onSelect: (turn: number) => void }) {
  return <div className="tr-evidence"><span>At</span>{turns.map((index) => <button key={index} onClick={(event) => { event.stopPropagation(); onSelect(index); }} aria-label={`Show ${call.turns[index].speaker} turn at ${call.turns[index].time}`}>{call.turns[index].time}</button>)}</div>;
}

function rate(count: number, total: number) { return `${(count / total * 100).toFixed(1)}%`; }
function pointChange(value: number) {
  const rounded = Number(value.toFixed(1));
  return `${rounded > 0 ? "+" : rounded < 0 ? "−" : ""}${Math.abs(rounded).toFixed(1)} pp`;
}
function timeChange(seconds: number) { return `${seconds > 0 ? "+" : seconds < 0 ? "−" : ""}${formatSeconds(Math.abs(seconds))}`; }

export default function TranscriptReviewPage({ theme, onNavigate, onToggleTheme, header, message, error }: Pick<WorkspaceSidebarProps, "theme" | "onNavigate" | "onToggleTheme"> & { header: ReactNode; message: string | null; error: string | null }) {
  const [callIndex, setCallIndex] = useState(0);
  const call = reviewCalls[callIndex];
  const [selectedBehaviorId, setSelectedBehaviorId] = useState(call.defaultBehavior);
  const selectedBehavior = call.behaviors.find((item) => item.id === selectedBehaviorId) ?? call.behaviors[0];
  const { issue, taken } = selectedBehavior.analysis;
  const better = selectedBehavior.rating === "bad" ? selectedBehavior.analysis.better : null;
  const cohorts = better ? [taken, better] : [taken];
  const totalCalls = cohorts.reduce((total, cohort) => total + cohort.calls, 0);
  const [hovered, setHovered] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(call.defaultBehavior);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "agent" | "customer">("all");
  const [activeMobilePanel, setActiveMobilePanel] = useState("transcript");
  const workspaceRef = useRef<HTMLDivElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const analysisRef = useRef<HTMLDivElement>(null);
  const turnRefs = useRef<(HTMLElement | null)[]>([]);
  const searchRef = useRef<HTMLInputElement>(null);
  const connections = useMemo<Connection[]>(() => [
    ...call.behaviors.map((item) => ({ id: item.id, title: item.title, turns: item.evidence, side: "agent" as const, tone: item.rating })),
    { id: "analysis", title: selectedBehavior.title, turns: selectedBehavior.evidence, side: "analysis", tone: selectedBehavior.rating },
  ], [call, selectedBehavior]);
  const active = hovered ?? pinned;
  const activeTurn = active?.startsWith("turn-") ? Number(active.slice(5)) : null;
  const activeConnections = useMemo(() => connections.filter((item) => {
    if (activeTurn !== null) return item.turns.includes(activeTurn);
    if (active === selectedBehavior.id || active === "analysis") return item.id === selectedBehavior.id || item.id === "analysis";
    return item.id === active;
  }), [connections, active, activeTurn, selectedBehavior]);
  const linkedTurns = new Set(activeTurn === null ? activeConnections.flatMap((item) => item.turns) : [activeTurn]);
  const visibleTurns = call.turns.map((turn, index) => ({ turn, index })).filter(({ turn }) =>
    (filter === "all" || turn.speaker.toLowerCase() === filter) && (!query.trim() || turn.text.toLowerCase().includes(query.trim().toLowerCase())),
  );
  const hiddenEvidence = [...linkedTurns].filter((index) => !visibleTurns.some((item) => item.index === index)).length;
  const activeTone = activeConnections.find((item) => item.id === active)?.tone ?? (activeConnections.some((item) => item.tone === "bad") ? "bad" : activeConnections.length ? "good" : "neutral");

  useEffect(() => { document.title = `${call.id} · Call Review`; }, [call.id]);
  useLayoutEffect(() => { analysisRef.current?.scrollTo({ top: 0 }); }, [call.id, selectedBehavior.id]);

  function clearConnection() { setHovered(null); setPinned(null); }
  function changeCall(index: number) {
    setCallIndex(index);
    setSelectedBehaviorId(reviewCalls[index].defaultBehavior);
    setPinned(reviewCalls[index].defaultBehavior);
    setHovered(null);
    setQuery("");
    setFilter("all");
    transcriptRef.current?.scrollTo({ top: 0 });
  }
  function revealElements(container: HTMLElement | null, candidates: (HTMLElement | null | undefined)[]) {
    const elements = candidates.filter((element) => element && element.getClientRects().length);
    if (!container || !elements.length) return;
    const bounds = container.getBoundingClientRect();
    const top = Math.min(...elements.map((element) => element!.getBoundingClientRect().top));
    const bottom = Math.max(...elements.map((element) => element!.getBoundingClientRect().bottom));
    if (top < bounds.top + 16 || bottom > bounds.bottom - 16) {
      container.scrollTo({ top: container.scrollTop + top - bounds.top - (bottom - top <= bounds.height - 32 ? (bounds.height - (bottom - top)) / 2 : 16), behavior: "instant" });
    }
  }
  function revealTurns(indices: number[]) { revealElements(transcriptRef.current, indices.map((index) => turnRefs.current[index])); }
  function selectBehavior(id: string) {
    setSelectedBehaviorId(id);
    setPinned(id);
    setHovered(null);
    if (window.matchMedia("(max-width: 1179px)").matches) {
      setActiveMobilePanel("analysis");
      requestAnimationFrame(() => analysisRef.current?.focus({ preventScroll: true }));
    }
  }
  function evidenceProps(id: string) {
    const item = connections.find((connection) => connection.id === id)!;
    return {
      "data-connection-id": id,
      "data-tone": item.tone,
      "data-linked": activeConnections.some((connection) => connection.id === id),
      onPointerEnter: (event: React.PointerEvent) => { if (event.pointerType !== "touch") setHovered(id); },
      onPointerLeave: () => setHovered(null),
      onFocus: () => setHovered(id),
      onBlur: (event: React.FocusEvent) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setHovered(null); },
    };
  }
  function jumpToTurn(index: number) {
    setQuery("");
    setFilter("all");
    setHovered(null);
    setPinned(`turn-${index}`);
    setActiveMobilePanel("transcript");
    requestAnimationFrame(() => { revealTurns([index]); turnRefs.current[index]?.focus({ preventScroll: true }); });
  }
  useEffect(() => {
    function revealActive() {
      if (!window.matchMedia("(min-width: 1180px)").matches) return;
      if (activeTurn === null) revealTurns(activeConnections.flatMap((item) => item.turns));
      if (activeTurn !== null || hovered === "analysis" || (pinned && !hovered)) {
        const groups = new Map<HTMLElement, HTMLElement[]>();
        for (const connection of activeConnections) {
          const item = workspaceRef.current?.querySelector<HTMLElement>(`[data-connection-id="${connection.id}"]`);
          const container = item?.closest<HTMLElement>(".tr-panel-content");
          if (!item || !container || container === analysisRef.current) continue;
          if (activeTurn === null && hovered !== "analysis") {
            const itemBounds = item.getBoundingClientRect();
            const containerBounds = container.getBoundingClientRect();
            if (itemBounds.bottom > containerBounds.top && itemBounds.top < containerBounds.bottom) continue;
          }
          groups.set(container, [...(groups.get(container) ?? []), item]);
        }
        groups.forEach((items, container) => revealElements(container, items));
      }
    }
    revealActive();
    window.addEventListener("resize", revealActive);
    return () => window.removeEventListener("resize", revealActive);
  }, [activeConnections, activeTurn, pinned, hovered]);

  return <div className="dashboard-shell tr-shell" data-review-theme={theme}>
    <WorkspaceSidebar page="transcript-review" theme={theme} onNavigate={onNavigate} onToggleTheme={onToggleTheme} />
    <div className="dashboard-main tr-review-main">
      {header}
      {message && <div className="flash-banner success" role="status">{message}</div>}
      {error && <div className="flash-banner error" role="alert">{error}</div>}
    <div className="tr-app" onKeyDown={(event) => { if (event.key === "Escape") clearConnection(); }}>
      <a className="tr-skip" href="#tr-transcript">Skip to transcript</a>
      <main className="tr-main">
        <section className="tr-call-picker" aria-label="Selected transcript"><label htmlFor="tr-call">Call</label><div className="tr-select-wrap"><select id="tr-call" value={callIndex} onChange={(event) => changeCall(Number(event.target.value))}>{reviewCalls.map((item, index) => <option key={item.id} value={index}>{item.id} · {item.title}</option>)}</select><ChevronDown size={14} /></div></section>
        <nav className="tr-mobile-tabs" aria-label="Review panels">{[["agent", "Agent Behavior"], ["transcript", "Transcript"], ["analysis", "Call Analysis"]].map(([key, label]) => <button key={key} aria-pressed={activeMobilePanel === key} onClick={() => { setActiveMobilePanel(key); setHovered(null); }}>{label}</button>)}</nav>

        <div className="tr-workspace" ref={workspaceRef} data-mobile-panel={activeMobilePanel}>
          <aside className="tr-panel tr-agent-panel" aria-labelledby="tr-agent-heading">
            <div className="tr-panel-heading"><h2 id="tr-agent-heading">Agent Behavior</h2><span className="tr-count">{call.behaviors.length} observations</span></div>
            <div className="tr-panel-content tr-behaviors">{call.behaviors.map((behavior) => <article key={behavior.id} className="tr-behavior" data-rating={behavior.rating} data-selected={selectedBehavior.id === behavior.id} {...evidenceProps(behavior.id)} onClick={(event) => { if (!(event.target as HTMLElement).closest("button")) selectBehavior(behavior.id); }}>
              <div className="tr-behavior-meta"><EvidenceLinks call={call} turns={behavior.evidence} onSelect={jumpToTurn} /></div>
              <button className="tr-behavior-select" aria-pressed={selectedBehavior.id === behavior.id} aria-label={`Analyze ${behavior.title}. ${behavior.rating === "good" ? "Positive" : "Negative"} behavior.`} onClick={() => selectBehavior(behavior.id)}><strong>{behavior.title}</strong><span>{behavior.detail}</span></button>
            </article>)}</div>
          </aside>

          <section id="tr-transcript" className="tr-panel tr-transcript-panel" aria-labelledby="tr-transcript-heading">
            <div className="tr-panel-heading"><h2 id="tr-transcript-heading">Transcript</h2><span className="tr-count">{call.turns.length} messages</span></div>
            <div className="tr-transcript-toolbar"><div className="tr-search"><Search size={15} /><input ref={searchRef} type="search" value={query} onChange={(event) => { setQuery(event.target.value); setHovered(null); }} placeholder="Find a word or phrase" aria-label="Find in transcript" />{query && <button className="tr-clear" aria-label="Clear search" onClick={() => { setQuery(""); searchRef.current?.focus(); }}><X size={14} /></button>}</div><div className="tr-turn-filter"><select value={filter} onChange={(event) => { setFilter(event.target.value as typeof filter); setHovered(null); }} aria-label="Filter speaker"><option value="all">Both speakers</option><option value="agent">Agent only</option><option value="customer">Customer only</option></select><ChevronDown size={13} /></div></div>
            <div className="tr-turns" ref={transcriptRef} tabIndex={0} aria-label="Scrollable transcript"><div className="tr-call-start">Start of call</div>
              {visibleTurns.map(({ turn, index }) => <article key={`${call.id}-${index}`} ref={(element) => { turnRefs.current[index] = element; }} data-turn={index} data-linked={linkedTurns.has(index)} data-tone={activeTone} className={`tr-turn tr-turn-${turn.speaker.toLowerCase()} ${pinned === `turn-${index}` ? "tr-turn-selected" : ""}`} tabIndex={0} aria-label={`${turn.speaker} at ${turn.time}`} onPointerEnter={(event) => { if (event.pointerType !== "touch") setHovered(`turn-${index}`); }} onPointerLeave={() => setHovered(null)} onFocus={() => setHovered(`turn-${index}`)} onBlur={() => setHovered(null)} onClick={() => setPinned((current) => current === `turn-${index}` ? null : `turn-${index}`)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setPinned((current) => current === `turn-${index}` ? null : `turn-${index}`); } }}><div className="tr-turn-meta"><strong>{turn.speaker}</strong><time>{turn.time}</time></div><div className="tr-message"><p><HighlightedText turn={turn} active={linkedTurns.has(index)} /></p></div></article>)}
              {visibleTurns.length === 0 && <div className="tr-no-results"><h3>No matching messages</h3><p>Try another phrase or choose both speakers.</p><button className="tr-button" onClick={() => { setQuery(""); setFilter("all"); }}>Clear filters</button></div>}
              {visibleTurns.length > 0 && <div className="tr-call-start tr-call-end">End of call at {call.duration}</div>}
            </div>
            <div className="tr-transcript-footer"><span className="tr-hover-hint">Hover to trace evidence. Select a behavior to analyze it.</span><span className="tr-tap-hint">Select a behavior to open Call Analysis.</span><button onClick={() => jumpToTurn(selectedBehavior.turn)}>Go to {call.turns[selectedBehavior.turn].time}</button></div>
          </section>

          <aside className="tr-panel tr-analysis-panel" aria-labelledby="tr-analysis-heading">
            <div className="tr-panel-heading"><h2 id="tr-analysis-heading">Call Analysis</h2><span className="tr-count">{better ? "Mock comparison" : "Mock data"}</span></div>
            <div className="tr-panel-content" ref={analysisRef} tabIndex={-1} aria-label="Selected behavior analysis">
              <article className="tr-analysis-detail" data-behavior-id={selectedBehavior.id} {...evidenceProps("analysis")}>
                <dl className="tr-analysis-framework">
                  <div className="tr-analysis-selected" data-field="issue"><dt>Issue identified</dt><dd><h3 aria-live="polite">{issue}</h3><EvidenceLinks call={call} turns={selectedBehavior.evidence} onSelect={jumpToTurn} /></dd></div>
                  <div data-field="taken"><dt>Approach taken</dt><dd>{taken.label}</dd></div>
                  {better && <div data-field="better"><dt>Better approach</dt><dd>{better.label}</dd></div>}
                </dl>
                <section className="tr-analysis-cohort"><div><h4>Supporting stats</h4><span>{totalCalls.toLocaleString()} calls · Last 90 days</span></div><p>{call.comparisonScope}</p></section>
                <table className="tr-analysis-table" data-comparison={Boolean(better)} aria-label={better ? "Approach outcome comparison" : "Approach outcome statistics"}><thead><tr><th scope="col">Metric</th><th scope="col"><span className="tr-wide-header">Approach </span>taken<small>{taken.calls.toLocaleString()} calls</small></th>{better && <><th scope="col">Better<span className="tr-wide-header"> approach</span><small>{better.calls.toLocaleString()} calls</small></th><th scope="col" className="tr-stat-change">Difference</th></>}</tr></thead><tbody>
                  {([['Resolved', 'resolved'], ['Repeat in 7 days', 'repeat7d'], ['Transferred', 'transferred']] as const).map(([label, key]) => <tr key={key} data-outcome={key}><th scope="row">{label}</th>{cohorts.map(cohort => <td key={cohort.label}><strong>{rate(cohort[key], cohort.calls)}</strong><small>{cohort[key]} of {cohort.calls}</small></td>)}{better && <td className="tr-stat-change"><strong>{pointChange(better[key] / better.calls * 100 - taken[key] / taken.calls * 100)}</strong></td>}</tr>)}
                  <tr data-outcome="handle"><th scope="row">Handle time</th>{cohorts.map(cohort => <td key={cohort.label}><strong>{formatSeconds(cohort.averageHandleSeconds)}</strong><small>± {formatSeconds(cohort.handleStdDevSeconds)}</small></td>)}{better && <td className="tr-stat-change"><strong>{timeChange(better.averageHandleSeconds - taken.averageHandleSeconds)}</strong><small>{timeChange(better.handleStdDevSeconds - taken.handleStdDevSeconds)}</small></td>}</tr>
                  {([['Median time', 'medianHandleSeconds'], ['P90 time', 'p90HandleSeconds']] as const).map(([label, key]) => <tr key={key} data-outcome={key}><th scope="row">{label}</th>{cohorts.map(cohort => <td key={cohort.label}><strong>{formatSeconds(cohort[key])}</strong></td>)}{better && <td className="tr-stat-change"><strong>{timeChange(better[key] - taken[key])}</strong></td>}</tr>)}
                </tbody></table>
              </article>
            </div>
          </aside>
          <EvidenceConnections key={`${call.id}-${query}-${filter}-${activeMobilePanel}`} workspace={workspaceRef} connections={activeConnections} turn={activeTurn} call={call} />
        </div>
        <div className="tr-trace-status" role="status">{hiddenEvidence ? `${hiddenEvidence} linked ${hiddenEvidence === 1 ? "message is" : "messages are"} hidden by your filters. Use a timestamp to open them.` : active ? `${linkedTurns.size} linked ${linkedTurns.size === 1 ? "message" : "messages"}` : ""}</div>
        <footer className="tr-page-footer">Sample transcript · All comparison statistics are mocked</footer>
      </main>
    </div>
    </div>
  </div>;
}
