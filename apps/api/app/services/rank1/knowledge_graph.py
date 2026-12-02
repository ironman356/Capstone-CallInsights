"""Persistable evidence graph for Rank 3 relationship exploration."""
from __future__ import annotations

import json
from pathlib import Path


def build_knowledge_graph(bundle: dict) -> dict:
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    for call in bundle["call_details"].values():
        call_id = call["call_id"]
        nodes[call_id] = {"id": call_id, "kind": "call", "label": call_id}
        issue_id = f"issue:{call['issue']}"
        nodes[issue_id] = {"id": issue_id, "kind": "issue", "label": call["issue"]}
        edges.append({"source": call_id, "target": issue_id, "kind": "has_issue"})
        for behavior in call["behaviors"]:
            behavior_id = f"behavior:{behavior}"
            nodes[behavior_id] = {"id": behavior_id, "kind": "behavior", "label": behavior}
            edges.append({"source": call_id, "target": behavior_id, "kind": "shows_behavior"})
    return {"nodes": list(nodes.values()), "edges": edges}


def list_annotations(path: Path, node_id: str | None = None) -> list[dict]:
    """Return saved annotations, optionally only those attached to one graph node."""
    annotations = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return [item for item in annotations if node_id is None or item["node_id"] == node_id]


def add_annotation(path: Path, node_id: str, text: str, author: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    annotations = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    item = {"annotation_id": f"ann-{len(annotations)+1}", "node_id": node_id, "text": text.strip(), "author": author.strip()}
    annotations.append(item)
    path.write_text(json.dumps(annotations, indent=2), encoding="utf-8")
    return item
