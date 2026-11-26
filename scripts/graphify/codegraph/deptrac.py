import posixpath
import re

import yaml
from graphify.ids import make_id

from codegraph import fragment

HEADER = re.compile(r"^\s+(\S+)\s+Token Type\s*$")
CLASS_LIKE = re.compile(r"^\s+(\S+)\s+class-like\s*$")
SINGLE_CONFIG = "deptrac"


def _config(config_text: str) -> dict:
    return yaml.safe_load(config_text)["deptrac"]


def layer_names(config_text: str) -> list[str]:
    return [layer["name"] for layer in _config(config_text).get("layers", [])]


def parse_layer_table(output: str, default_layer: str | None = None) -> dict[str, list[str]]:
    membership: dict[str, list[str]] = {}
    current = default_layer
    for line in output.splitlines():
        header = HEADER.match(line)
        if header:
            current = header.group(1)
            membership.setdefault(current, [])
            continue
        token = CLASS_LIKE.match(line)
        if token and current:
            membership.setdefault(current, []).append(token.group(1))
    return membership


def _module(config_relative: str) -> str:
    stem = posixpath.splitext(posixpath.basename(config_relative))[0]
    return stem.removeprefix("deptrac-")


def _layer(module: str, name: str) -> tuple[str, str]:
    """Node id and label of a layer: a project with several deptrac files names the file in the label."""
    if module == SINGLE_CONFIG:
        return make_id("deptrac", name), f"{name} layer"
    return make_id("deptrac", module, name), f"{module} :: {name} layer"


def extract_deptrac(config_relative: str, config_text: str, membership: dict[str, list[str]], psr4) -> dict:
    result = fragment.empty()
    module = _module(config_relative)
    config = _config(config_text)
    declared = layer_names(config_text)
    for name in declared:
        node_id, label = _layer(module, name)
        result["nodes"].append(fragment.node(node_id, label, config_relative))
    undeclared = []
    rules = []
    for layer, allowed in (config.get("ruleset") or {}).items():
        for target in allowed or []:
            target_layer = target.lstrip("+")
            undeclared.extend(name for name in (layer, target_layer) if name not in declared and name not in undeclared)
            if (layer, target_layer) not in rules:
                rules.append((layer, target_layer))
    emitted = set()
    for layer, target_layer in rules:
        pair = frozenset((layer, target_layer))
        if pair in emitted:
            continue
        emitted.add(pair)
        mutual = {"mutual": True} if layer != target_layer and (target_layer, layer) in rules else {}
        result["edges"].append(fragment.edge(_layer(module, layer)[0], _layer(module, target_layer)[0], "may_depend_on", config_relative, **mutual))
    for name in undeclared:
        node_id, label = _layer(module, name)
        result["nodes"].append(fragment.node(node_id, f"{label} (undeclared)", config_relative))
    for layer, tokens in membership.items():
        for token in tokens:
            result["edges"].append(fragment.edge(fragment.class_endpoint(psr4, token, result), _layer(module, layer)[0], "in_layer", config_relative))
    return result
