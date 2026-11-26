import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import graphify.report
from graphify.build import build_from_json

from codegraph import publish as publishing
from codegraph.assembly import assemble

COUNTS = {"ast_files": 3, "symfony_sources": 2, "symfony_edges": 1}
HOLD_LOCK = (
    "import sys\n"
    "from pathlib import Path\n"
    "from codegraph.publish import rebuild_lock\n"
    "with rebuild_lock(Path(sys.argv[1])):\n"
    "    print('held', flush=True)\n"
    "    sys.stdin.read()\n"
)
PUBLISHED = ("graph.json", "GRAPH_REPORT.md", "code-graph.status.json", ".graphify_labels.json")


def toy_graph(root: Path, size: int = 6, source: str = "src/Foo/Bar/N{i}.php"):
    nodes = [{"id": f"n{i}", "label": f"N{i}", "file_type": "code", "source_file": source.format(i=i), "source_location": "L1"} for i in range(size)]
    edges = [{"source": f"n{i}", "target": f"n{i + 1}", "relation": "calls", "confidence": "EXTRACTED", "confidence_score": 1.0, "source_file": "x", "source_location": "L1", "weight": 1.0} for i in range(size - 1)]
    return build_from_json(assemble({"nodes": nodes, "edges": edges, "hyperedges": []}, []), root=str(root), directed=False)


class Completed:
    def __init__(self, returncode):
        self.returncode = returncode


class PublishTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.output = self.root / "graph-output"
        self.original_generate = graphify.report.generate
        self.original_run = publishing.subprocess.run

    def tearDown(self):
        graphify.report.generate = self.original_generate
        publishing.subprocess.run = self.original_run
        self.directory.cleanup()

    def test_a_failure_while_staging_leaves_no_temporary_file(self):
        def failing_generate(*args, **kwargs):
            raise ValueError("report failed")

        graphify.report.generate = failing_generate
        with self.assertRaises(ValueError):
            publishing.publish(toy_graph(self.root), self.output, self.root, "abc123", COUNTS, False, ["src"])
        leftovers = [path.name for path in (self.output).glob("*.tmp")]
        self.assertEqual([], leftovers)
        self.assertFalse((self.output / "graph.json").exists())

    def seed_previous_graph(self):
        publishing.subprocess.run = lambda *args, **kwargs: Completed(0)
        publishing.publish(toy_graph(self.root, 10), self.output, self.root, "previous", COUNTS, False, ["src"])
        return self.published()

    def published(self):
        return {name: (self.output / name).read_bytes() for name in PUBLISHED}

    def test_a_failure_after_staging_leaves_the_previous_graph_untouched(self):
        previous = self.seed_previous_graph()

        def failing_generate(*args, **kwargs):
            raise ValueError("report failed")

        graphify.report.generate = failing_generate
        with self.assertRaises(ValueError):
            publishing.publish(toy_graph(self.root, 12), self.output, self.root, "abc123", COUNTS, False, ["src"])
        self.assertEqual(previous, self.published())
        self.assertEqual([], [path.name for path in (self.output).glob("*.tmp")])

    def test_a_refused_shrink_leaves_the_previous_graph_untouched(self):
        previous = self.seed_previous_graph()
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "fewer nodes than the published one"):
            publishing.publish(toy_graph(self.root, 6), self.output, self.root, "abc123", COUNTS, False, ["src"])
        self.assertEqual(previous, self.published())
        self.assertEqual([], [path.name for path in (self.output).glob("*.tmp")])

    def test_the_html_export_reads_the_published_graph_and_labels(self):
        calls = []
        publishing.subprocess.run = lambda argv, **kwargs: calls.append(argv) or Completed(0)
        publishing.publish(toy_graph(self.root), self.output, self.root, "abc123", COUNTS, False, ["src"])
        output = self.output
        self.assertEqual(
            [publishing.sys.executable, "-m", "graphify", "export", "html", "--graph", str(output / "graph.json"), "--labels", str(output / ".graphify_labels.json")],
            calls[0],
        )

    def test_a_failing_html_export_warns_but_keeps_the_published_graph(self):
        publishing.subprocess.run = lambda *args, **kwargs: Completed(7)
        errors = io.StringIO()
        with redirect_stderr(errors):
            publishing.publish(toy_graph(self.root), self.output, self.root, "abc123", COUNTS, False, ["src"])
        self.assertIn("warning: html export failed (exit 7); the graph is published", errors.getvalue())
        self.assertTrue((self.output / "graph.json").exists())
        self.assertEqual("abc123", publishing.read_status(self.output)["built_at_commit"])

    def test_a_second_rebuild_lock_on_the_same_checkout_is_refused(self):
        with publishing.rebuild_lock(self.output):
            with self.assertRaisesRegex(publishing.RebuildInProgress, "^another rebuild is running on this checkout: wait for it to finish$"):
                with publishing.rebuild_lock(self.output):
                    pass

    def test_the_rebuild_lock_is_released_when_the_rebuild_ends(self):
        with self.assertRaises(ValueError):
            with publishing.rebuild_lock(self.output):
                raise ValueError("rebuild failed")
        with publishing.rebuild_lock(self.output):
            pass

    def test_a_rebuild_lock_held_by_another_process_is_refused(self):
        holder = publishing.subprocess.Popen(
            [publishing.sys.executable, "-c", HOLD_LOCK, str(self.output)],
            env={"PYTHONPATH": str(Path(__file__).resolve().parents[1])},
            stdout=publishing.subprocess.PIPE,
            stdin=publishing.subprocess.PIPE,
            text=True,
        )
        try:
            self.assertEqual("held\n", holder.stdout.readline())
            with self.assertRaises(publishing.RebuildInProgress):
                with publishing.rebuild_lock(self.output):
                    pass
        finally:
            holder.communicate("")

    def test_labels_use_corpus_roots(self):
        publishing.subprocess.run = lambda *args, **kwargs: Completed(0)
        graph = toy_graph(self.root, 6, "app/src/Registration/Register{i}.php")
        publishing.publish(graph, self.output, self.root, "abc123", COUNTS, False, ["app/src"])
        labels = json.loads((self.output / ".graphify_labels.json").read_text(encoding="utf-8"))
        self.assertTrue(labels)
        self.assertTrue(all(label.startswith("Registration Register") for label in labels.values()), labels)

    def test_a_file_outside_the_corpus_roots_is_labelled_by_its_name(self):
        publishing.subprocess.run = lambda *args, **kwargs: Completed(0)
        publishing.publish(toy_graph(self.root, 6, "lib/Mailer.php"), self.output, self.root, "abc123", COUNTS, False, ["src"])
        labels = json.loads((self.output / ".graphify_labels.json").read_text(encoding="utf-8"))
        self.assertTrue(all(label.startswith("Mailer ") for label in labels.values()), labels)


if __name__ == "__main__":
    unittest.main()
