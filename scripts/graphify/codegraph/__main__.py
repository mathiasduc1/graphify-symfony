import os
import posixpath
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from codegraph import GRAPHIFY_VERSION
from codegraph.config import SPEC_PATH, SpecError, load_spec
from codegraph.corpus import resolve_files
from codegraph.publish import publish, read_status, rebuild_lock
from codegraph.repository import GuardError, RepositoryError, ensure_rebuildable, git, primary_root
from codegraph.runtime import AppRuntime, RuntimeFailure, subprocess_runner
from codegraph.versions import dependency_injection_version, version_warning

CHANGED_DURING_REBUILD = "the primary checkout changed during the rebuild"
SAME_COMPILE_SECONDS = 120
THIRD_PARTY = ("graphify", "yaml")


def spec_path() -> Path:
    override = os.environ.get("CODE_GRAPH_SPEC")
    return Path(override) if override else SPEC_PATH


def output_dir(root: Path) -> Path:
    override = os.environ.get("CODE_GRAPH_OUT")
    return Path(override) if override else root / "graphify-out"


def status(cwd: Path) -> int:
    root = primary_root(cwd)
    current = read_status(output_dir(root))
    if current is None:
        print("graph: absent")
        return 3
    built = current.get("built_at_commit")
    if not built:
        print("graph: present, built by an older tool (no status file): ask for a rebuild")
        return 0
    branch = load_spec(spec_path()).branch
    tip = git(root, "rev-parse", branch)
    try:
        behind = git(root, "rev-list", "--count", f"{built}..{tip}")
    except RepositoryError:
        print(f"graph: present, built at {built[:10]} (commit not in this repository)")
        print(f"{branch}: {tip[:10]}")
    else:
        print(f"graph: present, built at {built[:10]} on {current['built_at']}")
        print(f"{branch}: {tip[:10]}, {behind} commit(s) behind {branch}")
    print(f"ast files: {current['ast_files']}, symfony relations extracted: {current['symfony_edges']}")
    return 0


def ensure_unchanged(cwd: Path, branch: str, guarded_paths: list[str], head: str) -> None:
    try:
        current = ensure_rebuildable(cwd, branch, guarded_paths)
    except (GuardError, RepositoryError) as changed:
        raise RuntimeFailure(f"{CHANGED_DURING_REBUILD}: {changed}; rerun it") from changed
    if current != head:
        raise RuntimeFailure(f"{CHANGED_DURING_REBUILD}: rerun it")


def ensure_same_compile(container_xml: Path, compiler_log: Path) -> None:
    if not compiler_log.exists():
        raise RuntimeFailure(f"compiler log not found at {compiler_log}: warm the dev cache again")
    if abs(compiler_log.stat().st_mtime - container_xml.stat().st_mtime) > SAME_COMPILE_SECONDS:
        raise RuntimeFailure("compiler log and compiled container are not from the same compile: warm the dev cache again")


def rebuild(cwd: Path, force: bool) -> int:
    try:
        installed = version("graphifyy")
    except PackageNotFoundError as missing:
        raise RuntimeFailure(f"graphifyy is not installed ({missing}): run code-graph install") from missing
    if installed != GRAPHIFY_VERSION:
        raise RuntimeFailure(f"graphifyy {installed} installed, {GRAPHIFY_VERSION} expected: run code-graph install")
    try:
        from graphify.build import build_from_json
        from graphify.extract import extract

        from codegraph.assembly import assemble
        from codegraph.deptrac import extract_deptrac, layer_names
        from codegraph.psr4 import Psr4Map
        from codegraph.symfony_container import extract_container, removed_unused_ids
        from codegraph.symfony_routes import extract_routes
    except ModuleNotFoundError as missing:
        package = (missing.name or "").partition(".")[0]
        if package not in THIRD_PARTY:
            raise
        raise RuntimeFailure(f"the graphify tooling is incomplete ({missing}): run code-graph install") from missing
    spec = load_spec(spec_path())
    head = ensure_rebuildable(cwd, spec.branch, spec.guarded_paths)
    root = primary_root(cwd)
    output = output_dir(root)
    with rebuild_lock(output):
        app_dir = root / spec.app_dir
        runtime = AppRuntime(subprocess_runner, spec.exec_prefix, app_dir, spec.docker_mount)
        runtime.ensure_ready(app_dir)
        runtime.warm_cache()
        container_xml = root / spec.container_xml
        if not container_xml.exists():
            raise RuntimeFailure(
                f"compiled container not found at {container_xml} after the cache warm-up. In graph.spec.json, "
                "set symfony.kernel_container when the kernel is not App\\Kernel, and symfony.cache_dir when the dev "
                "cache is not in var/cache/dev (APP_CACHE_DIR, getCacheDir()); the file must be readable from this "
                "checkout (not in a Docker named volume), and only a debug kernel writes it (APP_DEBUG=1)"
            )
        compiler_log = root / spec.compiler_log
        ensure_same_compile(container_xml, compiler_log)
        lock = root / spec.composer_lock
        warning = version_warning(dependency_injection_version(lock.read_text(encoding="utf-8")) if lock.exists() else None)
        if warning:
            print(warning, file=sys.stderr)
        ast_files = resolve_files(root, spec.ast)
        psr4 = Psr4Map.from_composer(root, spec.composer, set(ast_files))
        fragments = [
            extract_container(
                container_xml.read_text(encoding="utf-8"),
                psr4,
                spec.container_xml,
                removed_unused_ids(compiler_log.read_text(encoding="utf-8")),
            ),
            extract_routes(runtime.router_json(), psr4, spec.routes_source),
        ]
        deptrac_configs = resolve_files(root, spec.deptrac["configs"]) if spec.deptrac else []
        for config in deptrac_configs:
            text = (root / config).read_text(encoding="utf-8")
            membership = runtime.deptrac_membership(posixpath.relpath(config, spec.app_dir), layer_names(text), spec.deptrac["command"])
            fragments.append(extract_deptrac(config, text, membership, psr4))
        ast = extract([root / relative for relative in ast_files], cache_root=root, root=root)
        G = build_from_json(assemble(ast, fragments), root=str(root), directed=False)
        counts = {
            "ast_files": len(ast_files),
            "symfony_sources": 2 + len(deptrac_configs),
            "symfony_edges": sum(len(part["edges"]) for part in fragments),
        }
        ensure_unchanged(cwd, spec.branch, spec.guarded_paths, head)
        publish(G, output, root, head, counts, force, [entry["path"] for entry in spec.ast])
        print(f"graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, built at {head[:10]}")
        return 0


def main(argv: list[str]) -> int:
    command, arguments = (argv[0], argv[1:]) if argv else ("", [])
    try:
        if command == "status" and not arguments:
            return status(Path.cwd())
        if command == "rebuild" and arguments in ([], ["--force"]):
            return rebuild(Path.cwd(), arguments == ["--force"])
    except (GuardError, RepositoryError, RuntimeFailure, SpecError, RuntimeError, PackageNotFoundError) as failure:
        print(f"refused: {failure}", file=sys.stderr)
        return 1
    except FileNotFoundError as missing:
        print(f"refused: file or command not found: {missing.filename or missing}", file=sys.stderr)
        return 1
    print("usage: python -m codegraph status|rebuild [--force]", file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
