import subprocess
from pathlib import Path


class RepositoryError(RuntimeError):
    pass


class GuardError(RuntimeError):
    pass


def git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if completed.returncode != 0:
        message = completed.stderr.strip() or f"git {' '.join(args)} failed"
        raise RepositoryError(message)
    return completed.stdout.strip()


def _common_dir(cwd: Path) -> Path:
    return Path(git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()


def primary_root(cwd: Path) -> Path:
    return _common_dir(cwd).parent


def ensure_rebuildable(cwd: Path, branch: str, guarded_paths: list[str]) -> str:
    git_dir = Path(git(cwd, "rev-parse", "--path-format=absolute", "--git-dir")).resolve()
    common_dir = _common_dir(cwd)
    root = common_dir.parent
    if git_dir != common_dir:
        raise GuardError(f"linked worktree: run the rebuild from {root}")
    current_branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if current_branch != branch:
        raise GuardError(f"branch '{current_branch}', expected '{branch}'")
    tracked_changes = git(root, "status", "--porcelain", "--untracked-files=no")
    if tracked_changes:
        raise GuardError("tracked changes in the primary checkout:\n  " + tracked_changes.replace("\n", "\n  "))
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "--", *guarded_paths) if guarded_paths else ""
    if untracked:
        raise GuardError("untracked files in the primary checkout:\n  " + untracked.replace("\n", "\n  "))
    return git(root, "rev-parse", "HEAD")
