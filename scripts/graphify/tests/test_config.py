import json
import tempfile
import unittest
from pathlib import Path

from codegraph.config import SpecError, load_spec

EXAMPLE = Path(__file__).resolve().parents[1] / "graph.spec.example.json"


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "graph.spec.json"

    def tearDown(self):
        self.directory.cleanup()

    def write(self, spec: dict) -> Path:
        self.path.write_text(json.dumps(spec))
        return self.path

    def test_example_spec_defaults(self):
        spec = load_spec(EXAMPLE)
        self.assertEqual("main", spec.branch)
        self.assertEqual(".", spec.app_dir)
        self.assertEqual([], spec.exec_prefix)
        self.assertIsNone(spec.docker_mount)
        self.assertIsNone(spec.deptrac)
        self.assertEqual("composer.json", spec.composer)
        self.assertEqual("composer.lock", spec.composer_lock)
        self.assertEqual("var/cache/dev/App_KernelDevDebugContainer.xml", spec.container_xml)
        self.assertEqual("var/cache/dev/App_KernelDevDebugContainerCompiler.log", spec.compiler_log)
        self.assertEqual("config/routes.yaml", spec.routes_source)
        self.assertEqual(["src", "config", ".env.local"], spec.guarded_paths)

    def test_app_in_subdirectory(self):
        spec = load_spec(self.write({
            "branch": "develop",
            "ast": [{"path": "app/src", "suffixes": [".php"]}, {"path": "lib/src", "suffixes": [".php"]}],
            "symfony": {"app_dir": "app", "exec": ["docker", "compose", "exec", "-T", "php"],
                        "docker_mount": {"container": "app_php", "path": "/srv/app"}},
            "deptrac": {"command": ["vendor/bin/deptrac"], "configs": [{"path": "app", "suffixes": [".yaml"], "glob": "deptrac-*.yaml"}]},
        }))
        self.assertEqual("app/var/cache/dev/App_KernelDevDebugContainer.xml", spec.container_xml)
        self.assertEqual("app/composer.json", spec.composer)
        self.assertEqual(["docker", "compose", "exec", "-T", "php"], spec.exec_prefix)
        self.assertEqual({"container": "app_php", "path": "/srv/app"}, spec.docker_mount)
        self.assertEqual(["vendor/bin/deptrac"], spec.deptrac["command"])
        self.assertEqual(["app/src", "lib/src", "app/config", "app/.env.local"], spec.guarded_paths)

    def test_kernel_container_is_configurable(self):
        spec = load_spec(self.write({"branch": "main", "ast": [{"path": "src", "suffixes": [".php"]}],
                                     "symfony": {"kernel_container": "Acme_KernelDevDebugContainer"}}))
        self.assertEqual("var/cache/dev/Acme_KernelDevDebugContainer.xml", spec.container_xml)

    def test_cache_dir_is_configurable(self):
        spec = load_spec(self.write({"branch": "main", "ast": [{"path": "app/src", "suffixes": [".php"]}],
                                     "symfony": {"app_dir": "app", "cache_dir": "var/build/dev"}}))
        self.assertEqual("app/var/build/dev/App_KernelDevDebugContainer.xml", spec.container_xml)
        self.assertEqual("app/var/build/dev/App_KernelDevDebugContainerCompiler.log", spec.compiler_log)

    def test_missing_spec_explains_the_copy(self):
        with self.assertRaises(SpecError) as raised:
            load_spec(self.path)
        self.assertIn("graph.spec.example.json", str(raised.exception))

    def test_missing_branch_is_refused(self):
        with self.assertRaises(SpecError) as raised:
            load_spec(self.write({"ast": [{"path": "src", "suffixes": [".php"]}]}))
        self.assertIn("branch", str(raised.exception))

    def test_empty_ast_is_refused(self):
        with self.assertRaises(SpecError) as raised:
            load_spec(self.write({"branch": "main", "ast": []}))
        self.assertIn("ast", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
