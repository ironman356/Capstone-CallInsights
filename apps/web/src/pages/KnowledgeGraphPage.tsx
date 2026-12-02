import { useEffect, useMemo, useState } from "react";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import type { Edge, Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { MessageSquarePlus, Network } from "lucide-react";
import { api } from "../api";
import type { Annotation, KnowledgeGraph } from "../insightTypes";

interface KnowledgeGraphPageProps {
  onOpenCall: (callId: string) => void;
}

interface Summary {
  nodes: Node[];
  edges: Edge[];
  callsByNode: Map<string, string[]>;
}

const ROW_GAP = 70;

/** Collapse the call-level graph into issue → behavior links weighted by how many calls share them. */
function summarize(graph: KnowledgeGraph): Summary {
  const callsByNode = new Map<string, string[]>();
  const issueOfCall = new Map<string, string>();
  const behaviorsOfCall = new Map<string, string[]>();
  for (const edge of graph.edges) {
    callsByNode.set(edge.target, [...(callsByNode.get(edge.target) ?? []), edge.source]);
    if (edge.kind === "has_issue") issueOfCall.set(edge.source, edge.target);
    else behaviorsOfCall.set(edge.source, [...(behaviorsOfCall.get(edge.source) ?? []), edge.target]);
  }

  const weights = new Map<string, number>();
  for (const [callId, issueId] of issueOfCall) {
    for (const behaviorId of behaviorsOfCall.get(callId) ?? []) {
      const key = `${issueId}|${behaviorId}`;
      weights.set(key, (weights.get(key) ?? 0) + 1);
    }
  }

  const byKind = (kind: string) =>
    graph.nodes.filter((node) => node.kind === kind).sort((a, b) => (callsByNode.get(b.id)?.length ?? 0) - (callsByNode.get(a.id)?.length ?? 0));
  const place = (list: KnowledgeGraph["nodes"], x: number, kind: string): Node[] =>
    list.map((node, index) => ({
      id: node.id,
      position: { x, y: index * ROW_GAP },
      data: { label: `${node.label} (${callsByNode.get(node.id)?.length ?? 0})` },
      className: `kg-node kg-${kind}`,
      sourcePosition: "right" as Node["sourcePosition"],
      targetPosition: "left" as Node["targetPosition"],
    }));

  const nodes = [...place(byKind("issue"), 0, "issue"), ...place(byKind("behavior"), 520, "behavior")];
  const maxWeight = Math.max(1, ...weights.values());
  const edges: Edge[] = [...weights.entries()].map(([key, weight]) => {
    const [source, target] = key.split("|");
    return { id: key, source, target, label: String(weight), style: { strokeWidth: 1 + (4 * weight) / maxWeight, opacity: 0.35 + (0.65 * weight) / maxWeight } };
  });
  return { nodes, edges, callsByNode };
}

export default function KnowledgeGraphPage({ onOpenCall }: KnowledgeGraphPageProps) {
  const [graph, setGraph] = useState<KnowledgeGraph | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [annotations, setAnnotations] = useState<Annotation[]>([]);
  const [author, setAuthor] = useState(() => window.localStorage.getItem("ci-annotation-author") ?? "");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getKnowledgeGraph().then(setGraph).catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!selected) return;
    api.getAnnotations(selected).then((data) => setAnnotations(data.annotations)).catch((err: Error) => setError(err.message));
  }, [selected]);

  const summary = useMemo(() => (graph ? summarize(graph) : null), [graph]);
  const selectedNode = graph?.nodes.find((node) => node.id === selected) ?? null;
  const linkedCalls = selected ? summary?.callsByNode.get(selected) ?? [] : [];

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected || !text.trim() || !author.trim()) return;
    try {
      const saved = await api.addAnnotation({ node_id: selected, text: text.trim(), author: author.trim() });
      window.localStorage.setItem("ci-annotation-author", author.trim());
      setAnnotations((current) => [...current, saved]);
      setText("");
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <section className="grid-page kg-page">
      <div className="panel-card span-two">
        <div className="panel-heading">
          <div>
            <p className="section-kicker">Knowledge Graph</p>
            <h3>Which agent behaviors show up in which customer issues</h3>
          </div>
          <Network size={18} />
        </div>
        <p className="kg-help">Issues on the left, behaviors on the right. Line thickness = number of calls with both. Click a node to see its calls and team notes.</p>
        {error ? <p className="alerts-error">{error}</p> : null}
        <div className="kg-canvas">
          {summary ? (
            <ReactFlow nodes={summary.nodes} edges={summary.edges} fitView nodesDraggable onNodeClick={(_, node) => setSelected(node.id)} onPaneClick={() => setSelected(null)}>
              <Background />
              <Controls />
            </ReactFlow>
          ) : (
            <p>Loading graph…</p>
          )}
        </div>
      </div>

      <div className="panel-card span-two kg-detail">
        <div className="panel-heading">
          <div>
            <p className="section-kicker">Insight annotation</p>
            <h3>{selectedNode ? selectedNode.label : "Select a node"}</h3>
          </div>
          <MessageSquarePlus size={18} />
        </div>
        {selectedNode ? (
          <>
            <p>{selectedNode.kind === "issue" ? "Issue" : "Behavior"} seen in {linkedCalls.length} call{linkedCalls.length === 1 ? "" : "s"}.</p>
            <div className="tag-row">
              {linkedCalls.slice(0, 12).map((callId) => (
                <button key={callId} type="button" className="tag action-tag" onClick={() => onOpenCall(callId)}>{callId}</button>
              ))}
            </div>
            <h4>Team notes</h4>
            {annotations.length === 0 ? <p className="kg-help">No notes yet.</p> : null}
            <ul className="kg-notes">
              {annotations.map((note) => (
                <li key={note.annotation_id}><strong>{note.author}:</strong> {note.text}</li>
              ))}
            </ul>
            <form className="kg-form" onSubmit={submit}>
              <input placeholder="Your name" value={author} maxLength={80} onChange={(event) => setAuthor(event.target.value)} />
              <textarea placeholder="Add a comment or tag, e.g. #coaching-priority" value={text} maxLength={2000} onChange={(event) => setText(event.target.value)} />
              <button type="submit" className="primary-button" disabled={!text.trim() || !author.trim()}>Add note</button>
            </form>
          </>
        ) : (
          <p className="kg-help">Click an issue or behavior in the graph.</p>
        )}
      </div>
    </section>
  );
}
