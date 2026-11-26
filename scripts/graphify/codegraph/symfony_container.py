import hashlib
import re
import xml.etree.ElementTree as ElementTree
from collections import Counter

from graphify.ids import make_id

from codegraph import fragment

NAMESPACE = "{http://symfony.com/schema/dic/services}"
WORKFLOW_DEFINITION = re.compile(r"^(workflow|state_machine)\.([A-Za-z0-9_]+)\.definition$")
CLASS_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\\[A-Za-z_][A-Za-z0-9_]*)+$")
REGISTERED_WORKFLOW = re.compile(r"^(?:debug\.)?(?:workflow|state_machine)\.([A-Za-z0-9_]+)$")
REMOVED_UNUSED = re.compile(r'^Symfony\\Component\\DependencyInjection\\Compiler\\RemoveUnusedDefinitionsPass: Removed service "(?P<id>.+)"; reason: unused\.$', re.MULTILINE)


def removed_unused_ids(compiler_log: str) -> set[str]:
    return {match.group("id") for match in REMOVED_UNUSED.finditer(compiler_log)}


class _Container:
    def __init__(self, xml_text: str, removed_unused: set[str]):
        services = ElementTree.fromstring(xml_text).find(f"{NAMESPACE}services")
        self.removed_unused = removed_unused
        self.aliases: dict[str, str] = {}
        self.elements: dict[str, ElementTree.Element] = {}
        for service in services.findall(f"{NAMESPACE}service"):
            service_id = service.get("id")
            if service.get("alias"):
                self.aliases[service_id] = service.get("alias")
            else:
                self.elements[service_id] = service

    def resolve(self, service_id: str) -> str:
        seen = set()
        while service_id in self.aliases and service_id not in seen:
            seen.add(service_id)
            service_id = self.aliases[service_id]
        return service_id

    def class_of(self, service_id: str) -> str | None:
        service = self.elements.get(self.resolve(service_id))
        if service is None:
            return None
        return service.get("class") or service.get("id")

    def usable(self, service_id: str) -> bool:
        service = self.elements.get(service_id)
        if service is None or service_id in self.removed_unused or service.get("abstract") == "true":
            return False
        return all(tag.get("name") != "container.error" for tag in service.findall(f"{NAMESPACE}tag"))


def _texts(collection: ElementTree.Element) -> list[str]:
    texts = []
    for argument in collection.findall(f"{NAMESPACE}argument"):
        if argument.get("type") == "collection":
            texts.extend(_texts(argument))
        elif argument.text:
            texts.append(argument.text.strip())
    return texts


def _decorated_ids(container: _Container, service_id: str, argument_ids: list[str]) -> list[str]:
    """The arguments that receive the decorated service: '<id>.inner', or the inner a decorator tag names.

    A decorator renamed by a later decoration (a stack used with decorates_tag, for example)
    keeps its decorator tag, whose 'inner' attribute names the service it wraps.
    """
    candidates = [f"{service_id}.inner"]
    service = container.elements.get(service_id)
    if service is not None:
        candidates += [tag.get("inner") for tag in service.findall(f"{NAMESPACE}tag") if tag.get("name") == "container.decorator" and tag.get("inner")]
    inners = {container.resolve(candidate) for candidate in candidates if candidate in container.elements or candidate in container.aliases}
    return [argument_id for argument_id in argument_ids if container.resolve(argument_id) in inners]


def _service_node_ids(service_ids) -> dict[str, str]:
    plain = {service_id: make_id("symfony_service", service_id) for service_id in service_ids}
    occurrences = Counter(plain.values())
    node_ids = {}
    for service_id, node_id in plain.items():
        if occurrences[node_id] > 1:
            digest = hashlib.sha1(service_id.encode("utf-8")).hexdigest()[:8]
            node_id = make_id("symfony_service", f"{service_id}_{digest}")
        node_ids[service_id] = node_id
    return node_ids


def _service_label(service_id: str, service_class: str) -> str:
    short_class = service_class.rsplit("\\", 1)[-1]
    if service_id == service_class:
        return f"service {short_class}"
    return f"{service_id} ({short_class})"


def _project_services(container: _Container, psr4) -> dict[str, str]:
    services = {}
    for service_id, service in container.elements.items():
        service_class = service.get("class") or service_id
        if container.usable(service_id) and psr4.is_project_class(service_class):
            services[service_id] = service_class
    return services


def _endpoint(container: _Container, node_ids: dict[str, str], psr4, reference_id: str, result: dict) -> str | None:
    resolved = container.resolve(reference_id)
    if resolved in node_ids:
        return node_ids[resolved]
    reference_class = container.class_of(reference_id)
    if reference_class is None:
        return None
    return fragment.class_endpoint(psr4, reference_class, result)


def _argument_ids(parent: ElementTree.Element) -> list[str]:
    argument_ids = []
    for argument in parent.findall(f"{NAMESPACE}argument"):
        if argument.get("type") == "service":
            argument_ids.append(argument.get("id") or "")
        elif argument.get("type") == "collection":
            argument_ids.extend(_argument_ids(argument))
    return argument_ids


def _service_graph(container: _Container, psr4, source_file: str) -> dict:
    result = fragment.empty()
    services = _project_services(container, psr4)
    node_ids = _service_node_ids(services)
    for service_id, service_class in services.items():
        source = node_ids[service_id]
        own_class = fragment.class_endpoint(psr4, service_class, result)
        result["nodes"].append(fragment.node(source, _service_label(service_id, service_class), source_file))
        result["edges"].append(fragment.edge(source, own_class, "instance_of", source_file))
        service = container.elements[service_id]
        constructor_ids = _argument_ids(service)
        setter_ids = [argument_id for call in service.findall(f"{NAMESPACE}call") for argument_id in _argument_ids(call)]
        decorated_ids = _decorated_ids(container, service_id, constructor_ids)
        for relation, reference_ids in (("decorates", decorated_ids), ("injects", constructor_ids + setter_ids)):
            for reference_id in reference_ids:
                if relation == "injects" and reference_id in decorated_ids:
                    continue
                target = _endpoint(container, node_ids, psr4, reference_id, result)
                if target is not None and target not in (source, own_class):
                    result["edges"].append(fragment.edge(source, target, relation, source_file))
    for alias_id, target_id in container.aliases.items():
        if not CLASS_NAME.match(alias_id):
            continue
        resolved = container.resolve(target_id)
        target_class = container.class_of(target_id)
        if target_class is None or target_class == alias_id or not container.usable(resolved):
            continue
        if resolved not in services and not psr4.is_project_class(alias_id) and not psr4.is_project_class(target_class):
            continue
        target = _endpoint(container, node_ids, psr4, target_id, result)
        source = fragment.class_endpoint(psr4, alias_id, result)
        result["edges"].append(fragment.edge(source, target, "aliases", source_file))
    return result


def _messenger(container: _Container, psr4, source_file: str) -> dict:
    result = fragment.empty()
    locator = container.elements.get("messenger.senders_locator")
    if locator is None:
        return result
    routing = locator.find(f"{NAMESPACE}argument")
    for message in routing.findall(f"{NAMESPACE}argument"):
        for transport in _texts(message):
            transport_id = make_id("symfony_transport", transport)
            result["nodes"].append(fragment.node(transport_id, f"Messenger transport {transport}", source_file))
            message_class = fragment.class_endpoint(psr4, message.get("key"), result)
            result["edges"].append(fragment.edge(message_class, transport_id, "routes_to", source_file))
    return result


def _workflows(container: _Container, psr4, source_file: str) -> dict:
    result = fragment.empty()
    for service_id, service in container.elements.items():
        match = WORKFLOW_DEFINITION.match(service_id)
        if match is None:
            continue
        kind, name = match.groups()
        workflow_id = make_id("symfony_workflow", name)
        result["nodes"].append(fragment.node(workflow_id, f"{kind} {name}", source_file))
        places, transitions = service.findall(f"{NAMESPACE}argument")[:2]
        for place in _texts(places):
            place_id = make_id("symfony_workflow", name, place)
            result["nodes"].append(fragment.node(place_id, f"{name}: {place}", source_file))
            result["edges"].append(fragment.edge(workflow_id, place_id, "contains", source_file))
        for reference in transitions.findall(f"{NAMESPACE}argument"):
            transition = container.elements.get(reference.get("id") or "")
            if transition is None:
                continue
            transition_name, froms, tos = transition.findall(f"{NAMESPACE}argument")[:3]
            for origin in _texts_or_self(froms):
                for destination in _texts_or_self(tos):
                    result["edges"].append(fragment.edge(
                        make_id("symfony_workflow", name, origin),
                        make_id("symfony_workflow", name, destination),
                        "transitions_to",
                        source_file,
                        transition=transition_name.text.strip(),
                    ))
    registry = container.elements.get("workflow.registry")
    for call in [] if registry is None else registry.findall(f"{NAMESPACE}call"):
        workflow_reference, strategy = call.findall(f"{NAMESPACE}argument")[:2]
        match = REGISTERED_WORKFLOW.match(workflow_reference.get("id") or "")
        supported = strategy.find(f"{NAMESPACE}service/{NAMESPACE}argument")
        if match and supported is not None and supported.text:
            result["edges"].append(fragment.edge(
                make_id("symfony_workflow", match.group(1)),
                fragment.class_endpoint(psr4, supported.text.strip(), result),
                "supports",
                source_file,
            ))
    return result


def _places(collection: ElementTree.Element) -> list[str]:
    """Place names of a transition side: plain strings up to Symfony 7.3, Arc(place, weight) since 7.4."""
    places = []
    for argument in collection.findall(f"{NAMESPACE}argument"):
        if argument.get("type") == "collection":
            places.extend(_places(argument))
        elif argument.get("type") == "service":
            arc = argument.find(f"{NAMESPACE}service/{NAMESPACE}argument")
            if arc is not None and arc.text:
                places.append(arc.text.strip())
        elif argument.text:
            places.append(argument.text.strip())
    return places


def _texts_or_self(argument: ElementTree.Element) -> list[str]:
    if argument.get("type") == "collection":
        return _places(argument)
    return [argument.text.strip()] if argument.text else []


def _deduplicated(result: dict) -> dict:
    nodes = {}
    for node in result["nodes"]:
        nodes.setdefault(node["id"], node)
    edges = {}
    for edge in result["edges"]:
        key = (edge["source"], edge["relation"], edge["target"])
        kept = edges.get(key)
        if kept is None:
            edges[key] = edge
        elif "transition" in edge and edge["transition"] not in kept["transition"].split(", "):
            kept["transition"] = f"{kept['transition']}, {edge['transition']}"
    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


TAG_DECORATOR_CLONE = ".stack."


def _declared_stack(container: _Container, alias_id: str, target_id: str) -> str | None:
    """The declared stack name behind a stack alias, or None if the alias is not a stack.

    Symfony compiles a stack X into frames named after X and keeps X as an alias of its first
    frame: .X.0, or .X.0.B.0 when the stack starts with stack B, or .X.0<id> when it starts with
    a plain service reference. Since 8.1 a stack with decorates_tag is cloned per tagged service
    T as .stack.T.X, itself compiled the same way; the declaration X then has no alias of its own.
    """
    if not target_id.startswith(f".{alias_id}.0"):
        return None
    if not alias_id.startswith(TAG_DECORATOR_CLONE):
        return alias_id
    rest = alias_id[len(TAG_DECORATOR_CLONE):]
    known = container.elements.keys() | container.aliases.keys()
    splits = [index for index, char in enumerate(rest) if char == "." and rest[:index] in known]
    return rest[max(splits) + 1:] if splits else None


def _stack_entries(container: _Container):
    """(stack id, id of its first frame) candidates, one per alias.

    The stack id is an alias of its first frame, unless the stack is itself decorated: the alias
    then points to the outermost decorator, and the '<decorator>.inner' chain leads to the frame.
    """
    for alias_id, target_id in container.aliases.items():
        current, seen = target_id, set()
        while not current.startswith(f".{alias_id}.0") and current not in seen:
            seen.add(current)
            inner = f"{current}.inner"
            if inner not in container.aliases:
                break
            current = container.aliases[inner]
        yield alias_id, current


def _stack_graph(container: _Container, node_ids: dict[str, str], source_file: str) -> dict:
    result = fragment.empty()
    stacks: dict[str, str] = {}
    for compiled, first_frame in _stack_entries(container):
        name = _declared_stack(container, compiled, first_frame)
        if name is None or compiled in stacks:
            continue
        stacks[compiled] = name
        stack_node = make_id("symfony_stack", name)
        result["nodes"].append(fragment.node(stack_node, f"stack {name}", source_file))
        outer = container.resolve(compiled)
        if outer in node_ids:
            result["edges"].append(fragment.edge(stack_node, node_ids[outer], "aliases", source_file))
    all_ids = list(container.elements) + list(container.aliases)
    for compiled, name in stacks.items():
        frame = re.compile(rf"^\.{re.escape(compiled)}\.\d+\.(.+)$")
        for service_id in all_ids:
            nested = frame.match(service_id)
            if nested is None:
                continue
            for other, other_name in stacks.items():
                if other_name != name and re.match(rf"^{re.escape(other)}\.\d+(\.|$)", nested.group(1)):
                    result["edges"].append(fragment.edge(make_id("symfony_stack", name), make_id("symfony_stack", other_name), "includes_stack", source_file))
    return result


def extract_container(xml_text: str, psr4, source_file: str, removed_unused: set[str]) -> dict:
    container = _Container(xml_text, removed_unused)
    result = fragment.empty()
    node_ids = _service_node_ids(_project_services(container, psr4))
    for part in (_service_graph(container, psr4, source_file), _stack_graph(container, node_ids, source_file), _messenger(container, psr4, source_file), _workflows(container, psr4, source_file)):
        result["nodes"].extend(part["nodes"])
        result["edges"].extend(part["edges"])
    return _deduplicated(result)
