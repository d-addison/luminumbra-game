"""Engine-hosted content inventory: record shape and engine-tree drift checks."""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_engine_hosted_content as checker  # noqa: E402
from lumlib import engine_hosted  # noqa: E402
from lumlib.engine_hosted import RECORD_PATH, SCHEMA_ID, check_document, matches  # noqa: E402
from lumlib.schema import SchemaError, load_json_file  # noqa: E402
from validators import Context, discover  # noqa: E402

ZERO = "0" * 64


def family(name, owner="game", state="in-engine", paths=None, readers=None, source=None):
    return {
        "name": name,
        "owner": owner,
        "state": state,
        "paths": paths or ["data/%s/" % name],
        "readers": readers or ["src/reader.cpp"],
        "game_source": source,
        "files": 1,
        "bytes": 0,
        "digest": ZERO,
        "blocker": "" if state in ("engine-owned", "pack-override") else "Fixed engine path.",
        "next_step": "" if state == "engine-owned" else "Move it.",
    }


def record(families):
    return {
        "schema": SCHEMA_ID,
        "engine_repository": "example/engine",
        "engine_commit": "a" * 40,
        "roots": ["data/", "worlds/"],
        "families": families,
    }


class Fixture:
    """A temporary game root and engine tree; families are written as a record."""

    def __init__(self, test):
        self._tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.game = base / "game"
        self.engine = base / "engine"
        (self.game / "docs/evidence").mkdir(parents=True)
        (self.game / "content").mkdir()
        self.put_engine("src/reader.cpp", "// reader\n")
        self.put_engine("worlds/a/default.json", "{}\n")

    def put_engine(self, rel, text):
        path = self.engine / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def put_game(self, rel, text):
        path = self.game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def write(self, families):
        text = json.dumps(record(families), indent=2) + "\n"
        (self.game / RECORD_PATH).write_text(text, encoding="utf-8")

    def check(self, update=False):
        return checker.check(str(self.game), str(self.engine), update)

    def settle(self, families):
        """Write the families, fill counts from the engine tree, and return the record."""
        self.write(families)
        problems, updated = self.check(update=True)
        if problems:
            raise AssertionError(problems)
        (self.game / RECORD_PATH).write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")
        return updated


def base_families():
    return [
        family("items", paths=["data/items/items.json"]),
        family("worlds", owner="split", paths=["worlds/"]),
    ]


class CommittedRecordTests(unittest.TestCase):
    def test_committed_record_is_well_formed(self):
        obj = load_json_file(ROOT / RECORD_PATH)
        check_document(obj, str(ROOT))
        self.assertEqual(obj["roots"], ["data/", "worlds/"])

    def test_registry_validates_the_committed_record(self):
        schemas, _ = discover()
        self.assertIn(SCHEMA_ID, schemas)
        obj = load_json_file(ROOT / RECORD_PATH)
        ctx = Context(root=str(ROOT), allow_pending=True, release=False)
        self.assertEqual(schemas[SCHEMA_ID](RECORD_PATH, obj, ctx), [])

    def test_registry_refuses_the_schema_elsewhere(self):
        schemas, _ = discover()
        obj = load_json_file(ROOT / RECORD_PATH)
        ctx = Context(root=str(ROOT), allow_pending=True, release=False)
        problems = schemas[SCHEMA_ID]("docs/evidence/other.json", obj, ctx)
        self.assertEqual(len(problems), 1)
        self.assertIn("belong at", problems[0])

    def test_committed_record_names_game_copies_that_exist(self):
        obj = load_json_file(ROOT / RECORD_PATH)
        sources = [row["game_source"] for row in obj["families"] if row["game_source"]]
        self.assertIn("content/items/items.json", sources)


class ShapeTests(unittest.TestCase):
    def refused(self, families, text, root=None):
        with self.assertRaisesRegex(SchemaError, text):
            check_document(record(families), root)

    def test_minimal_record_is_accepted(self):
        check_document(record(base_families()))

    def test_future_schema_version_is_reported(self):
        obj = record(base_families())
        obj["schema"] = "luminumbra.game.engine-hosted-content.v2"
        with self.assertRaisesRegex(SchemaError, "future schema version"):
            check_document(obj)

    def test_unknown_key_is_refused(self):
        rows = base_families()
        rows[0]["extra"] = 1
        self.refused(rows, "unknown key 'extra'")

    def test_unsorted_families_are_refused(self):
        self.refused(list(reversed(base_families())), "sorted and unique")

    def test_pattern_outside_roots_is_refused(self):
        self.refused([family("src", paths=["src/"])], "outside")

    def test_parent_segment_is_refused(self):
        self.refused([family("up", paths=["data/../x"])], "not portable")

    def test_wildcard_directory_pattern_is_refused(self):
        self.refused([family("ui", paths=["data/*/"])], "may not use")

    def test_engine_owned_needs_engine_owner(self):
        self.refused([family("fonts", owner="game", state="engine-owned")], "requires owner engine")

    def test_in_engine_content_cannot_be_engine_owned(self):
        self.refused([family("fonts", owner="engine")], "owned by game or split")

    def test_in_engine_content_needs_a_blocker(self):
        rows = [family("items")]
        rows[0]["blocker"] = ""
        self.refused(rows, "must not be empty")

    def test_mirrored_needs_a_single_file(self):
        rows = [family("items", state="mirrored", paths=["data/items/"], source="content/items.json")]
        self.refused(rows, "exactly one engine file")

    def test_pack_override_needs_a_game_source(self):
        self.refused([family("foliage", owner="engine", state="pack-override")], "requires a game_source")

    def test_missing_game_source_is_refused_with_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [family("items", state="mirrored", paths=["data/items.json"], source="content/items.json")]
            self.refused(rows, "does not exist", tmp)

    def test_pattern_in_two_families_is_refused(self):
        rows = [family("a", paths=["data/x/"]), family("b", paths=["data/x/"])]
        self.refused(rows, "two families")

    def test_bool_count_is_refused(self):
        rows = base_families()
        rows[0]["files"] = True
        self.refused(rows, "non-negative integer")

    def test_glob_does_not_cross_directories(self):
        self.assertTrue(matches("data/ui/*.rml", "data/ui/hud.rml"))
        self.assertFalse(matches("data/ui/*.rml", "data/ui/fixtures/hud.rml"))
        self.assertTrue(matches("data/ui/fixtures/", "data/ui/fixtures/a/b.png"))
        self.assertFalse(matches("data/ui/fixtures/", "data/ui/fixtures.json"))


class EngineTreeTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture(self)
        self.fx.put_engine("data/items/items.json", '{"items": []}\n')

    def test_settled_record_matches(self):
        self.fx.settle(base_families())
        self.assertEqual(self.fx.check(), ([], None))

    def test_counts_and_digest_follow_the_tree(self):
        updated = self.fx.settle(base_families())
        items = updated["families"][0]
        self.assertEqual((items["files"], items["bytes"]), (1, len('{"items": []}\n')))

    def test_changed_engine_file_is_drift(self):
        self.fx.settle(base_families())
        self.fx.put_engine("data/items/items.json", '{"items": [1]}\n')
        problems, _ = self.fx.check()
        self.assertEqual(len(problems), 1)
        self.assertIn("family 'items': engine has", problems[0])

    def test_uncovered_file_is_reported(self):
        self.fx.settle(base_families())
        self.fx.put_engine("data/new/thing.json", "{}\n")
        problems, _ = self.fx.check()
        self.assertIn("data/new/thing.json: not covered by any family", problems)

    def test_file_in_two_families_is_reported(self):
        self.fx.put_engine("data/ui/hud.rml", "<rml/>\n")
        rows = base_families() + [
            family("ui-a", paths=["data/ui/"]),
            family("ui-b", paths=["data/ui/*.rml"]),
        ]
        self.fx.write(sorted(rows, key=lambda row: row["name"]))
        problems, _ = self.fx.check(update=True)
        self.assertTrue(any("more than one family" in p for p in problems), problems)

    def test_pattern_without_files_is_reported(self):
        rows = [family("ghost", paths=["data/ghost/"])] + base_families()
        self.fx.write(rows)
        problems, _ = self.fx.check(update=True)
        self.assertIn("family 'ghost': pattern 'data/ghost/' matches no engine file", problems)

    def test_missing_reader_is_reported(self):
        rows = base_families()
        rows[0]["readers"] = ["src/gone.cpp"]
        self.fx.write(rows)
        problems, _ = self.fx.check(update=True)
        self.assertIn("family 'items': reader 'src/gone.cpp' is missing from the engine tree", problems)

    def test_mirrored_copy_must_match(self):
        self.fx.put_game("content/items.json", '{"items": []}\n')
        rows = base_families()
        rows[0] = family("items", state="mirrored", paths=["data/items/items.json"], source="content/items.json")
        self.fx.settle(rows)
        self.fx.put_game("content/items.json", '{"items": [2]}\n')
        problems, _ = self.fx.check()
        self.assertEqual(problems, ["family 'items': game copy content/items.json differs from engine file data/items/items.json"])

    def test_missing_root_directory_is_refused(self):
        self.fx.write(base_families())
        for path in sorted((self.fx.engine / "worlds").rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        (self.fx.engine / "worlds").rmdir()
        with self.assertRaisesRegex(SchemaError, "no worlds/ directory"):
            self.fx.check()

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_file_is_refused(self):
        self.fx.write(base_families())
        os.symlink(self.fx.engine / "data/items/items.json", self.fx.engine / "data/items/link.json")
        with self.assertRaisesRegex(SchemaError, "non-regular file"):
            self.fx.check()


class CommandLineTests(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = checker.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_update_without_engine_is_a_usage_error(self):
        self.assertEqual(self.run_main(["--update"])[0], 2)

    def test_missing_engine_tree_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_main(["--engine", os.path.join(tmp, "absent")])
        self.assertEqual(code, 2)
        self.assertIn("engine tree not found", err)

    def test_record_only_check_passes(self):
        code, out, _ = self.run_main(["--root", str(ROOT)])
        self.assertEqual(code, 0)
        self.assertIn("is well formed", out)

    def test_update_then_check_round_trips(self):
        fx = Fixture(self)
        fx.put_engine("data/items/items.json", "{}\n")
        fx.write(base_families())
        before = copy.deepcopy(record(base_families()))
        code, out, _ = self.run_main(["--root", str(fx.game), "--engine", str(fx.engine), "--update"])
        self.assertEqual(code, 0, out)
        after = json.loads((fx.game / RECORD_PATH).read_text(encoding="utf-8"))
        self.assertNotEqual(after["families"][0]["digest"], before["families"][0]["digest"])
        code, out, _ = self.run_main(["--root", str(fx.game), "--engine", str(fx.engine)])
        self.assertEqual(code, 0, out)
        self.assertIn("matches the engine tree", out)

    def test_drift_exits_one(self):
        fx = Fixture(self)
        fx.put_engine("data/items/items.json", "{}\n")
        fx.settle(base_families())
        fx.put_engine("data/items/items.json", "[]\n")
        code, out, _ = self.run_main(["--root", str(fx.game), "--engine", str(fx.engine)])
        self.assertEqual(code, 1)
        self.assertIn("problem: family 'items'", out)


if __name__ == "__main__":
    unittest.main()
