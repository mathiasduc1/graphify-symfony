import subprocess
import tempfile
import unittest
from pathlib import Path

from codegraph.repository import GuardError, RepositoryError, ensure_rebuildable, primary_root

GUARDED = ["src", "config", ".env.local"]


def sh(*args, cwd):
    subprocess.run(list(args), cwd=cwd, check=True, capture_output=True)


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name, "repo").resolve()
        self.root.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.root)
        sh("git", "config", "user.email", "test@example.com", cwd=self.root)
        sh("git", "config", "user.name", "Test", cwd=self.root)
        (self.root / "file.txt").write_text("a")
        sh("git", "add", "file.txt", cwd=self.root)
        sh("git", "commit", "-q", "-m", "init", cwd=self.root)
        self.worktree = Path(self.directory.name, "worktree").resolve()
        sh("git", "worktree", "add", "-q", "-b", "feature", str(self.worktree), cwd=self.root)

    def tearDown(self):
        self.directory.cleanup()

    def test_the_primary_root_is_the_same_from_a_linked_worktree(self):
        self.assertEqual(self.root, primary_root(self.root))
        self.assertEqual(self.root, primary_root(self.worktree))

    def test_outside_a_repository_it_raises(self):
        with tempfile.TemporaryDirectory() as outside:
            with self.assertRaises(RepositoryError):
                primary_root(Path(outside))

    def test_a_rebuild_from_a_linked_worktree_is_refused(self):
        with self.assertRaisesRegex(GuardError, "linked worktree"):
            ensure_rebuildable(self.worktree, "main", GUARDED)

    def test_a_rebuild_on_another_branch_is_refused(self):
        sh("git", "checkout", "-q", "-b", "other", cwd=self.root)
        with self.assertRaisesRegex(GuardError, "branch 'other'"):
            ensure_rebuildable(self.root, "main", GUARDED)

    def test_a_rebuild_with_tracked_changes_is_refused(self):
        (self.root / "file.txt").write_text("b")
        with self.assertRaisesRegex(GuardError, "tracked changes"):
            ensure_rebuildable(self.root, "main", GUARDED)

    def untracked(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")

    def test_an_untracked_file_feeding_the_container_or_the_ast_is_refused(self):
        self.untracked("src/New.php")
        self.untracked(".env.local")
        with self.assertRaisesRegex(GuardError, "untracked files in the primary checkout:\n  .env.local\n  src/New.php"):
            ensure_rebuildable(self.root, "main", GUARDED)

    def test_an_untracked_file_elsewhere_is_accepted(self):
        self.untracked("tests/NewTest.php")
        self.untracked("notes.txt")
        ensure_rebuildable(self.root, "main", GUARDED)

    def test_an_ignored_file_under_a_guarded_path_is_accepted(self):
        (self.root / ".gitignore").write_text("*.cache\n")
        sh("git", "add", ".gitignore", cwd=self.root)
        sh("git", "commit", "-q", "-m", "ignore", cwd=self.root)
        self.untracked("config/routes.cache")
        ensure_rebuildable(self.root, "main", GUARDED)

    def test_a_clean_checkout_returns_its_head(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        self.assertEqual(head, ensure_rebuildable(self.root, "main", GUARDED))


if __name__ == "__main__":
    unittest.main()
