import posixpath
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from codegraph.repository import git


def _matches(relative: str, entry: dict) -> bool:
    if not relative.endswith(tuple(entry["suffixes"])):
        return False
    if "glob" not in entry:
        return True
    candidate = PurePosixPath(relative)
    return str(candidate.parent) == posixpath.normpath(entry["path"]) and fnmatch(candidate.name, entry["glob"])


def resolve_files(root: Path, entries: list[dict]) -> list[str]:
    files = set()
    for entry in entries:
        listing = git(root, "ls-files", "--", entry["path"])
        files.update(relative for relative in listing.splitlines() if relative and _matches(relative, entry))
    return sorted(files)
