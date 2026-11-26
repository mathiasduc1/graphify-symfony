import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codegraph import GRAPHIFY_VERSION
from codegraph.__main__ import main

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class FakeRuntime:
    """Stands for the application: the compile already happened, routes come from the fixture."""

    def __init__(self, runner, exec_prefix, app_dir, docker_mount):
        self.app_dir = app_dir

    def ensure_ready(self, expected_app_dir):
        pass

    def warm_cache(self):
        pass

    def router_json(self):
        return (FIXTURES / "symfony81" / "router.json").read_text(encoding="utf-8")

    def deptrac_membership(self, config, layers, command):
        raise AssertionError("deptrac is not configured")


class Completed:
    returncode = 0


REAL_RUN = subprocess.run


def skip_html_export(argv, *args, **kwargs):
    """The HTML export is graphify's own and slow: the rebuild under test stops at the published graph."""
    if "export" in argv and "html" in argv:
        return Completed()
    return REAL_RUN(argv, *args, **kwargs)


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@e", "-c", "user.name=T", *args], check=True, capture_output=True)


class RebuildTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name, "app").resolve()
        self.output = Path(self.directory.name, "out").resolve()
        shutil.copytree(FIXTURES / "app" / "src", self.root / "src")
        shutil.copytree(FIXTURES / "app-8.1-overlay" / "src", self.root / "src", dirs_exist_ok=True)
        (self.root / "config").mkdir()
        (self.root / "config" / "routes.yaml").write_text("# fixture\n")
        (self.root / "composer.json").write_text(json.dumps({"autoload": {"psr-4": {"App\\": "src/"}}}))
        self.lock("v8.1.12")
        (self.root / ".gitignore").write_text("var/\n")
        cache = self.root / "var" / "cache" / "dev"
        cache.mkdir(parents=True)
        shutil.copyfile(FIXTURES / "symfony81" / "container.xml", cache / "App_KernelDevDebugContainer.xml")
        shutil.copyfile(FIXTURES / "symfony81" / "compiler.log", cache / "App_KernelDevDebugContainerCompiler.log")
        git(self.root.parent, "init", "-q", "-b", "main", str(self.root))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fixture app")
        self.spec = Path(self.directory.name, "graph.spec.json")
        self.spec.write_text(json.dumps({"branch": "main", "ast": [{"path": "src", "suffixes": [".php"]}], "deptrac": None}))

    def tearDown(self):
        self.directory.cleanup()

    def lock(self, version):
        (self.root / "composer.lock").write_text(json.dumps({"packages": [{"name": "symfony/dependency-injection", "version": version}]}))

    def rebuild(self):
        errors = io.StringIO()
        environment = {"CODE_GRAPH_SPEC": str(self.spec), "CODE_GRAPH_OUT": str(self.output)}
        with (
            contextlib.redirect_stderr(errors),
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.dict(os.environ, environment),
            mock.patch("codegraph.__main__.version", return_value=GRAPHIFY_VERSION),
            mock.patch("codegraph.__main__.AppRuntime", FakeRuntime),
            mock.patch("subprocess.run", side_effect=skip_html_export),
            mock.patch("os.getcwd", return_value=str(self.root)),
        ):
            code = main(["rebuild"])
        return code, errors.getvalue()

    def published(self):
        return json.loads((self.output / "graph.json").read_text(encoding="utf-8"))

    def test_rebuild_without_deptrac(self):
        code, errors = self.rebuild()
        self.assertEqual(0, code, errors)
        self.assertEqual("", errors)
        graph = self.published()
        labels = {node["label"] for node in graph["nodes"]}
        self.assertIn("stack registration_register_use_case", labels)
        relations = {link["relation"] for link in graph["links"]}
        self.assertIn("includes_stack", relations)
        self.assertIn("serves", relations)
        self.assertNotIn("in_layer", relations)
        self.assertTrue((self.output / "code-graph.status.json").exists())

    def test_unverified_version_warns_and_publishes(self):
        self.lock("v8.2.0")
        git(self.root, "commit", "-q", "-am", "newer symfony")
        code, errors = self.rebuild()
        self.assertEqual(0, code, errors)
        self.assertIn("warning: symfony/dependency-injection v8.2.0 (8.2) is not verified", errors)
        self.assertTrue((self.output / "graph.json").exists())

    def test_missing_container_names_the_setting(self):
        (self.root / "var" / "cache" / "dev" / "App_KernelDevDebugContainer.xml").unlink()
        code, errors = self.rebuild()
        self.assertEqual(1, code)
        for cause in ("kernel_container", "cache_dir", "APP_DEBUG"):
            self.assertIn(cause, errors)


if __name__ == "__main__":
    unittest.main()
