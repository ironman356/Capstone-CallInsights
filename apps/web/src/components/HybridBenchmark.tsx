import { useState } from "react";
import { benchmarkSummary, modelApproaches } from "../modelApproachData";

const hybrids = modelApproaches.filter((item) => item.family === "Hybrid");

export default function HybridBenchmark() {
  const [selectedId, setSelectedId] = useState("hybrid-svm-llm-rerank");
  const selected = hybrids.find((item) => item.id === selectedId) ?? hybrids[0];
  const percent = (value: number) => `${(value * 100).toFixed(2)}%`;
  return <section className="panel-card model-table-panel model-hybrid-benchmark" aria-label="Synthetic hybrid model benchmark">
    <div className="panel-heading"><div><p className="section-kicker">Hybrid ML + LLM · synthetic benchmark</p><h3>Compare the hybrid approaches</h3></div></div>
    <p>These results use {benchmarkSummary.testCalls} held-out synthetic calls and {benchmarkSummary.testSegments} aligned segments across {benchmarkSummary.topics} topics. Macro-F1 and accuracy below are segment-level. This benchmark is separate from the later real-SPS study and cannot be compared directly with its scores.</p>
    <div className="model-table-scroll">
      <table className="model-results-table">
        <thead><tr><th scope="col">Approach</th><th scope="col">Macro-F1</th><th scope="col">Accuracy</th></tr></thead>
        <tbody>
          {hybrids.map((item) => (
            <tr key={item.id}>
              <td>
                <strong>{item.name}</strong>
                <button className="ghost-button small" type="button" onClick={() => setSelectedId(item.id)}
                  aria-label={`View details for ${item.name}`} aria-pressed={selectedId === item.id}>
                  {selectedId === item.id ? "Selected" : "View"}
                </button>
              </td>
              <td>{percent(item.macroF1)}</td>
              <td>{percent(item.accuracy)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    <div className="model-note"><div><strong>{selected.name}</strong><p>{selected.summary}</p><p>{selected.tradeoff}</p></div></div>
    <p className="model-prototype-note">The SVM top-k + LLM reranking method scored 95.17% macro-F1 and 93.48% segment accuracy on this small synthetic test. Scores describe this benchmark, not a guarantee of performance on real SPS calls.</p>
  </section>;
}
