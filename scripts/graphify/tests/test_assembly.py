import unittest

from codegraph.assembly import assemble


class AssemblyTest(unittest.TestCase):
    def test_a_dangling_target_becomes_an_external_node_and_an_ast_node_is_not_duplicated(self):
        ast = {"nodes": [{"id": "a", "label": "A"}], "edges": [], "hyperedges": []}
        fragments = [{
            "nodes": [{"id": "a", "label": "overridden"}, {"id": "t", "label": "Transport"}],
            "edges": [
                {"source": "a", "target": "symfony_component_x", "relation": "injects"},
                {"source": "a", "target": "t", "relation": "routes_to"},
            ],
        }]
        extraction = assemble(ast, fragments)
        labels = {n["id"]: n["label"] for n in extraction["nodes"]}
        self.assertEqual("A", labels["a"])
        self.assertIn("t", labels)
        self.assertIn("symfony_component_x", labels)
        self.assertEqual(2, len(extraction["edges"]))
        self.assertEqual(0, extraction["input_tokens"])


if __name__ == "__main__":
    unittest.main()
