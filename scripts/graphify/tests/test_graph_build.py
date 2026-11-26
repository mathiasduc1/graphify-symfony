import unittest

from graphify.build import build_from_json
from graphify.ids import make_id

from codegraph.assembly import assemble
from codegraph.deptrac import extract_deptrac
from codegraph.symfony_container import extract_container

SOURCE = "var/cache/dev/App_KernelDevDebugContainer.xml"

CLASS_A = "App\\Handling\\A"
CLASS_B = "App\\Handling\\B"
INTERFACE_I = "App\\Handling\\I"

XML = r"""<container xmlns="http://symfony.com/schema/dic/services"><services>
<service id="App\Handling\A" class="App\Handling\A" public="true">
  <tag name="container.decorator" id="App\Handling\B" inner="App\Handling\A.inner"/>
  <argument type="service" id="App\Handling\A.inner"/>
</service>
<service id="App\Handling\A.inner" class="App\Handling\B"/>
<service id="App\Handling\B" alias="App\Handling\A"/>
<service id="App\Handling\I" alias="App\Handling\A"/>
</services></container>"""


def ast_class_id(fqcn):
    short = fqcn.rsplit("\\", 1)[-1]
    return make_id(f"src/Handling/{short}", short)


class Psr4:
    def is_project_class(self, fqcn):
        return fqcn.lstrip("\\").startswith("App\\")

    def class_node_id(self, fqcn):
        return ast_class_id(fqcn.lstrip("\\"))


def ast_node(fqcn):
    short = fqcn.rsplit("\\", 1)[-1]
    return {
        "id": ast_class_id(fqcn),
        "label": short,
        "file_type": "code",
        "source_file": f"src/Handling/{short}.php",
        "source_location": "L5",
        "_origin": "ast",
    }


def ast_edge(source, target, relation):
    return {
        "source": ast_class_id(source),
        "target": ast_class_id(target),
        "relation": relation,
        "confidence": "EXTRACTED",
        "confidence_score": 1.0,
        "source_file": "src/Handling/A.php",
        "source_location": "L7",
        "weight": 1.0,
        "_origin": "ast",
    }


def service_id(identifier):
    return make_id("symfony_service", identifier)


class GraphBuildTest(unittest.TestCase):
    def setUp(self):
        ast = {
            "nodes": [ast_node(CLASS_A), ast_node(CLASS_B), ast_node(INTERFACE_I)],
            "edges": [ast_edge(CLASS_A, INTERFACE_I, "implements"), ast_edge(CLASS_A, CLASS_B, "references")],
            "hyperedges": [],
        }
        self.container = extract_container(XML, Psr4(), SOURCE, frozenset())
        self.graph = build_from_json(assemble(ast, [self.container]), directed=False)

    def relation(self, source, target):
        self.assertTrue(self.graph.has_edge(source, target), f"no edge {source} -- {target}")
        return self.graph.edges[source, target]["relation"]

    def test_the_ast_implements_edge_survives(self):
        self.assertEqual("implements", self.relation(ast_class_id(CLASS_A), ast_class_id(INTERFACE_I)))

    def test_the_ast_references_edge_survives(self):
        self.assertEqual("references", self.relation(ast_class_id(CLASS_A), ast_class_id(CLASS_B)))

    def test_the_decoration_survives_between_the_two_service_nodes(self):
        self.assertEqual("decorates", self.relation(service_id(CLASS_A), service_id(f"{CLASS_A}.inner")))

    def test_the_interface_alias_survives_towards_the_service(self):
        self.assertEqual("aliases", self.relation(ast_class_id(INTERFACE_I), service_id(CLASS_A)))

    def test_each_service_is_an_instance_of_its_class(self):
        self.assertEqual("instance_of", self.relation(service_id(CLASS_A), ast_class_id(CLASS_A)))
        self.assertEqual("instance_of", self.relation(service_id(f"{CLASS_A}.inner"), ast_class_id(CLASS_B)))

    def test_every_extracted_symfony_edge_survives_the_build(self):
        for edge in self.container["edges"]:
            self.assertEqual(edge["relation"], self.relation(edge["source"], edge["target"]))

    def test_no_symfony_edge_joins_two_ast_classes_that_share_an_ast_edge(self):
        classes = {ast_class_id(CLASS_A), ast_class_id(CLASS_B), ast_class_id(INTERFACE_I)}
        ast_pairs = {frozenset((ast_class_id(CLASS_A), ast_class_id(INTERFACE_I))), frozenset((ast_class_id(CLASS_A), ast_class_id(CLASS_B)))}
        joined = [
            edge for edge in self.container["edges"]
            if edge["source"] in classes and edge["target"] in classes and frozenset((edge["source"], edge["target"])) in ast_pairs
        ]
        self.assertEqual([], joined)


DEPTRAC = """
deptrac:
  layers:
    - name: Domain
    - name: Infrastructure
  ruleset:
    Domain:
      - Infrastructure
    Infrastructure:
      - Domain
"""


class DeptracGraphBuildTest(unittest.TestCase):
    def test_a_mutual_rule_survives_the_build_as_one_mutual_edge(self):
        rules = extract_deptrac("deptrac-model.yaml", DEPTRAC, {}, Psr4())
        graph = build_from_json(assemble({"nodes": [], "edges": [], "hyperedges": []}, [rules]), directed=False)
        by_label = {data["label"]: node_id for node_id, data in graph.nodes(data=True)}
        domain = by_label["model :: Domain layer"]
        infrastructure = by_label["model :: Infrastructure layer"]
        self.assertTrue(graph.has_edge(domain, infrastructure))
        self.assertEqual("may_depend_on", graph.edges[domain, infrastructure]["relation"])
        self.assertIs(True, graph.edges[domain, infrastructure]["mutual"])


if __name__ == "__main__":
    unittest.main()
