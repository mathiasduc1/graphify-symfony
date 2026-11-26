from codegraph import fragment


def assemble(ast: dict, fragments: list[dict]) -> dict:
    nodes = list(ast["nodes"])
    known = {node["id"] for node in nodes}
    edges = list(ast["edges"])
    for part in fragments:
        for node in part["nodes"]:
            if node["id"] not in known:
                known.add(node["id"])
                nodes.append(node)
        edges.extend(part["edges"])
    for edge in edges:
        for end in (edge["source"], edge["target"]):
            if end not in known:
                known.add(end)
                nodes.append({**fragment.node(end, end, ""), "source_location": ""})
    return {"nodes": nodes, "edges": edges, "hyperedges": ast.get("hyperedges", []), "input_tokens": 0, "output_tokens": 0}
