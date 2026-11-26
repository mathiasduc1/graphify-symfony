def empty() -> dict:
    return {"nodes": [], "edges": []}


def node(node_id: str, label: str, source_file: str) -> dict:
    return {
        "id": node_id,
        "label": label,
        "file_type": "code",
        "source_file": source_file,
        "source_location": None,
        "_origin": "symfony",
    }


def edge(source: str, target: str, relation: str, source_file: str, **extra) -> dict:
    return {
        "source": source,
        "target": target,
        "relation": relation,
        "confidence": "EXTRACTED",
        "confidence_score": 1.0,
        "source_file": source_file,
        "source_location": None,
        "weight": 1.0,
        "_origin": "symfony",
        **extra,
    }


def class_endpoint(psr4, fqcn: str, result: dict) -> str:
    node_id = psr4.class_node_id(fqcn)
    if not psr4.is_project_class(fqcn):
        result["nodes"].append(node(node_id, fqcn.lstrip("\\"), ""))
    return node_id
