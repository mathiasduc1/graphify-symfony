import subprocess
from pathlib import Path


class RuntimeFailure(RuntimeError):
    pass


def subprocess_runner(argv: list[str], cwd: Path) -> str:
    try:
        completed = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True)
    except FileNotFoundError as missing:
        raise RuntimeFailure(f"command not found: {argv[0]}") from missing
    if completed.returncode != 0:
        raise RuntimeFailure(f"{' '.join(argv)}\n{completed.stderr.strip()}")
    return completed.stdout


class AppRuntime:
    def __init__(self, runner, exec_prefix: list[str], app_dir: Path, docker_mount: dict | None):
        self._runner = runner
        self._exec_prefix = list(exec_prefix)
        self._app_dir = app_dir
        self._docker_mount = docker_mount

    def _exec(self, *args: str) -> str:
        return self._runner([*self._exec_prefix, *args], self._app_dir)

    def _docker(self, *args: str) -> str:
        return self._runner(["docker", *args], self._app_dir)

    def ensure_ready(self, expected_app_dir: Path) -> None:
        if self._docker_mount is None:
            return
        container, path = self._docker_mount["container"], self._docker_mount["path"]
        if self._docker("inspect", "-f", "{{.State.Running}}", container).strip() != "true":
            raise RuntimeFailure(f"container {container} is not running")
        template = '{{range .Mounts}}{{if eq .Destination "' + path + '"}}{{.Source}}{{end}}{{end}}'
        source = self._docker("inspect", "-f", template, container).strip()
        if not source:
            raise RuntimeFailure(f"container {container} mounts nothing on {path}")
        if Path(source).resolve() != expected_app_dir.resolve():
            raise RuntimeFailure(f"container {container} mounts {source} on {path}, expected {expected_app_dir}: start the stack from the primary checkout")

    def warm_cache(self) -> None:
        self._exec("php", "bin/console", "cache:warmup", "--env=dev")

    def router_json(self) -> str:
        return self._exec("php", "bin/console", "debug:router", "--format=json", "--env=dev")

    def deptrac_membership(self, config: str, layers: list[str], command: list[str]) -> dict[str, list[str]]:
        from codegraph.deptrac import parse_layer_table

        parsed = parse_layer_table(self._exec(*command, "debug:layer", f"--config-file={config}"))
        return {layer: parsed.get(layer, []) for layer in layers}
