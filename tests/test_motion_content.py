"""Motion-history fixture and reset-trigger contracts; no rendering or native capture."""

import contextlib
import copy
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError, loads_document  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import motion  # noqa: E402
import motion_history_plan  # noqa: E402
import validate_content  # noqa: E402

ENGINE_HISTORY = """enum class HistoryReset {
    FirstVisibility,
    Reuse,
    MeshChange,
    SkeletonChange,
    Teleport,
    CameraCut,
    Resize,
    RenderScaleChange,
    WindowModeChange,
    DeviceReset
};
"""


def _doc(path):
    return loads_document((ROOT / path).read_text(encoding="utf-8"))


def _engine_fixtures(names=motion.ENGINE_FIXTURES, frames=7, reset=3):
    rows = "".join('    Fixture{"%s", Scene::X},\n' % name for name in names)
    return ("inline constexpr std::array kFixtures{\n%s};\ninline constexpr int kFrameCount = %d;\n"
            "inline constexpr int kResetFrame = %d;\n" % (rows, frames, reset))


class MotionContentTests(unittest.TestCase):
    def setUp(self):
        self.ids = motion._reference_ids(str(ROOT))
        self.fixtures = _doc(motion.FIXTURES_PATH)
        self.triggers = _doc(motion.TRIGGERS_PATH)
        self.exercised = motion.check_fixtures(self.fixtures, self.ids)

    def fixture(self, doc, fixture_id):
        return next(row for row in doc["fixtures"] if row["id"] == fixture_id)

    def fixtures_problem(self, doc):
        with self.assertRaises(SchemaError) as caught:
            motion.check_fixtures(doc, self.ids)
        return str(caught.exception)

    def triggers_problem(self, doc, **kwargs):
        with self.assertRaises(SchemaError) as caught:
            motion.check_triggers(doc, self.exercised, **kwargs)
        return str(caught.exception)

    def test_registry_and_shipping_tree(self):
        schemas, _ = discover()
        self.assertIs(schemas[motion.FIXTURES_SCHEMA], motion.validate_fixtures)
        self.assertIs(schemas[motion.TRIGGERS_SCHEMA], motion.validate_triggers)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])
        motion.check_triggers(self.triggers, self.exercised)
        for reason in motion.REASONS:
            self.assertTrue(any(reason in reasons for reasons in self.exercised.values()), reason)

    def test_misplaced_documents_and_pending_mode(self):
        ctx = Context(str(ROOT), True, False)
        self.assertIn("must live at", motion.validate_fixtures("content/other.json", self.fixtures, ctx)[0])
        self.assertIn("must live at", motion.validate_triggers("content/other.json", self.triggers, ctx)[0])
        for strict in (Context(str(ROOT), False, False), Context(str(ROOT), True, True)):
            problems = motion.validate_triggers(motion.TRIGGERS_PATH, self.triggers, strict)
            self.assertIn("pending the owner's native capture window", problems[0])
        self.assertIn("pending", self.triggers_problem(self.triggers, release=True))

    def test_each_single_change_derives_one_engine_reason(self):
        base = copy.deepcopy(self.fixture(self.fixtures, "avatar-walk")["base"])
        cases = {
            "first_visibility": ({"visible": False}, {"visible": True}),
            "reuse": ({}, {"entity": 9}),
            "mesh_change": ({}, {"mesh": "other-mesh"}),
            "skeleton_change": ({}, {"skeleton": "other-rig"}),
            "teleport": ({}, {"root_mm": [2001, 0, 0]}),
            "camera_cut": ({}, {"camera": "cinematic"}),
            "resize": ({}, {"output_size": [2560, 1440]}),
            "render_scale_change": ({}, {"render_size": [640, 360]}),
            "window_mode_change": ({}, {"window_mode": "borderless"}),
            "device_reset": ({}, {"device_epoch": 7}),
        }
        self.assertEqual(sorted(cases), sorted(motion.REASONS))
        for reason, (before, after) in cases.items():
            previous = dict(base, **before)
            current = dict(previous, **after)
            self.assertEqual(motion.derive_resets(previous, current, 2000), [reason], reason)
        self.assertEqual(motion.derive_resets(base, dict(base, root_mm=[2000, 0, 0]), 2000), [])
        self.assertEqual(motion.derive_resets(dict(base, visible=True), dict(base, visible=False), 2000), [])
        both = dict(base, output_size=[2560, 1440], render_size=[960, 540])
        self.assertEqual(motion.derive_resets(base, both, 2000), ["resize"])
        world = dict(base, world="world-b")
        self.assertEqual(motion.derive_resets(base, world, 2000), ["teleport", "camera_cut"])

    def test_authored_resets_must_match_the_script(self):
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-respawn-teleport")["resets"][3] = []
        self.assertIn("do not match the scripted change", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "window-resize")["resets"][3] = ["render_scale_change", "resize"]
        self.assertIn("HistoryReset order", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["frames"][4]["root_mm"] = [50000, 0, 0]
        self.assertIn("do not match", self.fixtures_problem(doc))

    def test_issue_shapes(self):
        doc = copy.deepcopy(self.fixtures)
        walk = self.fixture(doc, "avatar-walk")
        walk["frames"][2]["camera"] = "photo"
        walk["resets"][2] = ["camera_cut"]
        self.assertIn("continuous", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["engine_reference"] = "teleport"
        self.assertIn("non-reset engine scene", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        cut = self.fixture(doc, "camera-cut-photo-mode")
        cut["frames"][2]["camera"] = "photo"
        cut["resets"][2], cut["resets"][3] = ["camera_cut"], []
        self.assertIn("frame 3 only", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "camera-cut-photo-mode")["engine_reference"] = "resize"
        self.assertIn("fixture's reset reasons", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        idle = self.fixture(doc, "avatar-idle-breathe")
        idle["frames"] = [{} for _ in range(7)]
        self.assertIn("must move", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["expect_gameplay_hash_change"] = True
        self.assertIn("never changes gameplay", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        doc["fixtures"] = [row for row in doc["fixtures"] if row["id"] != "rigid-item-toss"]
        self.assertIn("avatar, rigid and wildlife", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        doc["fixtures"] = [row for row in doc["fixtures"] if row["id"] != "device-reset"]
        self.assertIn("no fixture exercises device_reset", self.fixtures_problem(doc))

    def test_subject_and_state_rules(self):
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "wildlife-grovestrider-walk")["base"]["subject"]["id"] = "unknown_beast"
        self.assertIn("pinned engine inventory", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "rigid-item-toss")["base"]["subject"]["id"] = "missing-item"
        self.assertIn("rigid subjects must name an item", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["base"]["skeleton"] = None
        self.assertIn("skinned motion requires", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["base"]["render_size"] = [2560, 1440]
        self.assertIn("must not exceed", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["frames"][1]["speed"] = 3
        self.assertIn("unknown key 'speed'", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        self.fixture(doc, "avatar-walk")["frames"].pop()
        self.assertIn("exactly 7 frames", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        doc["engine_revision"] = "0" * 40
        self.assertIn("pinned engine motion contract", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        doc["frame_count"] = 8
        self.assertIn("kFrameCount", self.fixtures_problem(doc))
        doc = copy.deepcopy(self.fixtures)
        doc["fixtures"].reverse()
        self.assertIn("sorted by id", self.fixtures_problem(doc))

    def test_trigger_catalogue_rules(self):
        doc = copy.deepcopy(self.triggers)
        doc["triggers"] = [row for row in doc["triggers"] if row["id"] != "graphics-device-lost"]
        self.assertIn("no gameplay trigger maps to device_reset", self.triggers_problem(doc))
        doc = copy.deepcopy(self.triggers)
        doc["triggers"][0]["scope"] = "all"
        self.assertIn("must be 'set'", self.triggers_problem(doc))
        doc = copy.deepcopy(self.triggers)
        row = next(r for r in doc["triggers"] if r["id"] == "avatar-respawn")
        row["fixture"] = "window-resize"
        self.assertIn("fixture exercises", self.triggers_problem(doc))
        doc = copy.deepcopy(self.triggers)
        doc["triggers"][1]["fixture"] = "no-such-fixture"
        self.assertIn("must name a fixture", self.triggers_problem(doc))
        doc = copy.deepcopy(self.triggers)
        doc["triggers"][0]["native_evidence"] = "capture.json"
        self.assertIn("must be null", self.triggers_problem(doc))
        doc = copy.deepcopy(self.triggers)
        doc["triggers"][0]["native_status"] = "accepted"
        self.assertIn("no accepted state", self.triggers_problem(doc))
        gaps = [r["id"] for r in self.triggers["triggers"] if r["engine_gap"] is not None]
        self.assertEqual(gaps, ["world-replacement"])

    def test_plan_is_deterministic_and_checks_engine_contract(self):
        first = motion_history_plan.build_plan(str(ROOT))
        second = motion_history_plan.build_plan(str(ROOT))
        self.assertEqual(first, second)
        self.assertEqual(len(first["fixtures"]), len(self.fixtures["fixtures"]))
        teleport = next(f for f in first["fixtures"] if f["id"] == "avatar-respawn-teleport")
        self.assertEqual([frame["resets"] for frame in teleport["frames"]][3], ["teleport"])
        with tempfile.TemporaryDirectory() as engine:
            rendering = os.path.join(engine, "src", "luminumbra_client", "rendering")
            os.makedirs(rendering)

            def write(history, fixtures):
                with open(os.path.join(rendering, "RenderHistory.h"), "w", encoding="utf-8") as handle:
                    handle.write(history)
                with open(os.path.join(rendering, "MotionFixtures.h"), "w", encoding="utf-8") as handle:
                    handle.write(fixtures)

            write(ENGINE_HISTORY, _engine_fixtures())
            motion.verify_engine_contract(engine)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(motion_history_plan.main(["--root", str(ROOT), "--engine-root", engine]), 0)
            self.assertIn(first["fixtures_sha256"], out.getvalue())
            write(ENGINE_HISTORY.replace("    DeviceReset\n", "    DeviceReset,\n    WorldReplace\n"),
                  _engine_fixtures())
            with self.assertRaises(SchemaError):
                motion.verify_engine_contract(engine)
            write(ENGINE_HISTORY, _engine_fixtures(names=motion.ENGINE_FIXTURES[:-1]))
            with self.assertRaises(SchemaError):
                motion.verify_engine_contract(engine)
            write(ENGINE_HISTORY, _engine_fixtures(frames=8))
            with self.assertRaises(SchemaError):
                motion.verify_engine_contract(engine)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(motion_history_plan.main(["--root", os.path.join(str(ROOT), "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
