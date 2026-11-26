import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from unittest import mock

from codegraph import GRAPHIFY_VERSION
from codegraph.__main__ import ensure_same_compile, ensure_unchanged, main
from codegraph.publish import rebuild_lock
from codegraph.config import load_spec
from codegraph.runtime import RuntimeFailure

TOOL_DIR = Path(__file__).resolve().parents[1]
BLOCKING = (
    "import sys\n"
    "from unittest import mock\n"
    "sys.modules.update({name: None for name in sys.argv[1].split(',')})\n"
    "from codegraph import GRAPHIFY_VERSION\n"
    "from codegraph.__main__ import main\n"
    "with mock.patch('codegraph.__main__.version', return_value=GRAPHIFY_VERSION):\n"
    "    sys.exit(main(sys.argv[2:]))\n"
)


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.email=t@e", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        self.spec = Path(self.directory.name, "spec", "graph.spec.json")
        self.spec.parent.mkdir()
        self.spec.write_text(json.dumps({"branch": "main", "ast": [{"path": "src", "suffixes": [".php"]}]}))

    def tearDown(self):
        self.directory.cleanup()

    def env(self):
        return {"PYTHONPATH": str(TOOL_DIR), "PATH": "/usr/bin:/bin", "CODE_GRAPH_SPEC": str(self.spec)}

    def status(self):
        return subprocess.run([sys.executable, "-m", "codegraph", "status"], cwd=self.root, capture_output=True, text=True, env=self.env())

    def blocking(self, modules, command):
        return subprocess.run([sys.executable, "-c", BLOCKING, ",".join(modules), command], cwd=self.root, capture_output=True, text=True, env=self.env())

    def without_third_party(self, command):
        return self.blocking(("graphify", "yaml"), command)

    def test_the_status_works_when_graphify_and_yaml_cannot_be_imported(self):
        completed = self.without_third_party("status")
        self.assertEqual(3, completed.returncode, completed.stderr)
        self.assertIn("absent", completed.stdout)
        self.assertEqual("", completed.stderr)

    def test_a_rebuild_without_graphify_or_yaml_is_a_refusal(self):
        completed = self.without_third_party("rebuild")
        self.assertEqual(1, completed.returncode, completed.stderr)
        self.assertTrue(completed.stderr.startswith("refused: "), completed.stderr)
        self.assertIn("code-graph install", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)

    def test_a_rebuild_without_yaml_only_is_a_refusal(self):
        completed = self.blocking(("yaml",), "rebuild")
        self.assertEqual(1, completed.returncode, completed.stderr)
        self.assertTrue(completed.stderr.startswith("refused: "), completed.stderr)
        self.assertIn("yaml", completed.stderr)
        self.assertIn("code-graph install", completed.stderr)

    def test_a_broken_import_of_the_tool_itself_is_not_reported_as_an_install_problem(self):
        completed = self.blocking(("codegraph.symfony_routes",), "rebuild")
        self.assertIn("Traceback", completed.stderr)
        self.assertIn("codegraph.symfony_routes", completed.stderr)
        self.assertNotIn("code-graph install", completed.stderr)

    def test_without_graph_the_status_is_absent(self):
        completed = self.status()
        self.assertEqual(3, completed.returncode)
        self.assertIn("absent", completed.stdout)

    def test_with_a_graph_the_status_shows_the_gap_to_the_branch(self):
        head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        out = self.root / "graphify-out"
        out.mkdir()
        (out / "graph.json").write_text("{}")
        (out / "code-graph.status.json").write_text(json.dumps({"built_at_commit": head, "built_at": "2026-10-01T10:00:00+00:00", "graphify_version": "0.9.61", "ast_files": 1, "symfony_edges": 2}))
        completed = self.status()
        self.assertEqual(0, completed.returncode)
        self.assertIn(head[:10], completed.stdout)
        self.assertIn("0 commit(s) behind main", completed.stdout)
        self.assertIn("symfony relations extracted: 2", completed.stdout)

    def test_a_graph_built_at_an_unknown_commit_is_still_reported(self):
        unknown = "deadbeef" * 5
        out = self.root / "graphify-out"
        out.mkdir()
        (out / "graph.json").write_text("{}")
        (out / "code-graph.status.json").write_text(json.dumps({"built_at_commit": unknown, "built_at": "2026-10-01T10:00:00+00:00", "graphify_version": "0.9.61", "ast_files": 1, "symfony_edges": 2}))
        completed = self.status()
        self.assertEqual(0, completed.returncode)
        self.assertIn(f"graph: present, built at {unknown[:10]} (commit not in this repository)", completed.stdout)
        self.assertIn("symfony relations extracted: 2", completed.stdout)


class UnchangedCheckoutTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        (self.root / "file.txt").write_text("a")
        self.git("add", "file.txt")
        self.commit("init")
        self.head = self.git("rev-parse", "HEAD")

    def tearDown(self):
        self.directory.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git("-c", "user.email=t@e", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", message)

    def test_an_unchanged_checkout_passes(self):
        ensure_unchanged(self.root, "main", ["src"], self.head)

    def test_a_new_commit_during_the_rebuild_is_refused(self):
        self.commit("moved")
        with self.assertRaisesRegex(RuntimeFailure, "^the primary checkout changed during the rebuild: rerun it$"):
            ensure_unchanged(self.root, "main", ["src"], self.head)

    def test_a_tracked_change_during_the_rebuild_is_refused_with_its_cause(self):
        (self.root / "file.txt").write_text("b")
        with self.assertRaisesRegex(RuntimeFailure, r"^the primary checkout changed during the rebuild: tracked changes in the primary checkout:\n  M file.txt; rerun it$"):
            ensure_unchanged(self.root, "main", ["src"], self.head)

    def test_a_branch_switch_during_the_rebuild_is_refused_with_its_cause(self):
        self.git("checkout", "-q", "-b", "other")
        with self.assertRaisesRegex(RuntimeFailure, "^the primary checkout changed during the rebuild: branch 'other', expected 'main'; rerun it$"):
            ensure_unchanged(self.root, "main", ["src"], self.head)


class SameCompileTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.container_xml = Path(self.directory.name, "container.xml")
        self.compiler_log = Path(self.directory.name, "compiler.log")
        self.container_xml.write_text("<container/>")
        self.compiler_log.write_text("")

    def tearDown(self):
        self.directory.cleanup()

    def shift_log(self, seconds):
        modified = self.container_xml.stat().st_mtime + seconds
        os.utime(self.compiler_log, (modified, modified))

    def test_a_log_written_within_two_minutes_of_the_container_is_accepted(self):
        self.shift_log(-120)
        ensure_same_compile(self.container_xml, self.compiler_log)

    def test_a_missing_compiler_log_is_refused(self):
        self.compiler_log.unlink()
        with self.assertRaisesRegex(RuntimeFailure, f"^compiler log not found at {self.compiler_log}: warm the dev cache again$"):
            ensure_same_compile(self.container_xml, self.compiler_log)

    def test_a_compiler_log_from_another_compile_is_refused(self):
        self.shift_log(121)
        with self.assertRaisesRegex(RuntimeFailure, "^compiler log and compiled container are not from the same compile: warm the dev cache again$"):
            ensure_same_compile(self.container_xml, self.compiler_log)


SPEC = load_spec(TOOL_DIR / "graph.spec.example.json")


class RebuildRefusalTest(unittest.TestCase):
    def rebuild(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            code = main(["rebuild"])
        return code, errors.getvalue()

    def test_a_missing_graphify_package_is_a_refusal(self):
        with mock.patch("codegraph.__main__.version", side_effect=PackageNotFoundError("graphifyy")):
            code, errors = self.rebuild()
        self.assertEqual(1, code)
        self.assertTrue(errors.startswith("refused: "))
        self.assertIn("graphifyy", errors)
        self.assertIn("code-graph install", errors)

    def test_a_missing_command_is_a_refusal_that_names_it(self):
        missing = FileNotFoundError(2, "No such file or directory", "docker")
        with mock.patch("codegraph.__main__.version", return_value=GRAPHIFY_VERSION), mock.patch("codegraph.__main__.load_spec", side_effect=missing):
            code, errors = self.rebuild()
        self.assertEqual(1, code)
        self.assertTrue(errors.startswith("refused: "))
        self.assertIn("docker", errors)

    def test_a_rebuild_while_another_one_holds_the_lock_is_a_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                mock.patch("codegraph.__main__.version", return_value=GRAPHIFY_VERSION),
                mock.patch("codegraph.__main__.ensure_rebuildable", return_value="abc123"),
                mock.patch("codegraph.__main__.primary_root", return_value=root),
                mock.patch("codegraph.__main__.load_spec", return_value=SPEC),
                mock.patch("codegraph.__main__.AppRuntime") as runtime,
                rebuild_lock(root / "graphify-out"),
            ):
                code, errors = self.rebuild()
        self.assertEqual(1, code)
        self.assertEqual("refused: another rebuild is running on this checkout: wait for it to finish\n", errors)
        runtime.assert_not_called()


class ArgumentTest(unittest.TestCase):
    def main(self, argv):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), mock.patch("codegraph.__main__.rebuild", return_value=0) as rebuild, mock.patch("codegraph.__main__.status", return_value=0) as status:
            code = main(argv)
        return code, errors.getvalue(), rebuild, status

    def test_a_misspelled_rebuild_option_is_a_usage_error(self):
        code, errors, rebuild, _ = self.main(["rebuild", "--froce"])
        self.assertEqual(64, code)
        self.assertIn("usage:", errors)
        rebuild.assert_not_called()

    def test_a_rebuild_with_an_extra_argument_is_a_usage_error(self):
        code, _, rebuild, _ = self.main(["rebuild", "--force", "--force"])
        self.assertEqual(64, code)
        rebuild.assert_not_called()

    def test_a_status_with_an_argument_is_a_usage_error(self):
        code, _, _, status = self.main(["status", "--force"])
        self.assertEqual(64, code)
        status.assert_not_called()

    def test_the_force_option_reaches_the_rebuild(self):
        code, _, rebuild, _ = self.main(["rebuild", "--force"])
        self.assertEqual(0, code)
        rebuild.assert_called_once_with(Path.cwd(), True)

    def test_a_plain_rebuild_does_not_force(self):
        code, _, rebuild, _ = self.main(["rebuild"])
        self.assertEqual(0, code)
        rebuild.assert_called_once_with(Path.cwd(), False)


class MissingSpecTest(unittest.TestCase):
    def test_a_rebuild_without_spec_explains_the_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            errors = io.StringIO()
            with (
                contextlib.redirect_stderr(errors),
                mock.patch("codegraph.__main__.version", return_value=GRAPHIFY_VERSION),
                mock.patch.dict(os.environ, {"CODE_GRAPH_SPEC": str(Path(directory, "graph.spec.json"))}),
            ):
                code = main(["rebuild"])
        self.assertEqual(1, code)
        self.assertIn("graph.spec.example.json", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
