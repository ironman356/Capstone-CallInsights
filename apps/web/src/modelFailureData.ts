// Frozen synthetic benchmark example from data/evaluation/call_insights_benchmark.jsonl
// and the matching hybrid_*_test.jsonl prediction files. This is not live SPS data.
export const failureExample = {
  callId: "SYN-0005",
  split: "Held-out synthetic test call",
  weakModelId: "hybrid-embedding-ml-llm-consensus",
  comparisonModelId: "hybrid-svm-llm-rerank",
  unknownRate: 0.652,
  features: [
    "Embedding retrieval proposes a topic",
    "Supervised ML proposes a topic",
    "An LLM checks the transcript",
    "The result is accepted only when all three agree",
  ],
  segments: [
    {
      id: "SYN-0005-SEG-01",
      label: "Late fee dispute",
      evidenceTurn: 4,
      speaker: "Customer",
      quote: "The installment arrived by the allowed date, but a penalty still appeared.",
      expected: "Late fee dispute",
      weakResult: "Unknown new issue",
      comparisonResult: "Late fee dispute",
      disagreement: "Embedding retrieval favored late fee dispute; supervised ML favored autopay draft. The consensus rule therefore abstained.",
    },
    {
      id: "SYN-0005-SEG-02",
      label: "Insurance coverage",
      evidenceTurn: 9,
      speaker: "Customer",
      quote: "I have continuous hazard protection and should not be charged for a backup policy.",
      expected: "Insurance coverage",
      weakResult: "Unknown new issue",
      comparisonResult: "Insurance coverage",
      disagreement: "Embedding retrieval favored late fee dispute; supervised ML favored insurance coverage. The consensus rule therefore abstained.",
    },
  ],
} as const;
