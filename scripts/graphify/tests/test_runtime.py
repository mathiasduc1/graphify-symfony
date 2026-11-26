import unittest
from pathlib import Path

from codegraph.runtime import AppRuntime, RuntimeFailure, subprocess_runner

TABLE = """
  DomainModel                                          Token Type
  App\\Model\\Domain\\Model                             class-like

  DomainShared                                         Token Type
"""
DOCKER = ["docker", "compose", "exec", "-T", "php"]
MOUNT = {"container": "app_php", "path": "/srv/app"}


class RecordingRunner:
    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, argv, cwd):
        self.calls.append((argv, cwd))
        for key, answer in self.answers.items():
            if key in argv:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return ""


class AppRuntimeTest(unittest.TestCase):
    def test_local_prefix_runs_in_app_dir(self):
        runner = RecordingRunner({"debug:router": "{}"})
        AppRuntime(runner, [], Path("/repo/app"), None).router_json()
        self.assertEqual((["php", "bin/console", "debug:router", "--format=json", "--env=dev"], Path("/repo/app")), runner.calls[0])

    def test_docker_prefix_is_prepended(self):
        runner = RecordingRunner()
        AppRuntime(runner, DOCKER, Path("/repo"), None).warm_cache()
        self.assertEqual(DOCKER + ["php", "bin/console", "cache:warmup", "--env=dev"], runner.calls[0][0])

    def test_no_mount_check_without_docker_mount(self):
        runner = RecordingRunner()
        AppRuntime(runner, DOCKER, Path("/repo"), None).ensure_ready(Path("/repo"))
        self.assertEqual([], runner.calls)

    def test_membership_is_read_in_one_call_per_config(self):
        runner = RecordingRunner({"debug:layer": TABLE})
        membership = AppRuntime(runner, DOCKER, Path("/repo"), None).deptrac_membership(
            "deptrac-model.yaml", ["DomainModel", "DomainShared", "DomainMissing"], ["vendor/bin/deptrac"])
        self.assertEqual({"DomainModel": ["App\\Model\\Domain\\Model"], "DomainShared": [], "DomainMissing": []}, membership)
        self.assertEqual([DOCKER + ["vendor/bin/deptrac", "debug:layer", "--config-file=deptrac-model.yaml"]], [argv for argv, _ in runner.calls])

    def test_a_stopped_container_is_reported(self):
        runner = RecordingRunner({"{{.State.Running}}": "false"})
        with self.assertRaisesRegex(RuntimeFailure, "container app_php is not running"):
            AppRuntime(runner, DOCKER, Path("/repo"), MOUNT).ensure_ready(Path("/repo"))

    def test_a_container_mounting_the_expected_checkout_is_accepted(self):
        runner = RecordingRunner({"{{.State.Running}}": "true\n", "-f": "/repo\n"})
        AppRuntime(runner, DOCKER, Path("/repo"), MOUNT).ensure_ready(Path("/repo"))
        self.assertEqual(["docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/srv/app"}}{{.Source}}{{end}}{{end}}', "app_php"], runner.calls[1][0])

    def test_a_container_mounting_another_checkout_is_refused(self):
        runner = RecordingRunner({"{{.State.Running}}": "true\n", "-f": "/elsewhere\n"})
        with self.assertRaisesRegex(RuntimeFailure, "mounts /elsewhere on /srv/app, expected /repo: start the stack from the primary checkout"):
            AppRuntime(runner, DOCKER, Path("/repo"), MOUNT).ensure_ready(Path("/repo"))

    def test_a_container_mounting_nothing_on_the_app_dir_is_refused(self):
        runner = RecordingRunner({"{{.State.Running}}": "true\n", "-f": "\n"})
        with self.assertRaisesRegex(RuntimeFailure, "^container app_php mounts nothing on /srv/app$"):
            AppRuntime(runner, DOCKER, Path("/repo"), MOUNT).ensure_ready(Path("/repo"))

    def test_failing_command_reports_stderr(self):
        with self.assertRaises(RuntimeFailure) as raised:
            subprocess_runner(["sh", "-c", "echo database unreachable >&2; exit 3"], Path.cwd())
        self.assertIn("sh -c", str(raised.exception))
        self.assertIn("database unreachable", str(raised.exception))

    def test_a_missing_command_is_reported(self):
        with self.assertRaisesRegex(RuntimeFailure, "command not found: no-such-binary"):
            subprocess_runner(["no-such-binary"], Path.cwd())


if __name__ == "__main__":
    unittest.main()
