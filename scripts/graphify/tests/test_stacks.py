import unittest
from pathlib import Path

from graphify.ids import make_id

from codegraph.psr4 import Psr4Map
from codegraph.symfony_container import extract_container, removed_unused_ids

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SOURCE = "var/cache/dev/App_KernelDevDebugContainer.xml"
USE_CASE = "registration_register_use_case"
HANDLING = "registration_register_handling"
NOTIFIER_STACK = "notification_notifier_stack"
REPLAY = "registration_replay_use_case"
IMPORT = "registration_import_use_case"


def fixture_psr4() -> Psr4Map:
    known = set()
    for base in (FIXTURES / "app" / "src", FIXTURES / "app-8.1-overlay" / "src"):
        known.update(f"src/{path.relative_to(base).as_posix()}" for path in base.rglob("*.php"))
    return Psr4Map([("App\\", "src")], known)


def extract_fixture(version: str) -> dict:
    directory = FIXTURES / version
    return extract_container(
        (directory / "container.xml").read_text(encoding="utf-8"),
        fixture_psr4(),
        SOURCE,
        removed_unused_ids((directory / "compiler.log").read_text(encoding="utf-8")),
    )


def sid(service_id: str) -> str:
    return make_id("symfony_service", service_id)


def stack(stack_id: str) -> str:
    return make_id("symfony_stack", stack_id)


class NamedStackContract:
    VERSION = ""

    def setUp(self):
        self.fragment = extract_fixture(self.VERSION)
        self.relations = {(edge["source"], edge["relation"], edge["target"]) for edge in self.fragment["edges"]}
        self.labels = {node["id"]: node["label"] for node in self.fragment["nodes"]}

    def test_stack_node_aliases_outer_frame(self):
        self.assertEqual(f"stack {USE_CASE}", self.labels[stack(USE_CASE)])
        self.assertIn((stack(USE_CASE), "aliases", sid(f".{USE_CASE}.0")), self.relations)
        self.assertEqual(f".{USE_CASE}.0 (RegisterWithPresentation)", self.labels[sid(f".{USE_CASE}.0")])

    def test_frames_chain_in_declared_order(self):
        cloned = f".{USE_CASE}.2.{HANDLING}.0"
        for outer, inner in ((f".{USE_CASE}.0", f".{USE_CASE}.1"), (f".{USE_CASE}.1", cloned), (cloned, f"{cloned}.inner")):
            self.assertIn((sid(outer), "decorates", sid(inner)), self.relations)
        self.assertIn(f"(RegisterWithTransaction)", self.labels[sid(cloned)])
        self.assertIn(f"(Register)", self.labels[sid(f"{cloned}.inner")])

    def test_includes_stack(self):
        self.assertIn((stack(USE_CASE), "includes_stack", stack(HANDLING)), self.relations)

    def test_a_stack_whose_own_frames_are_unused_is_still_a_node(self):
        self.assertEqual(f"stack {HANDLING}", self.labels[stack(HANDLING)])
        self.assertFalse(any(source == stack(HANDLING) and relation == "aliases" for source, relation, _ in self.relations))

    def test_controller_injects_outer_frame(self):
        self.assertIn((sid("App\\Registration\\RegistrationController"), "injects", sid(f".{USE_CASE}.0")), self.relations)

    def test_a_stack_starting_with_a_referenced_stack(self):
        self.assertEqual(f"stack {REPLAY}", self.labels[stack(REPLAY)])
        self.assertIn((stack(REPLAY), "includes_stack", stack(HANDLING)), self.relations)

    def test_a_decorated_stack_aliases_its_decorator(self):
        self.assertIn((stack(REPLAY), "aliases", sid("registration_replay_audit")), self.relations)
        self.assertIn((sid("registration_replay_audit"), "decorates", sid(f".{REPLAY}.0.{HANDLING}.0")), self.relations)

    def test_a_stack_starting_with_a_service_reference(self):
        self.assertEqual(f"stack {IMPORT}", self.labels[stack(IMPORT)])
        self.assertIn((stack(IMPORT), "aliases", sid(f".{IMPORT}.0App\\Registration\\RegisterWithAccessGuard")), self.relations)
        self.assertFalse(any(source == stack(IMPORT) and relation == "includes_stack" for source, relation, _ in self.relations))

    def test_a_routed_message_from_a_real_compile(self):
        transport = make_id("symfony_transport", "async")
        message = fixture_psr4().class_node_id("App\\Registration\\RegistrationConfirmed")
        self.assertIn((message, "routes_to", transport), self.relations)

    def test_a_workflow_from_a_real_compile(self):
        workflow = make_id("symfony_workflow", "registration")
        pending = make_id("symfony_workflow", "registration", "pending")
        confirmed = make_id("symfony_workflow", "registration", "confirmed")
        self.assertIn((workflow, "contains", pending), self.relations)
        self.assertIn((pending, "transitions_to", confirmed), self.relations)
        self.assertIn((workflow, "supports", fixture_psr4().class_node_id("App\\Registration\\Registration")), self.relations)

    def test_a_stack_edge_is_a_deterministic_symfony_edge(self):
        for edge in self.fragment["edges"]:
            if edge["relation"] == "includes_stack":
                self.assertEqual(("EXTRACTED", "symfony", SOURCE), (edge["confidence"], edge["_origin"], edge["source_file"]))


class Symfony74StackTest(NamedStackContract, unittest.TestCase):
    VERSION = "symfony74"

    def test_no_tag_decorator_stack_before_81(self):
        self.assertNotIn(stack(NOTIFIER_STACK), self.labels)


class Symfony81StackTest(NamedStackContract, unittest.TestCase):
    VERSION = "symfony81"

    def test_decorates_tag_stack_is_one_node(self):
        stack_nodes = [node_id for node_id in self.labels if node_id.startswith("symfony_stack_")]
        self.assertEqual(sorted(stack(name) for name in (USE_CASE, HANDLING, REPLAY, IMPORT, NOTIFIER_STACK)), sorted(stack_nodes))
        self.assertEqual(f"stack {NOTIFIER_STACK}", self.labels[stack(NOTIFIER_STACK)])
        for tagged in ("App\\Notification\\EmailNotifier", "App\\Notification\\SmsNotifier"):
            self.assertIn((stack(NOTIFIER_STACK), "aliases", sid(f"..stack.{tagged}.{NOTIFIER_STACK}.0")), self.relations)

    def test_a_tag_decorator_clone_chain_ends_on_the_tagged_service(self):
        clone = f"..stack.App\\Notification\\EmailNotifier.{NOTIFIER_STACK}"
        self.assertIn((sid(f"{clone}.0"), "decorates", sid(f"{clone}.0.inner")), self.relations)
        self.assertIn((sid(f"{clone}.0.inner"), "decorates", sid(f"{clone}.1.inner")), self.relations)
        self.assertIn("(EmailNotifier)", self.labels[sid(f"{clone}.1.inner")])


if __name__ == "__main__":
    unittest.main()
