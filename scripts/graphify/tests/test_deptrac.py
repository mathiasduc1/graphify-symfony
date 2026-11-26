import unittest

from graphify.ids import make_id

from codegraph.deptrac import extract_deptrac, layer_names, parse_layer_table


class FakePsr4:
    def is_project_class(self, fqcn):
        return fqcn.startswith("App\\")

    def class_node_id(self, fqcn):
        return make_id(fqcn)


CONFIG = """
deptrac:
  paths:
    - ./src/Model
  layers:
    - name: DomainModel
      collectors:
        - type: classLike
          value: ^App\\\\Model\\\\Domain\\\\
    - name: DomainShared
      collectors:
        - type: classLike
          value: ^App\\\\Shared\\\\Domain\\\\
  ruleset:
    DomainModel:
      - DomainShared
      - +Vendor
    DomainShared: ~
"""

TABLE = """
 ---------------------------------------------------- ------------
  DomainModel                                          Token Type
 ---------------------------------------------------- ------------
  /src/Model/Domain/Model.php                          file
  App\\Model\\Domain\\Model                             class-like
 ---------------------------------------------------- ------------
"""


class DeptracTest(unittest.TestCase):
    def test_layer_names_follow_the_config_order(self):
        self.assertEqual(["DomainModel", "DomainShared"], layer_names(CONFIG))

    def test_only_class_like_tokens_are_kept(self):
        self.assertEqual({"DomainModel": ["App\\Model\\Domain\\Model"]}, parse_layer_table(TABLE))

    def test_a_config_gives_layers_membership_and_allowed_dependencies(self):
        membership = {"DomainModel": ["App\\Model\\Domain\\Model"], "DomainShared": []}
        fragment = extract_deptrac("deptrac-model.yaml", CONFIG, membership, FakePsr4())
        model_layer = make_id("deptrac", "model", "DomainModel")
        shared_layer = make_id("deptrac", "model", "DomainShared")
        relations = {(e["source"], e["relation"], e["target"]) for e in fragment["edges"]}
        self.assertIn((make_id("App\\Model\\Domain\\Model"), "in_layer", model_layer), relations)
        self.assertIn((model_layer, "may_depend_on", shared_layer), relations)
        self.assertIn((model_layer, "may_depend_on", make_id("deptrac", "model", "Vendor")), relations)
        labels = {n["id"]: n["label"] for n in fragment["nodes"]}
        self.assertEqual("model :: DomainModel layer", labels[model_layer])

    def test_an_undeclared_ruleset_layer_is_a_labelled_node_from_its_config(self):
        fragment = extract_deptrac("deptrac-model.yaml", CONFIG, {}, FakePsr4())
        undeclared = next(n for n in fragment["nodes"] if n["id"] == make_id("deptrac", "model", "Vendor"))
        self.assertEqual("model :: Vendor layer (undeclared)", undeclared["label"])
        self.assertEqual("deptrac-model.yaml", undeclared["source_file"])

    def test_each_declared_or_undeclared_layer_is_one_node(self):
        fragment = extract_deptrac("deptrac-model.yaml", CONFIG, {}, FakePsr4())
        self.assertEqual(
            [make_id("deptrac", "model", name) for name in ("DomainModel", "DomainShared", "Vendor")],
            [n["id"] for n in fragment["nodes"]],
        )

    def test_an_undeclared_ruleset_source_layer_is_a_labelled_node(self):
        config = CONFIG.replace("    DomainShared: ~", "    Legacy:\n      - DomainShared")
        fragment = extract_deptrac("deptrac-model.yaml", config, {}, FakePsr4())
        labels = {n["id"]: n["label"] for n in fragment["nodes"]}
        self.assertEqual("model :: Legacy layer (undeclared)", labels[make_id("deptrac", "model", "Legacy")])

    def test_two_layers_allowed_to_depend_on_each_other_share_one_mutual_edge(self):
        config = CONFIG.replace("    DomainShared: ~", "    DomainShared:\n      - DomainModel")
        fragment = extract_deptrac("deptrac-model.yaml", config, {}, FakePsr4())
        model_layer = make_id("deptrac", "model", "DomainModel")
        shared_layer = make_id("deptrac", "model", "DomainShared")
        between = [e for e in fragment["edges"] if {e["source"], e["target"]} == {model_layer, shared_layer}]
        self.assertEqual(1, len(between))
        self.assertEqual("may_depend_on", between[0]["relation"])
        self.assertIs(True, between[0]["mutual"])

    def test_a_one_directional_rule_is_not_mutual(self):
        fragment = extract_deptrac("deptrac-model.yaml", CONFIG, {}, FakePsr4())
        rules = [e for e in fragment["edges"] if e["relation"] == "may_depend_on"]
        self.assertEqual(2, len(rules))
        self.assertFalse(any("mutual" in e for e in rules))

    def test_a_vendor_class_in_a_layer_gets_a_node_labelled_by_its_class_name(self):
        membership = {"DomainModel": ["App\\Model\\Domain\\Model", "Vendor\\Lib\\Thing"]}
        fragment = extract_deptrac("deptrac-model.yaml", CONFIG, membership, FakePsr4())
        labels = {n["id"]: n["label"] for n in fragment["nodes"]}
        self.assertEqual("Vendor\\Lib\\Thing", labels[make_id("Vendor\\Lib\\Thing")])
        self.assertNotIn(make_id("App\\Model\\Domain\\Model"), labels)

    def test_single_deptrac_file_label(self):
        fragment = extract_deptrac("deptrac.yaml", CONFIG, {}, FakePsr4())
        labels = {n["id"]: n["label"] for n in fragment["nodes"]}
        self.assertEqual("DomainModel layer", labels[make_id("deptrac", "DomainModel")])
        self.assertEqual("Vendor layer (undeclared)", labels[make_id("deptrac", "Vendor")])


if __name__ == "__main__":
    unittest.main()
