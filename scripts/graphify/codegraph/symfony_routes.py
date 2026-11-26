import json

from graphify.ids import make_id

from codegraph import fragment


def extract_routes(router_json: str, psr4, source_file: str) -> dict:
    result = fragment.empty()
    parsed = json.loads(router_json)
    if isinstance(parsed, list):
        return result
    for name, route in parsed.items():
        defaults = route.get("defaults", {})
        if not isinstance(defaults, dict):
            defaults = {}
        controller = defaults.get("_controller")
        if not controller:
            continue
        controller_class, _, method = controller.partition("::")
        if not psr4.is_project_class(controller_class):
            continue
        route_id = make_id("symfony_route", name)
        label = f"{route.get('method', 'ANY')} {route['path']} ({name})"
        result["nodes"].append(fragment.node(route_id, label, source_file))
        target = psr4.method_node_id(controller_class, method or "__invoke")
        result["edges"].append(fragment.edge(route_id, target, "serves", source_file))
    return result
