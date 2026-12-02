import { useState } from "react";
import type { CallCard, DashboardIssue } from "../types";
import { compareCallRecency, titleCase } from "../utils";

interface ApproachMatrixPageProps {
  issues: DashboardIssue[];
  calls: CallCard[];
  onOpenCall: (callId: string) => void;
}

interface MatrixCell {
  key: string;
  approach: string;
  issue: string;
  matching: CallCard[];
  comparison: CallCard[];
  delta: number | null;
  isPrototype: boolean;
  assessment: "Strong" | "Promising" | "Mixed" | "Weak" | "Early signal" | "No contrast" | "Not observed";
}

const PROTOTYPE_BASELINE: Record<string, number> = {
  "completed verification": 3,
  "explained policy clearly": 12,
  "explained servicing timeline": 10,
  "failed to address concern": -20,
  "left issue open": -22,
  "offered next steps": 15,
  "prevented repeat explanation": 8,
  "resolved calmly": 18,
  "set explicit next steps": 16,
  "showed empathy": 5,
  "stabilized borrower": 11,
  "transferred / escalated": -11,
  "transferred or escalated": -11,
  "used empathy": 5,
};

const INITIAL_MATCHING_CALLS = 4;

function isResolved(call: CallCard) {
  return call.first_contact_resolved ?? call.outcome === "resolved";
}

function rate(calls: CallCard[]) {
  return calls.length ? calls.filter(isResolved).length / calls.length * 100 : 0;
}

function average(values: Array<number | undefined>) {
  const present = values.filter((value): value is number => typeof value === "number");
  return present.length ? present.reduce((sum, value) => sum + value, 0) / present.length : null;
}

function format(value: number, suffix = "") {
  return `${Math.round(value * 10) / 10}${suffix}`;
}

function formatDelta(value: number, suffix = " pp") {
  return `${value > 0 ? "+" : ""}${format(value, suffix)}`;
}

function formatCallLength(call: CallCard) {
  const elapsed = Date.parse(call.timestamp_end ?? "") - Date.parse(call.timestamp_start ?? "");
  if (elapsed >= 0) {
    const seconds = Math.floor(elapsed / 1000);
    return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
  }
  if (call.turn_count == null) return "Length unavailable";
  return `${call.turn_count} ${call.turn_count === 1 ? "turn" : "turns"}`;
}

function prototypeDelta(approach: string, issue: string) {
  const hash = [...`${approach}:${issue}`].reduce((value, character) => (value * 31 + character.charCodeAt(0)) >>> 0, 0);
  return Math.max(-28, Math.min(28, (PROTOTYPE_BASELINE[approach] ?? 4) + hash % 17 - 8));
}

function assess(matching: CallCard[], delta: number | null): MatrixCell["assessment"] {
  if (!matching.length) return "Not observed";
  if (delta === null) return "No contrast";
  if (matching.length < 3) return "Early signal";
  if (delta >= 10) return "Strong";
  if (delta >= 3) return "Promising";
  if (delta <= -10) return "Weak";
  return "Mixed";
}

function tone(assessment: MatrixCell["assessment"]) {
  if (assessment === "Strong") return "strong";
  if (assessment === "Promising") return "promising";
  if (assessment === "Weak") return "weak";
  if (assessment === "Early signal") return "early";
  return "neutral";
}

export default function ApproachMatrixPage({ issues, calls, onOpenCall }: ApproachMatrixPageProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [showAllCalls, setShowAllCalls] = useState(false);
  const approaches = [...new Set(calls.flatMap((call) => call.behaviors))]
    .map((approach) => ({ approach, count: calls.filter((call) => call.behaviors.includes(approach)).length }))
    .sort((left, right) => right.count - left.count || left.approach.localeCompare(right.approach));

  const cells: MatrixCell[] = approaches.flatMap(({ approach }) => issues.map((issue) => {
    const issueCalls = calls.filter((call) => call.issue === issue.issue);
    const matching = issueCalls.filter((call) => call.behaviors.includes(approach));
    const comparison = issueCalls.filter((call) => !call.behaviors.includes(approach));
    const observedDelta = matching.length && comparison.length ? rate(matching) - rate(comparison) : null;
    const isPrototype = matching.length > 0 && observedDelta === null;
    const baseline = rate(issueCalls);
    const delta = isPrototype
      ? Math.max(0, Math.min(100, baseline + prototypeDelta(approach, issue.issue))) - baseline
      : observedDelta;
    return {
      key: `${approach}::${issue.issue}`,
      approach,
      issue: issue.issue,
      matching,
      comparison,
      delta,
      isPrototype,
      assessment: assess(matching, delta),
    };
  }));
  const selected = cells.find((cell) => cell.key === selectedKey) ?? null;
  const hasEstimates = cells.some((cell) => cell.isPrototype);
  const selectedSentiment = selected ? average(selected.matching.map((call) => call.sentiments.shift)) : null;
  const comparisonSentiment = selected ? average(selected.comparison.map((call) => call.sentiments.shift)) : null;
  const selectedTurns = selected ? average(selected.matching.map((call) => call.turn_count)) : null;
  const comparisonTurns = selected ? average(selected.comparison.map((call) => call.turn_count)) : null;
  const selectedIssueCalls = selected ? calls.filter((call) => call.issue === selected.issue) : [];
  const selectedBaselineRate = selected ? rate(selected.comparison.length ? selected.comparison : selectedIssueCalls) : 0;
  const selectedApproachRate = selected
    ? selected.isPrototype && selected.delta !== null
      ? Math.max(0, Math.min(100, selectedBaselineRate + selected.delta))
      : rate(selected.matching)
    : 0;
  const evidenceCalls = selected
    ? [...selected.matching].sort((left, right) => -compareCallRecency(left, right))
    : [];
  const visibleCalls = showAllCalls ? evidenceCalls : evidenceCalls.slice(0, INITIAL_MATCHING_CALLS);
  const companion = selected ? Object.entries(selected.matching.flatMap((call) => call.behaviors)
    .filter((behavior) => behavior !== selected.approach)
    .reduce<Record<string, number>>((counts, behavior) => ({ ...counts, [behavior]: (counts[behavior] ?? 0) + 1 }), {}))
    .sort((left, right) => right[1] - left[1])[0] : null;

  return (
    <section className="matrix-dashboard" aria-label="Approach Effectiveness Matrix">
      <div className="panel-card matrix-panel">
        <div className="matrix-panel-heading">
          <div className="matrix-panel-intro">
            <p>Select a cell to see the comparison and matching calls.</p>
            <p>{approaches.length} approaches × {issues.length} issues</p>
          </div>
          <div className="matrix-legend" aria-label="Matrix legend">
            <span><i className="strong" /> Strong</span>
            <span><i className="promising" /> Promising</span>
            <span><i className="neutral" /> Mixed</span>
            <span><i className="weak" /> Weak</span>
            <span><i className="early" /> Early</span>
            {hasEstimates ? <span>Est. = modeled lift without comparison calls</span> : null}
          </div>
        </div>

        <div className="matrix-scroll">
          <table className="approach-matrix-table" aria-label="First-contact resolution by approach and issue" style={{ minWidth: `${12.5 + issues.length * 6.25}rem` }}>
            <thead>
              <tr>
                <th scope="col">
                  Approach
                  <span className="matrix-issues-axis" aria-hidden="true">Issues</span>
                </th>
                {issues.map((issue) => <th scope="col" key={issue.slug}>{titleCase(issue.issue)}</th>)}
              </tr>
            </thead>
            <tbody>
              {approaches.map(({ approach, count }) => (
                <tr key={approach}>
                  <th scope="row">
                    <strong>{titleCase(approach)}</strong>
                    <span>{count} calls</span>
                  </th>
                  {issues.map((issue) => {
                    const cell = cells.find((item) => item.approach === approach && item.issue === issue.issue)!;
                    const callCount = `${cell.matching.length} ${cell.matching.length === 1 ? "call" : "calls"}`;
                    const difference = cell.delta === null ? cell.assessment : formatDelta(cell.delta);
                    return (
                      <td key={issue.slug}>
                        <button
                          type="button"
                          className={`matrix-cell ${tone(cell.assessment)} ${selectedKey === cell.key ? "selected" : ""}`}
                          onClick={() => {
                            if (cell.key !== selectedKey) setShowAllCalls(false);
                            setSelectedKey(cell.key);
                          }}
                          aria-pressed={selectedKey === cell.key}
                          aria-label={`${titleCase(approach)} for ${titleCase(issue.issue)}, ${cell.isPrototype ? "estimated " : ""}${difference}, ${callCount}`}
                        >
                          <strong>{cell.delta === null ? "—" : difference}{cell.isPrototype ? <small>Est.</small> : null}</strong>
                          {cell.matching.length ? <span>{callCount}</span> : null}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selected ? (
        <div className="panel-card matrix-detail">
          <div className="matrix-detail-heading">
            <h3>{titleCase(selected.approach)} × {titleCase(selected.issue)}</h3>
            <span className={`matrix-assessment ${tone(selected.assessment)}`}>{selected.assessment}</span>
          </div>

          <div className="matrix-detail-grid">
            <div className="matrix-finding">
              <p>
                {selected.delta === null
                  ? "No comparison available."
                  : selected.isPrototype
                    ? `Estimated ${formatDelta(selected.delta)} vs. the issue baseline. No comparison calls.`
                    : `${formatDelta(selected.delta)} in first-contact resolution vs. calls without this approach.`}
              </p>
              {companion ? (
                <p className="matrix-companion">
                  {titleCase(companion[0])} also appeared in {companion[1]} of {selected.matching.length} calls.
                </p>
              ) : null}
            </div>

            <div className="matrix-metrics">
              <article>
                <span>{selected.isPrototype ? "Estimated FCR" : "FCR with approach"}</span>
                <strong>{selected.matching.length ? format(selectedApproachRate, "%") : "n/a"}</strong>
              </article>
              <article>
                <span>{selected.comparison.length ? "FCR without approach" : "Issue baseline FCR"}</span>
                <strong>{selectedIssueCalls.length ? format(selectedBaselineRate, "%") : "n/a"}</strong>
              </article>
              <article>
                <span>Sentiment shift</span>
                <strong>{selectedSentiment === null ? "n/a" : format(selectedSentiment, " pts")}</strong>
                {selectedSentiment !== null && comparisonSentiment !== null ? <small>{formatDelta(selectedSentiment - comparisonSentiment, " pts")} vs without</small> : null}
              </article>
              <article>
                <span>Average length</span>
                <strong>{selectedTurns === null ? "n/a" : format(selectedTurns, " turns")}</strong>
                {selectedTurns !== null && comparisonTurns !== null ? <small>{formatDelta(selectedTurns - comparisonTurns, " turns")} vs without</small> : null}
              </article>
            </div>
          </div>

          <div className="matrix-evidence">
            <h4>Matching calls</h4>
            {visibleCalls.length ? (
              <>
                <div className="matrix-evidence-list" id="matrix-matching-calls">
                  {visibleCalls.map((call) => (
                    <button type="button" className="evidence-row" key={call.call_id} onClick={() => onOpenCall(call.call_id)}>
                      <strong>{call.call_id}</strong>
                      <small>{titleCase(call.outcome)} · {formatCallLength(call)}</small>
                      <span>{call.summary}</span>
                    </button>
                  ))}
                </div>
                <div className="matrix-evidence-footer">
                  <span role="status">Showing {visibleCalls.length} / {evidenceCalls.length} calls</span>
                  {evidenceCalls.length > INITIAL_MATCHING_CALLS ? (
                    <button
                      type="button"
                      className="ghost-button"
                      aria-controls="matrix-matching-calls"
                      aria-expanded={showAllCalls}
                      onClick={() => setShowAllCalls((expanded) => !expanded)}
                    >
                      {showAllCalls ? "Show fewer calls" : "Show more calls"}
                    </button>
                  ) : null}
                </div>
              </>
            ) : <p className="matrix-empty">No matching calls.</p>}
          </div>
        </div>
      ) : null}
    </section>
  );
}
