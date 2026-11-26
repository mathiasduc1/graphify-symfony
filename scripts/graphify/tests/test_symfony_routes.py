import json
import unittest
from pathlib import Path

from graphify.ids import make_id

from codegraph.symfony_routes import extract_routes


class FakePsr4:
    def class_node_id(self, fqcn):
        return make_id(fqcn)

    def method_node_id(self, fqcn, method):
        return make_id(fqcn, method)

    def is_project_class(self, fqcn):
        return fqcn.startswith("App\\")


ROUTER = json.dumps({
    "meetup_cancel": {"path": "/meetups/{id}", "method": "DELETE", "defaults": {"_controller": "App\\Controller\\MeetupController::cancel"}},
    "health": {"path": "/health", "method": "GET", "defaults": {"_controller": "App\\Controller\\HealthController"}},
    "no_controller": {"path": "/static", "method": "ANY", "defaults": {}},
})


class RoutesExtractionTest(unittest.TestCase):
    def setUp(self):
        self.fragment = extract_routes(ROUTER, FakePsr4(), "config/routes.yaml")
        self.relations = {(e["source"], e["relation"], e["target"]) for e in self.fragment["edges"]}

    def test_a_route_serves_its_controller_method(self):
        self.assertIn(
            (make_id("symfony_route", "meetup_cancel"), "serves", make_id("App\\Controller\\MeetupController", "cancel")),
            self.relations,
        )

    def test_an_invokable_controller_is_served_through_invoke(self):
        self.assertIn(
            (make_id("symfony_route", "health"), "serves", make_id("App\\Controller\\HealthController", "__invoke")),
            self.relations,
        )

    def test_a_route_without_controller_has_no_edge(self):
        self.assertFalse(any(source == make_id("symfony_route", "no_controller") for source, _, _ in self.relations))

    def test_a_route_node_shows_its_method_and_path(self):
        labels = {n["id"]: n["label"] for n in self.fragment["nodes"]}
        self.assertEqual("DELETE /meetups/{id} (meetup_cancel)", labels[make_id("symfony_route", "meetup_cancel")])

    def test_a_service_id_controller_produces_no_node_and_no_edge(self):
        service_id_router = json.dumps({
            "api_doc": {"path": "/api/doc", "method": "GET", "defaults": {"_controller": "nelmio_api_doc.controller.swagger_ui"}},
        })
        fragment = extract_routes(service_id_router, FakePsr4(), "config/routes.yaml")
        self.assertEqual(0, len(fragment["nodes"]))
        self.assertEqual(0, len(fragment["edges"]))

    def test_a_vendor_class_controller_produces_no_node_and_no_edge(self):
        vendor_router = json.dumps({
            "profiler": {"path": "/_profiler/{token}", "method": "GET", "defaults": {"_controller": "Symfony\\Bundle\\WebProfilerBundle\\Controller\\ProfilerController::panelAction"}},
        })
        fragment = extract_routes(vendor_router, FakePsr4(), "config/routes.yaml")
        self.assertEqual(0, len(fragment["nodes"]))
        self.assertEqual(0, len(fragment["edges"]))

    def test_an_empty_router_json_array_returns_empty_fragment(self):
        empty_array = "[]"
        fragment = extract_routes(empty_array, FakePsr4(), "config/routes.yaml")
        self.assertEqual(0, len(fragment["nodes"]))
        self.assertEqual(0, len(fragment["edges"]))

    def test_a_defaults_list_is_treated_as_no_defaults(self):
        mixed_router = json.dumps({
            "normal": {"path": "/normal", "method": "GET", "defaults": {"_controller": "App\\Controller\\NormalController"}},
            "with_empty_list": {"path": "/broken", "method": "GET", "defaults": []},
        })
        fragment = extract_routes(mixed_router, FakePsr4(), "config/routes.yaml")
        self.assertEqual(1, len(fragment["nodes"]))
        self.assertEqual(1, len(fragment["edges"]))
        node_ids = {n["id"] for n in fragment["nodes"]}
        self.assertIn(make_id("symfony_route", "normal"), node_ids)
        self.assertNotIn(make_id("symfony_route", "with_empty_list"), node_ids)


class FixtureRoutesTest(unittest.TestCase):
    def test_routes_from_fixture(self):
        router = (Path(__file__).resolve().parent / "fixtures" / "symfony81" / "router.json").read_text(encoding="utf-8")
        fragment = extract_routes(router, FakePsr4(), "config/routes.yaml")
        relations = {(e["source"], e["relation"], e["target"]) for e in fragment["edges"]}
        self.assertIn(
            (make_id("symfony_route", "registration_register"), "serves", make_id("App\\Registration\\RegistrationController", "__invoke")),
            relations,
        )
        labels = {n["id"]: n["label"] for n in fragment["nodes"]}
        self.assertEqual("POST /registrations (registration_register)", labels[make_id("symfony_route", "registration_register")])


if __name__ == "__main__":
    unittest.main()
