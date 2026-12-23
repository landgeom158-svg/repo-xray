"""Tests for Repo X-Ray. Run: python3 -m unittest discover -s tests -v"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import xray  # noqa: E402


def make_project(root: Path) -> None:
    (root / "README.md").write_text("# Demo\n\nHello.\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (root / "SECURITY.md").write_text("# Security\n", encoding="utf-8")
    (root / "main.py").write_text(
        "# a comment\n"
        "import os\n"
        "\n"
        "def greet(name):\n"
        "    if name:\n"
        "        return 'hi ' + name\n"
        "    return 'hi'\n"
        "\n"
        "# TODO: add tests for greet\n",
        encoding="utf-8",
    )
    (root / "app.js").write_text(
        "// hello\nconst x = 1;\n// FIXME: rename x\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_main.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8")
    ignored = root / "node_modules"
    ignored.mkdir()
    (ignored / "junk.js").write_text("x" * 500 + "\n", encoding="utf-8")
    (root / "logo.png").write_bytes(b"\x89PNG\x00\x01\x02binary")


class TestHelpers(unittest.TestCase):
    def test_language_of(self):
        self.assertEqual(xray.language_of(Path("a.py")), "Python")
        self.assertEqual(xray.language_of(Path("a.HTML")), "HTML")
        self.assertEqual(xray.language_of(Path("a.xyz")), "Other")

    def test_count_lines(self):
        total, code, blank, comment = xray.count_lines(
            "# note\nx = 1\n\n  // js note\ny = 2\n")
        self.assertEqual((total, code, blank, comment), (5, 2, 1, 2))

    def test_count_lines_empty(self):
        self.assertEqual(xray.count_lines(""), (0, 0, 0, 0))

    def test_is_binary(self):
        self.assertTrue(xray.is_binary(b"abc\x00def"))
        self.assertFalse(xray.is_binary(b"plain text"))

    def test_human_size(self):
        self.assertEqual(xray.human_size(500), "500 B")
        self.assertEqual(xray.human_size(2048), "2.0 KB")
        self.assertEqual(xray.human_size(5 * 1024 * 1024), "5.0 MB")

    def test_bar_bounds(self):
        self.assertEqual(len(xray.bar(0.5)), 28)
        self.assertEqual(xray.bar(2), "█" * 28)
        self.assertEqual(xray.bar(-1), "░" * 28)

    def test_find_todos(self):
        todos = xray.find_todos("a.py", "# TODO: first\nx = 1\n# FIXME second\n")
        self.assertEqual(len(todos), 2)
        self.assertEqual(todos[0].kind, "TODO")
        self.assertEqual(todos[0].line, 1)
        self.assertEqual(todos[1].kind, "FIXME")

    def test_find_todos_ignores_string_literals(self):
        todos = xray.find_todos(
            "a.py", "label = 'TODO count'\nx = 1  # TODO: real one\n")
        self.assertEqual(len(todos), 1)
        self.assertEqual(todos[0].line, 2)

    def test_python_functions(self):
        fns = xray.python_functions(
            "a.py", "def f(x):\n    if x:\n        return 1\n    return 0\n")
        self.assertEqual(len(fns), 1)
        self.assertEqual(fns[0].name, "f")
        self.assertGreaterEqual(fns[0].branches, 1)

    def test_python_functions_syntax_error(self):
        self.assertEqual(xray.python_functions("a.py", "def broken(:"), [])


class TestScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_project(self.root)
        self.report = xray.scan(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ignores_node_modules_and_binary(self):
        paths = [f.path for f in self.report.files]
        self.assertNotIn("node_modules/junk.js", paths)
        self.assertNotIn("logo.png", paths)
        self.assertEqual(self.report.skipped_binary, 1)

    def test_counts(self):
        self.assertGreaterEqual(self.report.total_files, 6)
        self.assertGreater(self.report.code_lines, 0)
        self.assertIn("Python", self.report.languages)
        self.assertIn("JavaScript", self.report.languages)

    def test_todos_found(self):
        kinds = sorted(t.kind for t in self.report.todos)
        self.assertEqual(kinds, ["FIXME", "TODO"])

    def test_functions_found(self):
        names = [fn.name for fn in self.report.functions]
        self.assertIn("greet", names)

    def test_health_score_high_for_complete_project(self):
        self.assertGreaterEqual(self.report.health_score, 90)
        labels = [c["label"] for c in self.report.health_checks]
        self.assertTrue(any("README" in label for label in labels))

    def test_health_score_low_for_bare_project(self):
        with tempfile.TemporaryDirectory() as bare:
            Path(bare, "only.py").write_text("x = 1\n", encoding="utf-8")
            report = xray.scan(Path(bare))
            self.assertLess(report.health_score, 50)

    def test_scan_missing_folder_raises(self):
        with self.assertRaises(NotADirectoryError):
            xray.scan(self.root / "does-not-exist")

    def test_files_sorted_biggest_first(self):
        lines = [f.lines for f in self.report.files]
        self.assertEqual(lines, sorted(lines, reverse=True))


class TestRender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_project(self.root)
        self.report = xray.scan(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_terminal_render(self):
        text = xray.render_terminal(self.report)
        self.assertIn("Repo X-Ray", text)
        self.assertIn("Health score:", text)
        self.assertIn("Python", text)

    def test_html_render_is_self_contained_and_escaped(self):
        (self.root / "evil.py").write_text(
            "# TODO: <script>alert(1)</script>\n", encoding="utf-8")
        report = xray.scan(self.root)
        page = xray.render_html(report)
        self.assertIn("<!DOCTYPE html>", page)
        self.assertIn("<svg", page)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)

    def test_json_round_trip(self):
        data = json.loads(json.dumps(xray.report_as_dict(self.report)))
        self.assertEqual(data["root_name"], self.report.root_name)
        self.assertIn("languages", data)

    def test_cli_json_and_html(self):
        out = self.root / "report.html"
        code = xray.main([str(self.root), "--json", "--html", str(out)])
        self.assertEqual(code, 0)
        self.assertTrue(out.exists())
        self.assertIn("Repo X-Ray", out.read_text(encoding="utf-8"))

    def test_cli_bad_path_returns_2(self):
        self.assertEqual(xray.main([str(self.root / "nope")]), 2)


if __name__ == "__main__":
    unittest.main()
