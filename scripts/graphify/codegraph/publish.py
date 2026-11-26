import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from codegraph import GRAPHIFY_VERSION

LABELS = ".graphify_labels.json"
STATUS = "code-graph.status.json"
LOCK = ".code-graph.lock"


class RebuildInProgress(RuntimeError):
    pass


@contextmanager
def rebuild_lock(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    with open(output / LOCK, "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as held:
            raise RebuildInProgress("another rebuild is running on this checkout: wait for it to finish") from held
        yield


def _previous(output: Path) -> tuple[dict, dict]:
    graph = output / "graph.json"
    if not graph.exists():
        return {}, {}
    data = json.loads(graph.read_text(encoding="utf-8"))
    return {n["id"]: n["community"] for n in data["nodes"] if "community" in n}, {n["id"]: n for n in data["nodes"]}


def _base_label(source_file: str, label_roots: list[str]) -> str | None:
    """Two path segments under the deepest corpus root, else the file name."""
    parts = [part for part in (source_file or "").split("/") if part]
    if not parts:
        return None
    for root in sorted(label_roots, key=lambda root: root.count("/"), reverse=True):
        prefix = [part for part in root.split("/") if part and part != "."]
        if parts[:len(prefix)] == prefix and len(parts) > len(prefix):
            return " ".join(parts[len(prefix):len(prefix) + 2])
    return parts[-1]


def _labels(output: Path, communities: dict, nodes_by_id: dict, label_roots: list[str]) -> dict:
    path = output / LABELS
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    labels = {}
    for community_id, members in communities.items():
        if str(community_id) in old:
            labels[community_id] = old[str(community_id)]
            continue
        paths = Counter()
        for member in members:
            base = _base_label(nodes_by_id.get(member, {}).get("source_file") or "", label_roots)
            if base:
                paths[base] += 1
        base = re.sub(r"\.(php|yaml|yml|json|sql|xml)$", "", paths.most_common(1)[0][0]) if paths else "External Refs"
        labels[community_id] = f"{re.sub(r'[_-]+', ' ', base).strip()} {community_id}"
    return labels


def publish(G, output: Path, root: Path, head: str, counts: dict, force: bool, label_roots: list[str]) -> None:
    from graphify.analyze import god_nodes, suggest_questions, surprising_connections
    from graphify.cluster import cluster, remap_communities_to_previous, score_all
    from graphify.export import to_json
    from graphify.report import generate

    output.mkdir(parents=True, exist_ok=True)
    previous_communities, _ = _previous(output)
    nodes_by_id = dict(G.nodes(data=True))
    communities = cluster(G)
    if previous_communities:
        communities = remap_communities_to_previous(communities, previous_communities)
    labels = _labels(output, communities, nodes_by_id, label_roots)
    staged_graph = output / "graph.json.tmp"
    staged = {
        output / "GRAPH_REPORT.md.tmp": None,
        output / f"{LABELS}.tmp": None,
        output / f"{STATUS}.tmp": None,
    }
    try:
        if (output / "graph.json").exists():
            shutil.copyfile(output / "graph.json", staged_graph)
        elif staged_graph.exists():
            staged_graph.unlink()
        if not to_json(G, communities, str(staged_graph), force=force, built_at_commit=head, community_labels=labels):
            raise RuntimeError("graphify refused to write a graph with fewer nodes than the published one (see its warning): rerun with --force if the loss is expected")
        detection = {"total_files": counts["ast_files"] + counts["symfony_sources"], "total_words": 0}
        report = generate(
            G, communities, score_all(G, communities), labels, god_nodes(G),
            surprising_connections(G, communities), detection, {"input": 0, "output": 0}, str(root),
            suggested_questions=suggest_questions(G, communities, labels), built_at_commit=head,
        )
        status = {
            "built_at_commit": head,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "graphify_version": GRAPHIFY_VERSION,
            "ast_files": counts["ast_files"],
            "symfony_edges": counts["symfony_edges"],
        }
        contents = [
            report,
            json.dumps({str(k): v for k, v in labels.items()}, ensure_ascii=False),
            json.dumps(status, indent=1),
        ]
        for path, content in zip(staged, contents):
            path.write_text(content, encoding="utf-8")
        os.replace(staged_graph, output / "graph.json")
        for path in staged:
            os.replace(path, path.with_suffix(""))
    finally:
        for path in (staged_graph, *staged):
            path.unlink(missing_ok=True)
    exported = subprocess.run(
        [sys.executable, "-m", "graphify", "export", "html", "--graph", str(output / "graph.json"), "--labels", str(output / LABELS)],
        cwd=str(root),
    )
    if exported.returncode != 0:
        print(f"warning: html export failed (exit {exported.returncode}); the graph is published", file=sys.stderr)


def read_status(output: Path) -> dict | None:
    graph = output / "graph.json"
    status = output / STATUS
    if not graph.exists():
        return None
    if not status.exists():
        return {}
    return json.loads(status.read_text(encoding="utf-8"))
