"""Text written by tests and tools must keep LF newlines on every platform.

Path.write_text translates "\\n" to os.linesep, so on Windows it writes CRLF, which the
content loaders refuse. A call that writes a newline must say newline="\\n".
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _writes_newline(node):
    return any(isinstance(n, ast.Constant) and isinstance(n.value, str) and "\n" in n.value
               for arg in node.args[:1] for n in ast.walk(arg))


def unpinned_text_writes(source, name="<source>"):
    found = []
    for node in ast.walk(ast.parse(source, name)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "write_text" and _writes_newline(node)
                and not any(k.arg == "newline" for k in node.keywords)):
            found.append(f"{name}:{node.lineno}")
    return found


class TextWriteTest(unittest.TestCase):
    def test_detector_flags_platform_newlines(self):
        self.assertEqual(unpinned_text_writes('p.write_text("a\\n", "utf-8")'), ["<source>:1"])
        self.assertEqual(unpinned_text_writes('p.write_text(json.dumps(x) + "\\n")'), ["<source>:1"])
        self.assertEqual(unpinned_text_writes('p.write_text("a\\n", encoding="utf-8", newline="\\n")'), [])
        self.assertEqual(unpinned_text_writes('p.write_text(json.dumps(x), encoding="utf-8")'), [])

    def test_tests_and_tools_pin_lf_newlines(self):
        found = []
        for folder in ("tests", "tools"):
            for path in sorted((ROOT / folder).rglob("*.py")):
                rel = path.relative_to(ROOT).as_posix()
                found += unpinned_text_writes(path.read_text("utf-8"), rel)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
