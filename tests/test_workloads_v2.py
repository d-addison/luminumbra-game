"""Tests for traversal v2 (scripted workloads) and the workload.v2 source schema."""

import copy
import dataclasses
import json
import sys
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_TOOLS = _REPO / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import validate_content  # noqa: E402
from lumlib import identity, traversal  # noqa: E402
from lumlib.schema import load_json_file  # noqa: E402
from validators import workload  # noqa: E402

_FIXTURES = _REPO / "tests" / "fixtures"
_CAVE_TEXT = (_FIXTURES / "engine-far-cave-dense.traversal").read_bytes().decode("utf-8")
_EDIT_TEXT = (_FIXTURES / "engine-far-edited.traversal").read_bytes().decode("utf-8")
_FLIGHT_TEXT = (_FIXTURES / "engine-surface-flight-rev9.traversal").read_bytes().decode("utf-8")
_WHERE = "content/workloads/cave-walk.json"


def _source(stem):
    return load_json_file(str(_REPO / "content" / "workloads" / (stem + ".json")))


def _problems(obj, stem="cave-walk", allow_pending=False, release=False):
    return workload.workload_problems(obj, stem, "content/workloads/%s.json" % stem, allow_pending, release)


def _replace(text, old, new):
    assert old in text, old
    return text.replace(old, new, 1)


class ScriptedRoundTripTests(unittest.TestCase):
    def test_engine_fixtures_round_trip(self):
        for text in (_CAVE_TEXT, _EDIT_TEXT):
            script = traversal.parse_scripted(text)
            self.assertEqual(traversal.emit_scripted(script), text)

    def test_parse_cave_fields(self):
        script = traversal.parse_scripted(_CAVE_TEXT)
        self.assertEqual(script.workload, "cave")
        self.assertEqual(script.preset, "cave_dense")
        self.assertEqual(script.preset_revision, 9)
        self.assertEqual(script.preset_identity, "dd8b34e77fc8ee3d")
        self.assertEqual(script.points[0], (0, "8", "260", "8", "0", "-60"))
        self.assertEqual(len(script.actions), 15)
        self.assertEqual(script.actions[-1], (120, "dig", "56", "-24", "8", "16"))
        self.assertEqual(script.commit_and_bake, 180)

    def test_parse_edit_fields(self):
        script = traversal.parse_scripted(_EDIT_TEXT)
        self.assertEqual(script.workload, "edit")
        self.assertEqual(len(script.actions), 28)
        self.assertEqual(script.actions[-1][0], 1360)
        self.assertEqual(script.commit_and_bake, 1380)

    def test_parse_any_dispatches(self):
        self.assertIsInstance(traversal.parse_any(_CAVE_TEXT), traversal.ScriptedTraversal)
        self.assertIsInstance(traversal.parse_any(_FLIGHT_TEXT), traversal.Traversal)

    def test_v1_accepts_revision_9(self):
        self.assertEqual(traversal.parse(_FLIGHT_TEXT).preset_revision, 9)

    def test_script_is_frozen(self):
        script = traversal.parse_scripted(_CAVE_TEXT)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            script.workload = "edit"


class ScriptedNegativeTests(unittest.TestCase):
    def assertRejects(self, text, fragment):
        with self.assertRaises(traversal.TraversalError) as ctx:
            traversal.parse_scripted(text)
        self.assertIn(fragment, str(ctx.exception))

    def assertScriptRejects(self, fragment, **changes):
        script = dataclasses.replace(traversal.parse_scripted(_EDIT_TEXT), **changes)
        with self.assertRaises(traversal.TraversalError) as ctx:
            traversal.validate_scripted(script)
        self.assertIn(fragment, str(ctx.exception))

    def test_unknown_workload(self):
        self.assertRejects(_replace(_CAVE_TEXT, "workload cave", "workload soak"), "workload must be one of")

    def test_revision_10(self):
        self.assertRejects(_replace(_CAVE_TEXT, "preset_revision 9", "preset_revision 10"), "preset_revision")

    def test_first_key_not_at_zero(self):
        self.assertRejects(_replace(_CAVE_TEXT, "point 0 8 260", "point 1 8 260"), "tick 0")

    def test_keys_must_increase(self):
        self.assertRejects(_replace(_CAVE_TEXT, "point 1200 56", "point 600 56"), "greater than the previous")

    def test_last_key_must_reach_expected_ticks(self):
        self.assertRejects(_replace(_CAVE_TEXT, "point 1800 56", "point 1799 56"), "expected_ticks")

    def test_pitch_limit(self):
        self.assertRejects(_replace(_CAVE_TEXT, "point 0 8 260 8 0 -60", "point 0 8 260 8 0 -90"), "pitch")

    def test_edit_radius_over_16(self):
        self.assertRejects(_replace(_CAVE_TEXT, "action 120 dig 56 -24 8 16", "action 120 dig 56 -24 8 17"), "radius")

    def test_measured_cave_dig_needs_checkpoint(self):
        self.assertRejects(_replace(_CAVE_TEXT, "commit_and_bake 180\n", ""), "needs commit_and_bake")

    def test_checkpoint_must_follow_last_action(self):
        self.assertRejects(_replace(_CAVE_TEXT, "commit_and_bake 180", "commit_and_bake 120"), "commit_and_bake")

    def test_trailing_garbage(self):
        self.assertRejects(_CAVE_TEXT + "extra 1\n", "unexpected lines")

    def test_action_count_mismatch(self):
        self.assertRejects(_replace(_CAVE_TEXT, "actions 15", "actions 16"), "expected 'action TICK")

    def test_only_cave_digs_at_tick_zero(self):
        self.assertRejects(_replace(_EDIT_TEXT, "action 280 dig", "action 0 dig"), "tick 0")

    def test_edit_rejects_save(self):
        self.assertRejects(_replace(_EDIT_TEXT, "action 280 dig 8 16 8 5", "action 280 save 0 0 0 0"), "do not match")

    def test_save_needs_zero_position(self):
        save_load = traversal.ScriptedTraversal(
            workload="save_load",
            duration="60",
            tick_rate=30,
            speed="8",
            seed=424242,
            preset="default",
            preset_revision=9,
            preset_identity="f204372e7e97450d",
            content_identity="6842380690415991833",
            expected_ticks=1800,
            points=((0, "8", "80", "8", "0", "-6"), (1800, "232", "80", "8", "0", "-6")),
            actions=((240, "save", "0", "0", "0", "0"), (300, "reload", "0", "0", "0", "0")),
            commit_and_bake=None,
        )
        traversal.validate_scripted(save_load)
        bad = dataclasses.replace(save_load, actions=((240, "save", "1", "0", "0", "0"), save_load.actions[1]))
        with self.assertRaises(traversal.TraversalError) as ctx:
            traversal.validate_scripted(bad)
        self.assertIn("zero position", str(ctx.exception))
        with self.assertRaises(traversal.TraversalError) as ctx:
            traversal.validate_scripted(dataclasses.replace(save_load, commit_and_bake=400))
        self.assertIn("only allowed for cave and edit", str(ctx.exception))

    def test_duplicate_action_ticks(self):
        script = traversal.parse_scripted(_EDIT_TEXT)
        actions = list(script.actions)
        actions[1] = (actions[0][0],) + actions[1][1:]
        self.assertScriptRejects("distinct", actions=tuple(actions))

    def test_more_than_64_actions(self):
        script = traversal.parse_scripted(_EDIT_TEXT)
        self.assertScriptRejects("at most 64", actions=script.actions * 3)


class WorkloadV2SourceTests(unittest.TestCase):
    def assertProblem(self, problems, fragment):
        self.assertTrue(any(fragment in p for p in problems), "%r not in %r" % (fragment, problems))

    def test_committed_sources_are_clean_and_await_receipts(self):
        for stem in ("surface-flight", "cave-walk", "edited-world-tour"):
            with self.subTest(stem=stem):
                obj = _source(stem)
                self.assertEqual(obj["schema"], workload.WORKLOAD_SCHEMA_V2)
                self.assertEqual(_problems(obj, stem), [])
                # Release mode still needs a native receipt (engine v0.8.0 timing evidence).
                self.assertEqual(
                    _problems(obj, stem, release=True),
                    ["content/workloads/%s.json: native.receipt must be set in release mode" % stem],
                )

    def test_unknown_key(self):
        obj = _source("cave-walk")
        obj["events"] = []
        self.assertProblem(_problems(obj), "unknown key 'events'")

    def test_unknown_workload_kind(self):
        obj = _source("cave-walk")
        obj["workload"] = "soak"
        self.assertProblem(_problems(obj), "workload must be one of")

    def test_preset_revision_range(self):
        obj = _source("cave-walk")
        obj["preset_revision"] = 10
        self.assertProblem(_problems(obj), "preset_revision must be an integer in [6, 9]")

    def test_camera_traversal_refuses_actions(self):
        obj = _source("surface-flight")
        obj["actions"] = [[120, "dig", 8, 12, 8, 8]]
        self.assertProblem(_problems(obj, "surface-flight"), "take no actions")

    def test_scripted_point_shape(self):
        obj = _source("cave-walk")
        obj["points"][0] = [8, 260, 8, 0, -60]
        self.assertProblem(_problems(obj), "[tick, x, y, z, yaw, pitch]")

    def test_unknown_action_name(self):
        obj = _source("cave-walk")
        obj["actions"][0][1] = "blast"
        self.assertProblem(_problems(obj), "name must be one of")

    def test_engine_rule_is_reported(self):
        obj = _source("cave-walk")
        obj["commit_and_bake"] = None
        self.assertProblem(_problems(obj), "needs commit_and_bake")

    def test_engine_reference_shape(self):
        obj = _source("cave-walk")
        obj["engine_reference"] = "../outside.traversal"
        self.assertProblem(_problems(obj), "engine_reference")

    def test_pending_requires_null_script(self):
        obj = _source("cave-walk")
        obj["status"] = "pending-discovery"
        obj["pins"]["content_identity"] = None
        self.assertProblem(_problems(obj, allow_pending=True), "must have points null")
        obj["points"] = obj["actions"] = obj["commit_and_bake"] = None
        self.assertEqual(_problems(obj, allow_pending=True), [])
        self.assertProblem(_problems(obj), "pending-discovery is not allowed")

    def test_emit_refuses_pending(self):
        obj = _source("cave-walk")
        obj["status"] = "pending-discovery"
        with self.assertRaises(workload.WorkloadError):
            workload.emit_text(obj, "cave-walk", _WHERE)

    def test_changed_source_no_longer_matches_committed_traversal(self):
        obj = _source("cave-walk")
        obj["actions"][-1][2] = 48
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "content" / "workloads" / "traversal").mkdir(parents=True)
            (root / "content" / "workloads" / "cave-walk.json").write_text(json.dumps(obj), encoding="utf-8")
            (root / "content" / "workloads" / "traversal" / "cave-walk.traversal").write_bytes(_CAVE_TEXT.encode("utf-8"))
            problems = validate_content.validate_tree(tmp, allow_pending=False, release=False)
        self.assertProblem(problems, "does not match the emitted source")

    def test_source_is_not_mutated_by_validation(self):
        obj = _source("edited-world-tour")
        before = copy.deepcopy(obj)
        _problems(obj, "edited-world-tour")
        self.assertEqual(obj, before)


class PresetPinTests(unittest.TestCase):
    """The workload pins equal the identities of the engine revision 9 preset fixtures."""

    def test_pins_match_engine_rev9_presets(self):
        for stem, preset_file in (
            ("surface-flight", "engine-default-preset-rev9.json"),
            ("edited-world-tour", "engine-default-preset-rev9.json"),
            ("cave-walk", "engine-cave_dense-preset-rev9.json"),
        ):
            with self.subTest(stem=stem):
                preset = identity.loads_strict((_FIXTURES / preset_file).read_bytes().decode("utf-8"))
                self.assertEqual(preset["schema_rev"], _source(stem)["preset_revision"])
                self.assertEqual(identity.preset_identity(preset), _source(stem)["pins"]["preset_identity"])


if __name__ == "__main__":
    unittest.main()
