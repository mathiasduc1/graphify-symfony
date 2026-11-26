import json
import posixpath
from pathlib import Path

from graphify.ids import make_id


class Psr4Map:
    def __init__(self, prefixes: list[tuple[str, str]], known_files: set[str]):
        self._prefixes = sorted(prefixes, key=lambda prefix: len(prefix[0]), reverse=True)
        self._known_files = known_files

    @classmethod
    def from_composer(cls, root: Path, composer_relative: str, known_files: set[str]) -> "Psr4Map":
        composer = json.loads((root / composer_relative).read_text(encoding="utf-8"))
        base = posixpath.dirname(composer_relative)
        prefixes = []
        for namespace, directories in composer.get("autoload", {}).get("psr-4", {}).items():
            for directory in directories if isinstance(directories, list) else [directories]:
                prefixes.append((namespace, posixpath.normpath(posixpath.join(base, directory))))
        return cls(prefixes, known_files)

    def _source_stem(self, fqcn: str) -> str | None:
        for namespace, directory in self._prefixes:
            if fqcn.startswith(namespace):
                stem = posixpath.join(directory, fqcn[len(namespace):].replace("\\", "/"))
                if f"{stem}.php" in self._known_files:
                    return stem
        return None

    def is_project_class(self, fqcn: str) -> bool:
        return self._source_stem(fqcn.lstrip("\\")) is not None

    def class_node_id(self, fqcn: str) -> str:
        name = fqcn.lstrip("\\")
        stem = self._source_stem(name)
        if stem is None:
            return make_id(name)
        return make_id(stem, name.rsplit("\\", 1)[-1])

    def method_node_id(self, fqcn: str, method: str) -> str:
        name = fqcn.lstrip("\\")
        stem = self._source_stem(name)
        if stem is None:
            return make_id(name, method)
        return make_id(stem, name.rsplit("\\", 1)[-1], method)
