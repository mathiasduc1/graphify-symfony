import json
import posixpath
from dataclasses import dataclass
from pathlib import Path

SPEC_PATH = Path(__file__).resolve().parents[1] / "graph.spec.json"
DEFAULT_KERNEL_CONTAINER = "App_KernelDevDebugContainer"
DEFAULT_CACHE_DIR = "var/cache/dev"


class SpecError(RuntimeError):
    pass


@dataclass(frozen=True)
class Spec:
    branch: str
    ast: list
    app_dir: str
    exec_prefix: list
    docker_mount: dict | None
    composer: str
    composer_lock: str
    container_xml: str
    compiler_log: str
    routes_source: str
    deptrac: dict | None
    guarded_paths: list


def _in_app(app_dir: str, relative: str) -> str:
    return posixpath.normpath(posixpath.join(app_dir, relative))


def load_spec(path: Path = SPEC_PATH) -> Spec:
    if not path.exists():
        raise SpecError(f"no configuration at {path}: copy graph.spec.example.json to graph.spec.json next to it and fill it in")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not raw.get("branch"):
        raise SpecError(f"{path.name}: 'branch' is required (the branch the graph maps)")
    if not raw.get("ast"):
        raise SpecError(f"{path.name}: 'ast' must list at least one path to extract")
    symfony = raw.get("symfony") or {}
    app_dir = posixpath.normpath(symfony.get("app_dir") or ".")
    kernel = symfony.get("kernel_container") or DEFAULT_KERNEL_CONTAINER
    cache = _in_app(app_dir, symfony.get("cache_dir") or DEFAULT_CACHE_DIR)
    guarded = []
    for candidate in [entry["path"] for entry in raw["ast"]] + [_in_app(app_dir, "config"), _in_app(app_dir, ".env.local")]:
        candidate = posixpath.normpath(candidate)
        if candidate != "." and candidate not in guarded:
            guarded.append(candidate)
    return Spec(
        branch=raw["branch"],
        ast=raw["ast"],
        app_dir=app_dir,
        exec_prefix=list(symfony.get("exec") or []),
        docker_mount=symfony.get("docker_mount"),
        composer=_in_app(app_dir, "composer.json"),
        composer_lock=_in_app(app_dir, "composer.lock"),
        container_xml=f"{cache}/{kernel}.xml",
        compiler_log=f"{cache}/{kernel}Compiler.log",
        routes_source=_in_app(app_dir, "config/routes.yaml"),
        deptrac=raw.get("deptrac"),
        guarded_paths=guarded,
    )
