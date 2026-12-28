"""Exercise the graph builder as called by the KB workflow."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_graph.py"
HEADER = """## Documents

| ID | Title | Topic | Tier | Market | Version | Status | Confidence | Path |
|----|-------|-------|------|--------|---------|--------|------------|------|
"""
ROW = "| doc-a | Intro | Basics | 1 | UK | 1.0.1 | frozen | High | `docs/a.md` |\n"
ARTICLE = """---
id: doc-a
version: 1.0.1
status: frozen
confidence: High
---
# Intro
"""


class CatalogueIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "docs").mkdir()
        self.index = self.root / "MASTER_INDEX.md"
        self.article = self.root / "docs/a.md"
        self.graph = self.root / "exports/knowledge-graph.json"
        self.index.write_text(HEADER + ROW, encoding="utf-8")
        self.article.write_text(ARTICLE, encoding="utf-8")

    def build(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=self.root,
            capture_output=True, text=True, timeout=10,
        )

    def test_matching_article_and_planned_edge(self):
        self.index.write_text(HEADER + ROW + "\n## Knowledge graph\n- `doc-a` → `doc-b` (planned)\n", encoding="utf-8")
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        graph = json.loads(self.graph.read_text(encoding="utf-8"))
        self.assertEqual(graph["nodes"][0]["version"], "1.0.1")
        self.assertEqual(graph["edges"][0]["target"], "planned")

    def test_metadata_mismatch_leaves_prior_exports_unchanged(self):
        self.assertEqual(self.build().returncode, 0)
        exports = {p: p.read_bytes() for p in self.graph.parent.iterdir()}
        for key, old, new in [
            ("version", "1.0.1", "1.0.0"),
            ("id", "doc-a", "wrong-id"),
            ("status", "frozen", "draft"),
            ("confidence", "High", "Low"),
        ]:
            with self.subTest(key=key):
                self.index.write_text(HEADER + ROW.replace(old, new), encoding="utf-8")
                result = self.build()
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"a.md: {key} mismatch", result.stderr)
                self.assertIn(old, result.stderr)
                self.assertIn(new, result.stderr)
                self.assertEqual(exports, {p: p.read_bytes() for p in self.graph.parent.iterdir()})

    def test_duplicate_id(self):
        self.index.write_text(HEADER + ROW + ROW, encoding="utf-8")
        result = self.build()
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate document ID", result.stderr)
        self.assertFalse(self.graph.exists())

    def test_invalid_article(self):
        for content in ["no metadata", "---\n- wrong\n---\n", "---\nid: [\n---\n"]:
            with self.subTest(content=content):
                self.article.write_text(content, encoding="utf-8")
                result = self.build()
                self.assertEqual(result.returncode, 1)
                self.assertIn("front matter", result.stderr)
                self.assertFalse(self.graph.exists())

    def test_dangling_edge(self):
        self.index.write_text(HEADER + ROW + "\n## Knowledge graph\n- `doc-a` → `doc-b`\n", encoding="utf-8")
        result = self.build()
        self.assertEqual(result.returncode, 1)
        self.assertIn("DANGLING", result.stderr)
        self.assertFalse(self.graph.exists())


if __name__ == "__main__":
    unittest.main()
