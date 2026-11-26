import subprocess
import tempfile
import unittest
from pathlib import Path

from codegraph.corpus import resolve_files


class CorpusTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for relative in ["src/A.php", "src/B.txt", "deptrac-model.yaml", "app/deptrac-domain.yaml", "config/x.yaml", "untracked.php"]:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        subprocess.run(["git", "add", "src", "deptrac-model.yaml", "app", "config"], cwd=self.root, check=True)

    def tearDown(self):
        self.directory.cleanup()

    def test_only_tracked_files_with_a_listed_suffix_are_resolved(self):
        files = resolve_files(self.root, [{"path": "src", "suffixes": [".php"]}])
        self.assertEqual(["src/A.php"], files)

    def test_a_glob_keeps_only_the_direct_matching_children(self):
        files = resolve_files(self.root, [{"path": "app", "suffixes": [".yaml"], "glob": "deptrac-*.yaml"}])
        self.assertEqual(["app/deptrac-domain.yaml"], files)

    def test_a_glob_at_the_repository_root(self):
        files = resolve_files(self.root, [{"path": ".", "suffixes": [".yaml"], "glob": "deptrac-*.yaml"}])
        self.assertEqual(["deptrac-model.yaml"], files)


if __name__ == "__main__":
    unittest.main()
