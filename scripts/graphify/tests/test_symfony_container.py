import hashlib
import unittest

from graphify.ids import make_id

from codegraph.symfony_container import extract_container, removed_unused_ids

XML = r"""<?xml version="1.0" encoding="utf-8"?>
<container xmlns="http://symfony.com/schema/dic/services">
  <services>
    <service id="App\UseCase\CancelWithHandling" class="App\UseCase\CancelWithHandling">
      <tag name="container.decorator" id="App\UseCase\Cancel" inner="App\UseCase\CancelWithHandling.inner"/>
      <argument type="service" id="App\UseCase\CancelWithHandling.inner"/>
      <argument type="service" id="app.repository.meetup"/>
    </service>
    <service id="App\UseCase\CancelWithHandling.inner" class="App\UseCase\Cancel"/>
    <service id="App\UseCase\Cancel" alias="App\UseCase\CancelWithHandling"/>
    <service id="app.repository.meetup" alias="App\Repository\MeetupRepository"/>
    <service id="App\Repository\MeetupReader" alias="App\Repository\MeetupRepository"/>
    <service id="App\Repository\MeetupRepository" class="App\Repository\MeetupRepository"/>
    <service id="App\Broken" class="App\Broken">
      <tag name="container.error" message="Cannot autowire"/>
      <argument type="service" id="App\Repository\MeetupRepository"/>
    </service>
    <service id="messenger.senders_locator" class="Symfony\Component\Messenger\Transport\Sender\SendersLocator">
      <argument type="collection">
        <argument key="App\Message\MeetupCancelled" type="collection">
          <argument>event_messages</argument>
        </argument>
      </argument>
    </service>
    <service id="state_machine.lifecycle.definition" class="Symfony\Component\Workflow\Definition">
      <argument type="collection">
        <argument>created</argument>
        <argument>published</argument>
      </argument>
      <argument type="collection">
        <argument type="service" id=".state_machine.lifecycle.transition.0"/>
      </argument>
    </service>
    <service id=".state_machine.lifecycle.transition.0" class="Symfony\Component\Workflow\Transition">
      <argument>publish</argument>
      <argument>created</argument>
      <argument>published</argument>
    </service>
    <service id="workflow.registry" class="Symfony\Component\Workflow\Registry">
      <call method="addWorkflow">
        <argument type="service" id="debug.state_machine.lifecycle"/>
        <argument type="service">
          <service class="Symfony\Component\Workflow\SupportStrategy\InstanceOfSupportStrategy">
            <argument>App\Entity\Ticket</argument>
          </service>
        </argument>
      </call>
    </service>
  </services>
</container>
"""


class FakePsr4:
    def is_project_class(self, fqcn):
        return fqcn.lstrip("\\").startswith("App\\")

    def class_node_id(self, fqcn):
        return make_id(fqcn.lstrip("\\"))

    def method_node_id(self, fqcn, method):
        return make_id(fqcn.lstrip("\\"), method)


SOURCE = "var/cache/dev/App_KernelDevDebugContainer.xml"


def relations(fragment):
    return {(edge["source"], edge["relation"], edge["target"]) for edge in fragment["edges"]}


def labels(fragment):
    return {node["id"]: node["label"] for node in fragment["nodes"]}


def cid(fqcn):
    return make_id(fqcn)


def sid(service_id):
    return make_id("symfony_service", service_id)


CANCEL = "App\\UseCase\\CancelWithHandling"
CANCEL_INNER = "App\\UseCase\\CancelWithHandling.inner"
REPOSITORY = "App\\Repository\\MeetupRepository"


class ContainerExtractionTest(unittest.TestCase):
    def setUp(self):
        self.fragment = extract_container(XML, FakePsr4(), SOURCE, frozenset())
        self.relations = relations(self.fragment)
        self.labels = labels(self.fragment)

    def test_a_service_named_after_its_class_is_labelled_by_its_short_class(self):
        self.assertEqual("service CancelWithHandling", self.labels[sid(CANCEL)])

    def test_a_service_with_its_own_id_is_labelled_by_id_and_short_class(self):
        self.assertEqual(f"{CANCEL_INNER} (Cancel)", self.labels[sid(CANCEL_INNER)])

    def test_a_service_node_comes_from_the_container_file(self):
        service = next(node for node in self.fragment["nodes"] if node["id"] == sid(CANCEL))
        self.assertEqual(SOURCE, service["source_file"])

    def test_a_service_is_an_instance_of_its_class(self):
        self.assertIn((sid(CANCEL), "instance_of", cid(CANCEL)), self.relations)
        self.assertIn((sid(CANCEL_INNER), "instance_of", cid("App\\UseCase\\Cancel")), self.relations)

    def test_an_interface_alias_points_to_the_service_it_resolves_to(self):
        self.assertIn((cid("App\\Repository\\MeetupReader"), "aliases", sid(REPOSITORY)), self.relations)

    def test_the_decorated_class_name_points_to_its_decorator_service(self):
        self.assertIn((cid("App\\UseCase\\Cancel"), "aliases", sid(CANCEL)), self.relations)

    def test_a_decorator_points_to_the_decorated_service(self):
        self.assertIn((sid(CANCEL), "decorates", sid(CANCEL_INNER)), self.relations)

    def test_the_decorated_argument_is_not_also_an_injection(self):
        self.assertNotIn((sid(CANCEL), "injects", sid(CANCEL_INNER)), self.relations)

    def test_an_injection_resolves_the_alias_to_the_service(self):
        self.assertIn((sid(CANCEL), "injects", sid(REPOSITORY)), self.relations)

    def test_a_service_in_error_contributes_nothing(self):
        self.assertNotIn(sid("App\\Broken"), self.labels)
        self.assertFalse(any(sid("App\\Broken") in (source, target) for source, _, target in self.relations))

    def test_a_routed_message_points_to_its_transport(self):
        self.assertIn((cid("App\\Message\\MeetupCancelled"), "routes_to", make_id("symfony_transport", "event_messages")), self.relations)

    def test_a_workflow_carries_places_transitions_and_supported_class(self):
        workflow = make_id("symfony_workflow", "lifecycle")
        created = make_id("symfony_workflow", "lifecycle", "created")
        published = make_id("symfony_workflow", "lifecycle", "published")
        self.assertIn((workflow, "contains", created), self.relations)
        self.assertIn((created, "transitions_to", published), self.relations)
        self.assertIn((workflow, "supports", cid("App\\Entity\\Ticket")), self.relations)

    def test_every_edge_is_a_deterministic_symfony_edge(self):
        for edge in self.fragment["edges"]:
            self.assertEqual("EXTRACTED", edge["confidence"])
            self.assertEqual("symfony", edge["_origin"])
            self.assertEqual(SOURCE, edge["source_file"])

    def test_only_usable_project_services_become_service_nodes(self):
        service_nodes = {node_id for node_id in self.labels if node_id.startswith("symfony_service_")}
        self.assertEqual({sid(CANCEL), sid(CANCEL_INNER), sid(REPOSITORY)}, service_nodes)


def wrap(body):
    return '<container xmlns="http://symfony.com/schema/dic/services"><services>' + body + '</services></container>'


def extract(body, removed_unused=frozenset()):
    return extract_container(wrap(body), FakePsr4(), SOURCE, removed_unused)


def edges_of(fragment, relation):
    return [edge for edge in fragment["edges"] if edge["relation"] == relation]


def pairs_of(fragment, relation):
    return {(edge["source"], edge["target"]) for edge in edges_of(fragment, relation)}


class ExternalTargetTest(unittest.TestCase):
    BODY = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <argument type="service" id="logger"/>
  <argument type="service" id="App\Broken"/>
</service>
<service id="logger" class="Monolog\Logger"/>
<service id="App\Broken" class="App\Broken"><tag name="container.error" message="Cannot autowire"/></service>
<service id="App\Contract\Clock" alias="clock"/>
<service id="clock" class="Symfony\Component\Clock\Clock"/>
<service id="Psr\Log\LoggerInterface" alias="logger"/>
<service id="Symfony\Contracts\Service\ResetInterface" alias="App\Holder"/>
"""

    def setUp(self):
        self.fragment = extract(self.BODY)
        self.relations = relations(self.fragment)
        self.labels = labels(self.fragment)

    def test_an_injected_vendor_service_is_targeted_by_its_class(self):
        self.assertIn((sid("App\\Holder"), "injects", cid("Monolog\\Logger")), self.relations)
        self.assertNotIn(sid("logger"), self.labels)

    def test_an_external_class_node_is_labelled_by_its_class_name(self):
        external = next(node for node in self.fragment["nodes"] if node["id"] == cid("Monolog\\Logger"))
        self.assertEqual("Monolog\\Logger", external["label"])
        self.assertEqual("", external["source_file"])

    def test_an_injected_unusable_project_service_is_targeted_by_its_class(self):
        self.assertIn((sid("App\\Holder"), "injects", cid("App\\Broken")), self.relations)
        self.assertNotIn(cid("App\\Broken"), self.labels)

    def test_a_project_interface_aliased_to_a_vendor_service_points_to_its_class(self):
        self.assertIn((cid("App\\Contract\\Clock"), "aliases", cid("Symfony\\Component\\Clock\\Clock")), self.relations)
        self.assertEqual("Symfony\\Component\\Clock\\Clock", self.labels[cid("Symfony\\Component\\Clock\\Clock")])

    def test_a_vendor_interface_aliased_to_a_project_service_points_to_the_service(self):
        self.assertIn((cid("Symfony\\Contracts\\Service\\ResetInterface"), "aliases", sid("App\\Holder")), self.relations)
        self.assertEqual("Symfony\\Contracts\\Service\\ResetInterface", self.labels[cid("Symfony\\Contracts\\Service\\ResetInterface")])

    def test_a_vendor_alias_of_a_vendor_service_is_not_project_wiring(self):
        self.assertFalse(any(source == cid("Psr\\Log\\LoggerInterface") for source, _, _ in self.relations))

    def test_a_class_name_aliased_to_one_of_its_own_services_adds_no_alias(self):
        body = r"""
<service id="App\Kernel" alias="kernel"/>
<service id="kernel" class="App\Kernel" public="true"/>
"""
        fragment = extract(body)
        self.assertEqual([], edges_of(fragment, "aliases"))
        self.assertIn((sid("kernel"), "instance_of", cid("App\\Kernel")), relations(fragment))

    def test_an_alias_to_a_service_in_error_adds_no_edge(self):
        body = r"""
<service id="App\Listing" alias="App\ListUseCase"/>
<service id="App\ListUseCase" class="App\ListUseCase"><tag name="container.error" message="Cannot autowire"/></service>
"""
        self.assertEqual([], edges_of(extract(body), "aliases"))


class SeveralServicesOfOneClassTest(unittest.TestCase):
    def test_each_service_of_a_class_is_its_own_node(self):
        body = r"""
<service id="app.first_mailer" class="App\Mailer" public="true"/>
<service id="app.second_mailer" class="App\Mailer" public="true"/>
"""
        self.assertEqual(
            {(sid("app.first_mailer"), cid("App\\Mailer")), (sid("app.second_mailer"), cid("App\\Mailer"))},
            pairs_of(extract(body), "instance_of"),
        )


STACK = r"""
<service id="stack" alias=".stack.0"/>
<service id=".stack.0" class="App\Stack\Outer">
  <tag name="container.decorator" id="stack" inner=".stack.0.inner"/>
  <argument type="service" id=".stack.1"/>
</service>
<service id=".stack.0.inner" alias=".stack.1"/>
<service id=".stack.1" class="App\Stack\Middle">
  <argument type="service" id=".stack.1.inner"/>
</service>
<service id=".stack.1.inner" class="App\Stack\Core"/>
"""


class DecoratorStackTest(unittest.TestCase):
    def test_a_stack_yields_one_edge_per_adjacent_layer_and_no_skip_layer_edge(self):
        fragment = extract(STACK)
        self.assertEqual(
            {(sid(".stack.0"), sid(".stack.1")), (sid(".stack.1"), sid(".stack.1.inner"))},
            pairs_of(fragment, "decorates"),
        )
        self.assertEqual(set(), pairs_of(fragment, "injects"))

    def test_a_class_named_layer_gets_its_edge(self):
        body = r"""
<service id=".Stack.0App\Outer" class="App\Outer" public="true">
  <argument type="service" id=".Stack.1App\Middle"/>
</service>
<service id=".Stack.0App\Outer.inner" alias=".Stack.1App\Middle"/>
<service id=".Stack.1App\Middle" class="App\Middle">
  <argument type="service" id=".Stack.1App\Middle.inner"/>
</service>
<service id=".Stack.1App\Middle.inner" class="App\Core"/>
"""
        found = relations(extract(body))
        self.assertIn((sid(".Stack.0App\\Outer"), "decorates", sid(".Stack.1App\\Middle")), found)
        self.assertIn((sid(".Stack.1App\\Middle"), "decorates", sid(".Stack.1App\\Middle.inner")), found)

    def test_a_nested_stack_argument_gets_its_edge(self):
        body = r"""
<service id=".s.4" class="App\Layer" public="true">
  <argument type="service" id=".s.5.h.0"/>
</service>
<service id=".s.4.inner" alias=".s.5.h.0"/>
<service id=".s.5.h.0" class="App\Handler"/>
"""
        self.assertIn((sid(".s.4"), "decorates", sid(".s.5.h.0")), relations(extract(body)))

    def test_a_decorator_tag_names_its_inner_service(self):
        body = r"""
<service id="App\Outer" class="App\Outer" public="true">
  <argument type="service" id=".renamed.0.inner"/>
</service>
<service id=".renamed.0.inner" class="App\Retry">
  <tag name="container.decorator" id="App\Mailer" inner=".renamed.1.inner"/>
  <argument type="service" id=".renamed.1.inner"/>
</service>
<service id=".renamed.1.inner" class="App\Mailer"/>
"""
        found = relations(extract(body))
        self.assertIn((sid(".renamed.0.inner"), "decorates", sid(".renamed.1.inner")), found)
        self.assertNotIn((sid(".renamed.0.inner"), "injects", sid(".renamed.1.inner")), found)

    def test_a_plain_injection_is_not_a_decoration(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <argument type="service" id="App\Repo"/>
</service>
<service id="App\Repo" class="App\Repo"/>
"""
        self.assertEqual([], edges_of(extract(body), "decorates"))

    def test_a_decorator_wrapping_its_own_class_decorates_the_other_service(self):
        body = r"""
<service id=".s.7" class="App\Loop" public="true">
  <argument type="service" id=".s.7.inner"/>
</service>
<service id=".s.7.inner" class="App\Loop"/>
"""
        self.assertEqual({(sid(".s.7"), sid(".s.7.inner"))}, pairs_of(extract(body), "decorates"))

    def test_a_service_referencing_itself_yields_no_edge(self):
        body = r"""
<service id="App\Loop" class="App\Loop" public="true">
  <argument type="service" id="app.loop"/>
</service>
<service id="app.loop" alias="App\Loop"/>
"""
        fragment = extract(body)
        self.assertEqual([], edges_of(fragment, "injects"))
        self.assertEqual([], edges_of(fragment, "decorates"))


class UnusedDefinitionTest(unittest.TestCase):
    BODY = r"""
<service id="App\Ghost" class="App\Ghost"><argument type="service" id="App\Used"/></service>
<service id="App\Holder" class="App\Holder" public="true"><argument type="service" id="App\Referenced"/></service>
<service id="App\Referenced" class="App\Referenced"><argument type="service" id="App\Used"/></service>
<service id="App\Used" class="App\Used"/>
"""

    def test_a_definition_removed_as_unused_contributes_no_node_and_no_edge(self):
        fragment = extract(self.BODY, {"App\\Ghost"})
        self.assertNotIn(sid("App\\Ghost"), labels(fragment))
        self.assertFalse(any(edge["source"] == sid("App\\Ghost") for edge in fragment["edges"]))

    def test_a_referenced_definition_contributes_its_edges(self):
        found = relations(extract(self.BODY))
        self.assertIn((sid("App\\Referenced"), "injects", sid("App\\Used")), found)
        self.assertIn((sid("App\\Holder"), "injects", sid("App\\Referenced")), found)

    def test_a_definition_referenced_only_by_a_factory_is_kept(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <factory service="App\Made" method="create"/>
</service>
<service id="App\Made" class="App\Made"><argument type="service" id="App\Repo"/></service>
<service id="App\Repo" class="App\Repo"/>
"""
        self.assertIn((sid("App\\Made"), "injects", sid("App\\Repo")), relations(extract(body)))

    def test_a_definition_referenced_only_by_a_configurator_is_kept(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <configurator service="App\Made" method="configure"/>
</service>
<service id="App\Made" class="App\Made"><argument type="service" id="App\Repo"/></service>
<service id="App\Repo" class="App\Repo"/>
"""
        self.assertIn((sid("App\\Made"), "injects", sid("App\\Repo")), relations(extract(body)))


COMPILER_LOG = r"""Symfony\Component\DependencyInjection\Compiler\ResolveChildDefinitionsPass: Resolving inheritance for "App\Child" (parent: App\Parent).
Symfony\Component\DependencyInjection\Compiler\RemovePrivateAliasesPass: Removed service "app.repository.private"; reason: private alias.
Symfony\Component\DependencyInjection\Compiler\RemoveAbstractDefinitionsPass: Removed service "App\Abstract"; reason: abstract.
Symfony\Component\DependencyInjection\Compiler\RemoveUnusedDefinitionsPass: Removed service "App\Dead"; reason: unused.
Symfony\Component\DependencyInjection\Compiler\RemoveUnusedDefinitionsPass: Removed service ".stack.0"; reason: unused.
Symfony\Component\DependencyInjection\Compiler\InlineServiceDefinitionsPass: Inlined service "App\Inlined" to "App\Holder".
"""


class RemovedUnusedLogTest(unittest.TestCase):
    def test_only_the_services_removed_as_unused_are_read_from_the_compiler_log(self):
        self.assertEqual({"App\\Dead", ".stack.0"}, removed_unused_ids(COMPILER_LOG))

    def test_a_line_that_only_mentions_the_pass_is_ignored(self):
        log = 'Symfony\\Component\\DependencyInjection\\Compiler\\RemoveUnusedDefinitionsPass: Removed service "App\\X"; reason: unused. (kept)\n'
        self.assertEqual(set(), removed_unused_ids(log))


class RemovedUnusedTest(unittest.TestCase):
    BODY = r"""
<service id="App\Holder" class="App\Holder" public="true"/>
<service id="App\Dead" class="App\Dead"><tag name="kernel.reset" method="reset"/><argument type="service" id="App\B"/></service>
<service id="App\B" class="App\B"/>
<service id="App\Contract\Dead" alias="App\Dead"/>
<service id="App\Lonely" class="App\Lonely"/>
"""

    def setUp(self):
        self.fragment = extract(self.BODY, {"App\\Dead", "App\\B"})

    def test_a_service_removed_as_unused_contributes_no_node_and_no_edge(self):
        found = labels(self.fragment)
        for removed in ("App\\Dead", "App\\B"):
            self.assertNotIn(sid(removed), found)
            self.assertFalse(any(sid(removed) in (edge["source"], edge["target"]) for edge in self.fragment["edges"]))

    def test_an_alias_to_a_service_removed_as_unused_adds_no_edge(self):
        self.assertEqual([], edges_of(self.fragment, "aliases"))

    def test_a_service_absent_from_the_log_is_kept_even_when_nothing_references_it(self):
        self.assertIn(sid("App\\Lonely"), labels(self.fragment))

    def test_a_tagged_service_is_dropped_when_the_log_removes_it(self):
        self.assertIn(sid("App\\Dead"), labels(extract(self.BODY)))
        self.assertNotIn(sid("App\\Dead"), labels(self.fragment))


class CollectionInjectionTest(unittest.TestCase):
    def test_a_service_inside_a_collection_at_any_depth_is_an_injection(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <argument type="collection">
    <argument type="service" id="App\One"/>
    <argument key="nested" type="collection"><argument type="service" id="App\Two"/></argument>
  </argument>
  <call method="setThree"><argument type="collection"><argument type="service" id="App\Three"/></argument></call>
</service>
<service id="App\One" class="App\One"/>
<service id="App\Two" class="App\Two"/>
<service id="App\Three" class="App\Three"/>
"""
        self.assertEqual(
            {(sid("App\\Holder"), sid(name)) for name in ("App\\One", "App\\Two", "App\\Three")},
            pairs_of(extract(body), "injects"),
        )

    def test_a_tagged_iterator_is_not_expanded(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <argument type="tagged_iterator" tag="app.handler"/>
</service>
<service id="App\Handler" class="App\Handler"><tag name="app.handler"/></service>
"""
        self.assertEqual([], edges_of(extract(body), "injects"))


class ServiceIdCollisionTest(unittest.TestCase):
    BODY = r"""
<service id="a._x" class="App\X" public="true"/>
<service id="a.x" class="App\X" public="true"/>
<service id="App\Holder" class="App\Holder" public="true"><argument type="service" id="a._x"/></service>
"""

    def disambiguated(self, service_id):
        return make_id("symfony_service", service_id + "_" + hashlib.sha1(service_id.encode("utf-8")).hexdigest()[:8])

    def test_ids_that_differ_only_by_punctuation_get_distinct_nodes(self):
        self.assertEqual(
            {(self.disambiguated("a._x"), cid("App\\X")), (self.disambiguated("a.x"), cid("App\\X"))},
            {pair for pair in pairs_of(extract(self.BODY), "instance_of") if pair[1] == cid("App\\X")},
        )

    def test_an_injection_targets_the_disambiguated_node(self):
        self.assertIn((sid("App\\Holder"), "injects", self.disambiguated("a._x")), relations(extract(self.BODY)))

    def test_a_service_without_collision_keeps_its_plain_id(self):
        self.assertIn(sid("App\\Holder"), labels(extract(self.BODY)))


class AliasSourceTest(unittest.TestCase):
    def test_only_a_class_name_can_be_an_alias_source(self):
        body = r"""
<service id="App\X" class="App\X" public="true"/>
<service id="App\Y" class="App\Y" public="true"/>
<service id="console.command.public_alias.App\X" alias="App\X"/>
<service id=".x.0.inner" alias="App\Y"/>
"""
        self.assertEqual([], edges_of(extract(body), "aliases"))


class SetterInjectionTest(unittest.TestCase):
    def test_a_service_argument_of_a_call_is_an_injection(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <call method="setRepository"><argument type="service" id="App\Repo"/></call>
</service>
<service id="App\Repo" class="App\Repo"/>
"""
        self.assertIn((sid("App\\Holder"), "injects", sid("App\\Repo")), relations(extract(body)))


class DeduplicationTest(unittest.TestCase):
    def test_a_repeated_edge_appears_once(self):
        body = r"""
<service id="App\Holder" class="App\Holder" public="true">
  <argument type="service" id="App\Repo"/>
  <argument type="service" id="App\Repo"/>
  <call method="setRepository"><argument type="service" id="App\Repo"/></call>
</service>
<service id="App\Repo" class="App\Repo"/>
"""
        self.assertEqual(1, len(edges_of(extract(body), "injects")))

    def test_a_repeated_external_class_node_appears_once(self):
        body = r"""
<service id="App\One" class="App\One" public="true"><argument type="service" id="logger"/></service>
<service id="App\Two" class="App\Two" public="true"><argument type="service" id="logger"/></service>
<service id="logger" class="Monolog\Logger"/>
"""
        fragment = extract(body)
        self.assertEqual(1, len([node for node in fragment["nodes"] if node["id"] == cid("Monolog\\Logger")]))

    def test_a_repeated_transport_node_appears_once(self):
        body = r"""
<service id="messenger.senders_locator" class="Symfony\Component\Messenger\Transport\Sender\SendersLocator">
  <argument type="collection">
    <argument key="App\Message\One" type="collection"><argument>bus</argument></argument>
    <argument key="App\Message\Two" type="collection"><argument>bus</argument></argument>
  </argument>
</service>
"""
        fragment = extract(body)
        transports = [node for node in fragment["nodes"] if node["id"] == make_id("symfony_transport", "bus")]
        self.assertEqual(1, len(transports))
        self.assertEqual(2, len(edges_of(fragment, "routes_to")))

    def test_transitions_between_the_same_places_merge_their_names(self):
        body = r"""
<service id="workflow.flow.definition" class="Symfony\Component\Workflow\Definition">
  <argument type="collection"><argument>a</argument><argument>b</argument></argument>
  <argument type="collection">
    <argument type="service" id=".workflow.flow.transition.0"/>
    <argument type="service" id=".workflow.flow.transition.1"/>
  </argument>
</service>
<service id=".workflow.flow.transition.0" class="Symfony\Component\Workflow\Transition">
  <argument>go</argument><argument>a</argument><argument>b</argument>
</service>
<service id=".workflow.flow.transition.1" class="Symfony\Component\Workflow\Transition">
  <argument>advance</argument><argument>a</argument><argument>b</argument>
</service>
"""
        transitions = edges_of(extract(body), "transitions_to")
        self.assertEqual(1, len(transitions))
        self.assertEqual("go, advance", transitions[0]["transition"])


class ExternalMessageAndSupportedClassTest(unittest.TestCase):
    def test_a_vendor_message_and_a_vendor_supported_class_get_labelled_nodes(self):
        body = r"""
<service id="messenger.senders_locator" class="Symfony\Component\Messenger\Transport\Sender\SendersLocator">
  <argument type="collection">
    <argument key="Symfony\Component\Mailer\Messenger\SendEmailMessage" type="collection"><argument>async</argument></argument>
  </argument>
</service>
"""
        found = labels(extract(body))
        self.assertEqual(
            "Symfony\\Component\\Mailer\\Messenger\\SendEmailMessage",
            found[cid("Symfony\\Component\\Mailer\\Messenger\\SendEmailMessage")],
        )


if __name__ == "__main__":
    unittest.main()


class ContainerWithoutOptionalFeaturesTest(unittest.TestCase):
    def test_container_without_messenger_or_workflow(self):
        fragment = extract(r'<service id="App\Holder" class="App\Holder" public="true"/>')
        found = {edge["relation"] for edge in fragment["edges"]}
        self.assertEqual({"instance_of"}, found)
