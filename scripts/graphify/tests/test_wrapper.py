import os
import subprocess
import tempfile
import unittest
from pathlib import Path

WRAPPER = Path(__file__).resolve().parents[1] / "code-graph"


def run(args, cwd, env=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True, env=env)


class WrapperTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)

    def tearDown(self):
        self.directory.cleanup()

    def test_an_unknown_command_is_a_usage_error(self):
        completed = run(["unknown"], self.root)
        self.assertEqual(64, completed.returncode)

    def test_a_query_without_installed_tooling_says_how_to_install(self):
        completed = run(["query", "Anything"], self.root)
        self.assertEqual(2, completed.returncode)
        self.assertIn("code-graph install", completed.stderr)

    def test_a_query_without_graph_reports_its_absence(self):
        venv_python = self.root / "graphify-out" / ".venv" / "bin" / "python"
        venv_python.parent.mkdir(parents=True)
        venv_python.write_text("#!/bin/sh\nexit 0\n")
        venv_python.chmod(0o755)
        completed = run(["query", "Anything"], self.root)
        self.assertEqual(3, completed.returncode)
        self.assertIn("no graph", completed.stderr)

    def test_graphify_out_is_unset_before_any_python_call(self):
        seen = self.root / "seen"
        venv_python = self.root / "graphify-out" / ".venv" / "bin" / "python"
        venv_python.parent.mkdir(parents=True)
        venv_python.write_text(f'#!/bin/sh\necho "${{GRAPHIFY_OUT-unset}}" >> "{seen}"\n')
        venv_python.chmod(0o755)
        (self.root / "graphify-out" / "graph.json").write_text("{}")
        environment = {**os.environ, "GRAPHIFY_OUT": str(self.root / "elsewhere")}
        for command in (["status"], ["query", "Anything"]):
            run(command, self.root, environment)
        self.assertEqual(["unset", "unset"], seen.read_text().splitlines())

    def test_an_install_with_a_too_old_interpreter_asks_for_python_311(self):
        old_python = self.root / "old-python"
        old_python.write_text("#!/bin/sh\nexit 1\n")
        old_python.chmod(0o755)
        environment = {**os.environ, "CODE_GRAPH_PYTHON": str(old_python)}
        completed = run(["install"], self.root, environment)
        self.assertEqual(2, completed.returncode)
        self.assertIn("Python 3.11+", completed.stderr)
        self.assertFalse((self.root / "graphify-out" / ".venv").exists())

    def test_an_install_with_uv_replaces_an_existing_environment(self):
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir()
        calls = self.root / "uv-calls"
        fake_uv = fake_bin / "uv"
        fake_uv.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
        fake_uv.chmod(0o755)
        environment = {key: value for key, value in os.environ.items() if key != "CODE_GRAPH_PYTHON"}
        environment["PATH"] = f"{fake_bin}:{environment['PATH']}"
        completed = run(["install"], self.root, environment)
        self.assertEqual(0, completed.returncode, completed.stderr)
        venv_call = calls.read_text().splitlines()[0].split()
        self.assertEqual("venv", venv_call[0])
        self.assertIn("--clear", venv_call)

    def test_code_graph_out_moves_the_graph_and_the_environment(self):
        elsewhere = self.root / "elsewhere"
        venv_python = elsewhere / ".venv" / "bin" / "python"
        venv_python.parent.mkdir(parents=True)
        seen = self.root / "seen"
        venv_python.write_text(f'#!/bin/sh\necho "$@" >> "{seen}"\n')
        venv_python.chmod(0o755)
        (elsewhere / "graph.json").write_text("{}")
        environment = {**os.environ, "CODE_GRAPH_OUT": str(elsewhere)}
        completed = run(["query", "Anything"], self.root, environment)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn(f"--graph {elsewhere / 'graph.json'}", seen.read_text())

    def test_a_relative_code_graph_out_is_refused(self):
        completed = run(["status"], self.root, {**os.environ, "CODE_GRAPH_OUT": "relative/dir"})
        self.assertEqual(64, completed.returncode)
        self.assertIn("CODE_GRAPH_OUT must be an absolute path", completed.stderr)


if __name__ == "__main__":
    unittest.main()
