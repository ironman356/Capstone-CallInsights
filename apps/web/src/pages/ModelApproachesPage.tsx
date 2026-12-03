import { useQuery } from "@tanstack/react-query";
import { BrainCircuit, CheckCircle2, Database, FlaskConical, GitCompareArrows, HelpCircle, Target } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Text, Tooltip, XAxis, YAxis } from "recharts";
import { api, isPublicDemo } from "../api";
import SpsStudyPanel from "./SpsStudyPanel";
import HybridBenchmark from "../components/HybridBenchmark";

/* Real-data model comparison (scripts/run_sps_study.py approaches): every method trained on Jan-Feb SPS calls
   and scored on the same held-out March calls. */

const SERIES = { a: "#2f6fd8", b: "#11999f" };
const TOOLTIP_STYLE = { background: "var(--tooltip-bg)", border: "1px solid var(--tooltip-border)", borderRadius: 12, color: "var(--tooltip-text)" };
const NAMES: Record<string, string> = {
  taxonomy_rules: "SPS issue rules", hybrid_llm: "Hybrid: SVM + Qwen3-32B", char_word_lr: "Char + word logistic regression",
  char_svm: "Character SVM", word_ridge: "Word ridge", lsa_lr: "LSA + logistic regression", word_centroid: "TF-IDF centroid",
  minilm_lr: "MiniLM embeddings + LR", char_sgd: "Character SGD", complement_nb: "Complement Naive Bayes",
  legacy_keywords: "Original keyword rules (CS 4000)", word_tfidf_lr: "Word TF-IDF + LR",
};
const label = (id: string) => NAMES[id] ?? id.replace(/_/g, " ");
const pct = (v: number | undefined) => (v === undefined ? "–" : `${(v * 100).toFixed(1)}%`);
const runtime = (seconds: number | null) => seconds == null ? "–" : `${seconds.toFixed(1)}s`;

const HELP: Record<string, string> = {
  "Macro-F1": "Balances missed and wrong predictions for each issue, then averages so every issue counts equally.",
  Accuracy: "Share of calls where the predicted issue matches the issue recorded in the SPS call summary.",
  AUC: "Chance the model scores a resolved call above an unresolved one (0.5 = coin flip, 1 = perfect).",
};

function Help({ name }: { name: keyof typeof HELP }) {
  return (
    <span className="model-metric-help">
      <span>{name}</span>
      <button type="button" className="model-metric-info" aria-label={`What is ${name}?`}><HelpCircle size={15} aria-hidden="true" /></button>
      <span className="model-metric-tooltip" role="tooltip">{HELP[name]}</span>
    </span>
  );
}

function NameTick({ x = 0, y = 0, payload }: { x?: number; y?: number; payload?: { value: string } }) {
  return <Text x={x - 10} y={y} width={230} textAnchor="end" verticalAnchor="middle" fill="var(--text)" fontSize={12}>{payload?.value ?? ""}</Text>;
}

export default function ModelApproachesPage() {
  const query = useQuery({ queryKey: ["model-approaches"], queryFn: api.getModelApproaches, staleTime: Infinity, enabled: !isPublicDemo });
  const report = query.data;

  if (isPublicDemo) return <section className="model-approaches-page"><HybridBenchmark /></section>;
  if (query.isLoading) return <section className="model-approaches-page"><HybridBenchmark /><p>Loading the real-data comparison…</p></section>;
  if (!report?.available || !report.topic?.length) {
    return <section className="model-approaches-page"><HybridBenchmark /><SpsStudyPanel /><article className="panel-card model-table-panel"><div className="panel-heading"><div><p className="section-kicker">SPS report summary</p><h3>Held-out March model results</h3></div></div><p>These figures are transcribed from the SPS report; detailed prediction files and individual calls are not included.</p><table className="model-results-table"><thead><tr><th>Task</th><th>Method</th><th>Metric</th></tr></thead><tbody><tr><td>Issue detection</td><td>Stacked ML + LLM</td><td>0.452 macro-F1</td></tr><tr><td>Issue detection</td><td>SVM top-3 + LLM</td><td>0.440 macro-F1</td></tr><tr><td>Issue detection</td><td>Word/character logistic regression</td><td>0.412 macro-F1</td></tr><tr><td>Resolution prediction</td><td>Word TF-IDF + call details</td><td>0.851 AUC (LLM outcome label)</td></tr></tbody></table></article></section>;
  }

  const topic = [...report.topic].sort((a, b) => b.macro_f1 - a.macro_f1);
  const best = topic[0];
  const legacy = topic.find((t) => t.id === "legacy_keywords");
  const resolved = [...(report.outcome?.resolved ?? [])].sort((a, b) => b.auc - a.auc);
  const chart = topic.map((t) => ({ name: label(t.id), macroF1: +(t.macro_f1 * 100).toFixed(1), accuracy: +(t.accuracy * 100).toFixed(1) }));

  return (
    <section className="model-approaches-page">
      <HybridBenchmark />
      <SpsStudyPanel />
      <div className="model-hero panel-card">
        <div>
          <p className="section-kicker">Decision lab · real SPS calls</p>
          <h3>Which model should map calls to issues and predict resolution?</h3>
          <p>Every method was trained on {report.split?.train.toLocaleString()} Jan–Feb calls and scored on the same {report.split?.test.toLocaleString()} held-out March calls. Nothing here is synthetic.</p>
        </div>
      </div>

      <div className="model-summary-grid">
        <article className="model-summary-card"><Database size={18} /><span>Trained on</span><strong>{report.split?.train.toLocaleString()} calls</strong><small>Jan–Feb 2026</small></article>
        <article className="model-summary-card"><FlaskConical size={18} /><span>Held out</span><strong>{report.split?.test.toLocaleString()} calls</strong><small>March 2026, never seen in training</small></article>
        <article className="model-summary-card"><GitCompareArrows size={18} /><span>Compared</span><strong>{topic.length + resolved.length} methods</strong><small>Rules, ML, embeddings, hybrid LLM</small></article>
        <article className="model-summary-card"><Target size={18} /><span>Best issue mapping</span><strong>{pct(best.macro_f1)}</strong><small>{label(best.id)} · {legacy ? `${(best.macro_f1 / legacy.macro_f1).toFixed(1)}× the original keyword rules` : ""}</small></article>
      </div>

      <div className="model-dashboard-grid">
        <article className="panel-card model-chart-panel">
          <div className="panel-heading"><div><p className="section-kicker">Issue mapping</p><h3>Macro-F1 and accuracy on March calls</h3></div><BrainCircuit size={19} /></div>
          <div className="model-readable-chart" role="region" aria-label="Issue mapping results" tabIndex={0}>
            <ResponsiveContainer width="100%" minWidth={620} height={topic.length * 50 + 76}>
              <BarChart data={chart} layout="vertical" margin={{ top: 8, right: 24, left: 10, bottom: 8 }} barGap={2}>
                <CartesianGrid horizontal={false} stroke="#eef1f8" />
                <XAxis type="number" domain={[0, 60]} tickFormatter={(v) => `${v}%`} tick={{ fill: "var(--muted)" }} tickLine={false} axisLine={false} />
                <YAxis type="category" dataKey="name" width={250} interval={0} tick={<NameTick />} tickLine={false} axisLine={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => `${Number(v).toFixed(1)}%`} />
                <Legend verticalAlign="top" height={34} />
                <Bar dataKey="macroF1" name="Macro-F1" fill={SERIES.a} radius={[0, 4, 4, 0]} barSize={12} />
                <Bar dataKey="accuracy" name="Accuracy" fill={SERIES.b} radius={[0, 4, 4, 0]} barSize={12} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>

        <article className="panel-card model-decision-card">
          <div className="panel-heading"><div><p className="section-kicker">What we learned</p><h3>Issue mapping is hard; resolution is predictable</h3></div><CheckCircle2 size={19} /></div>
          <div className="model-decision-score"><strong>{resolved[0] ? resolved[0].auc.toFixed(2) : "–"}</strong><span>AUC predicting resolution ({resolved[0] ? label(resolved[0].id) : ""})</span></div>
          <p>{topic.length > 0 ? "Many overlapping payment topics" : ""} and frequent multi-issue calls cap issue accuracy near {pct(Math.max(...topic.map((t) => t.accuracy)))}, even for the 32B LLM hybrid. The Turn Coach therefore uses the issue <em>mix</em>, not one label. Predicting whether a call resolves is much easier.</p>
          <div className="model-decision-list">
            <span><CheckCircle2 size={15} />Simple text models match the LLM at a fraction of the time</span>
            <span><CheckCircle2 size={15} />All models run locally on SPS hardware</span>
          </div>
        </article>
      </div>

      <article className="panel-card model-table-panel">
        <div className="panel-heading"><div><p className="section-kicker">Full comparison</p><h3>Issue mapping, all methods</h3></div><GitCompareArrows size={19} /></div>
        <div className="model-table-scroll">
          <table className="model-results-table">
            <thead><tr><th>Method</th><th>Family</th><th><Help name="Macro-F1" /></th><th><Help name="Accuracy" /></th><th>Runtime</th></tr></thead>
            <tbody>
              {topic.map((t) => (
                <tr key={t.id}>
                  <td><strong>{label(t.id)}</strong><small>{t.summary}</small></td>
                  <td><span className="model-family-pill">{t.family}</span></td>
                  <td className="model-score-cell">{pct(t.macro_f1)}</td>
                  <td>{pct(t.accuracy)}</td>
                  <td>{runtime(t.seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      {resolved.length ? (
        <article className="panel-card model-table-panel">
          <div className="panel-heading"><div><p className="section-kicker">Resolution prediction</p><h3>Will this call resolve? (first 75% of turns)</h3></div><Target size={19} /></div>
          <div className="model-table-scroll">
            <table className="model-results-table">
              <thead><tr><th>Method</th><th>Family</th><th><Help name="AUC" /></th><th>PR-AUC</th><th>Balanced accuracy</th><th>Brier</th><th>Runtime</th></tr></thead>
              <tbody>
                {resolved.map((r) => (
                  <tr key={r.id}>
                    <td><strong>{label(r.id)}</strong><small>{r.summary}</small></td>
                    <td><span className="model-family-pill">{r.family}</span></td>
                    <td className="model-score-cell">{r.auc.toFixed(3)}</td>
                    <td>{r.pr_auc.toFixed(3)}</td>
                    <td>{pct(r.balanced_accuracy)}</td>
                    <td>{r.brier.toFixed(3)}</td>
                    <td>{runtime(r.seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}
    </section>
  );
}
