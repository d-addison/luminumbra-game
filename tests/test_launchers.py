"""Tests for tools/check_launchers.py: the engine pin and installed-SDK-only launchers."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_launchers  # noqa: E402

MAIN = "launchers/server/main.cpp"
LISTS = "launchers/CMakeLists.txt"


class CommittedTree(unittest.TestCase):
    def test_committed_pin_and_launchers_pass(self):
        self.assertEqual(check_launchers.check(ROOT), [])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(check_launchers.main(["--root", str(ROOT)]), 0)
        self.assertIn("launchers ok", output.getvalue())

    def test_pin_requests_components_the_server_links(self):
        pin = check_launchers.check_pin(ROOT)
        lists = (ROOT / LISTS).read_text(encoding="utf-8")
        for component in pin["sdk"]["components"]:
            self.assertIn("Luminumbra::" + component, lists)


class _Copy(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(ROOT / "launchers", self.root / "launchers")
        (self.root / "config").mkdir()
        shutil.copy2(ROOT / check_launchers.PIN, self.root / check_launchers.PIN)

    def tearDown(self):
        self._tmp.cleanup()

    def fresh(self):
        self.tearDown()
        self.setUp()

    def edit(self, relative, old, new):
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

    def edit_pin(self, change):
        path = self.root / check_launchers.PIN
        pin = json.loads(path.read_text(encoding="utf-8"))
        change(pin)
        path.write_text(json.dumps(pin, indent=2) + "\n", encoding="utf-8", newline="\n")

    def assertProblem(self, pattern):
        problems = check_launchers.check(self.root)
        self.assertTrue(any(pattern in p for p in problems), problems)


class SourceRefusals(_Copy):
    def test_private_engine_headers_are_refused(self):
        self.edit(MAIN, "#include <charconv>",
                  "#include <charconv>\n#include <luminumbra_common/core/LifecycleGraph.h>")
        self.assertProblem("is not an installed SDK or standard header")

    def test_relative_includes_outside_the_launchers_are_refused(self):
        self.edit(MAIN, "#include <charconv>", '#include "../../src/Game.h"')
        self.assertProblem("is not an installed SDK or standard header")

    def test_unknown_public_looking_headers_are_refused(self):
        self.edit(MAIN, "#include <charconv>", "#include <luminumbra/render/Renderer.h>")
        self.assertProblem("'luminumbra/render/Renderer.h'")

    def test_cmake_cannot_reach_engine_sources(self):
        for line in ("add_subdirectory(../../luminumbra engine)", "include(FetchContent)",
                     "include_directories(/opt/engine/src)"):
            with self.subTest(line=line):
                self.fresh()
                self.edit(LISTS, "enable_testing()", line + "\nenable_testing()")
                self.assertProblem("would reach past the installed SDK")

    def test_cmake_links_only_sdk_targets(self):
        self.edit(LISTS, "Luminumbra::Commands)", "Luminumbra::Commands luminumbra_client_core)")
        self.assertProblem("only Luminumbra:: SDK targets")

    def test_cmake_must_request_the_pinned_package_exactly(self):
        self.edit(LISTS, "${_sdk_version} EXACT CONFIG", "${_sdk_version} CONFIG")
        self.assertProblem("EXACT CONFIG REQUIRED")
        self.fresh()
        self.edit(LISTS, "set(CMAKE_FIND_USE_PACKAGE_REGISTRY FALSE)", "")
        self.assertProblem("CMAKE_FIND_USE_PACKAGE_REGISTRY FALSE")


class PinRefusals(_Copy):
    def test_commit_must_be_a_full_sha(self):
        self.edit_pin(lambda pin: pin.update(commit="c5285042"))
        self.assertProblem("40-character")

    def test_sdk_version_follows_the_engine_version(self):
        self.edit_pin(lambda pin: pin["sdk"].update(version="0.3.2"))
        self.assertProblem("numeric engine_version")

    def test_components_are_installed_sorted_and_unique(self):
        for components in (["Renderer"], ["Runtime", "Commands"], ["Runtime", "Runtime"], []):
            with self.subTest(components=components):
                self.edit_pin(lambda pin: pin["sdk"].update(components=components))
                self.assertProblem("sdk.components")

    def test_schema_and_keys_are_closed(self):
        self.edit_pin(lambda pin: pin.update(schema="luminumbra.game.engine-pin.v2"))
        self.assertProblem("future schema")
        self.fresh()
        self.edit_pin(lambda pin: pin.update(extra=True))
        self.assertProblem("unknown key 'extra'")
        self.fresh()
        self.edit_pin(lambda pin: pin.update(repository="someone/fork"))
        self.assertProblem("repository")


if __name__ == "__main__":
    unittest.main()
