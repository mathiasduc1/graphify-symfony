import json
import tempfile
import unittest
from pathlib import Path

from graphify.ids import make_id

from codegraph.psr4 import Psr4Map


class Psr4MapTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "app").mkdir()
        (root / "app" / "composer.json").write_text(json.dumps({
            "autoload": {"psr-4": {"App\\": "src/", "Common\\": "../common/src/"}},
            "autoload-dev": {"psr-4": {"App\\Tests\\": "tests/"}},
        }))
        known = {"app/src/Registration/RegisterUseCase.php", "common/src/Text/Slugger.php"}
        self.map = Psr4Map.from_composer(root, "app/composer.json", known)

    def tearDown(self):
        self.directory.cleanup()

    def test_a_project_class_gets_the_ast_node_id(self):
        expected = make_id("app/src/Registration/RegisterUseCase", "RegisterUseCase")
        self.assertEqual(expected, self.map.class_node_id("App\\Registration\\RegisterUseCase"))

    def test_a_prefix_pointing_outside_the_app_is_normalised(self):
        expected = make_id("common/src/Text/Slugger", "Slugger")
        self.assertEqual(expected, self.map.class_node_id("\\Common\\Text\\Slugger"))

    def test_a_class_outside_the_corpus_gets_the_external_node_id(self):
        self.assertEqual(
            "symfony_contracts_translation_translatorinterface",
            self.map.class_node_id("Symfony\\Contracts\\Translation\\TranslatorInterface"),
        )
        self.assertFalse(self.map.is_project_class("Symfony\\Contracts\\Translation\\TranslatorInterface"))

    def test_a_project_method_gets_the_ast_method_id(self):
        expected = make_id("app/src/Registration/RegisterUseCase", "RegisterUseCase", "execute")
        self.assertEqual(expected, self.map.method_node_id("App\\Registration\\RegisterUseCase", "execute"))

    def test_a_namespace_mapped_to_several_directories(self):
        root = Path(self.directory.name)
        (root / "composer.json").write_text(json.dumps({"autoload": {"psr-4": {"App\\": ["src/", "lib/"]}}}))
        several = Psr4Map.from_composer(root, "composer.json", {"lib/Mailer.php"})
        self.assertTrue(several.is_project_class("App\\Mailer"))

    def test_autoload_dev_namespace_is_external(self):
        self.assertFalse(self.map.is_project_class("App\\Tests\\RegisterUseCaseTest"))


if __name__ == "__main__":
    unittest.main()
