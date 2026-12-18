"""Scene-set rows as engine far-horizon station manifests (luminumbra.farlod_stations.v1)."""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib import stations  # noqa: E402
from lumlib.schema import load_json_file  # noqa: E402
from validators import Context  # noqa: E402
from validators import scene  # noqa: E402
import scene_stations  # noqa: E402

SCENE_PATH = "content/scenes/distant-world.json"
# The accepted row and manifest of the engine reader test (test/client/FarHorizonStations_test.cpp).
ENGINE_ROW = '{"name":"cave-1","kind":"deep-interior","pose":{"x":4,"y":-48,"z":-8,"yaw":-90,"pitch":0}}'


def engine_manifest(rows):
    return ('{"schema":"luminumbra.farlod_stations.v1","world_preset":"cave_dense","seed":424242,"stations":['
            + rows + "]}")


def manifest(count=1, **pose):
    row = {"name": "s-0", "kind": "deep-interior",
           "pose": dict({"x": 4, "y": -48, "z": -8, "yaw": -90, "pitch": 0}, **pose)}
    rows = []
    for index in range(count):
        item = copy.deepcopy(row)
        item["name"] = "s-%d" % index
        rows.append(item)
    return {"schema": stations.MANIFEST_SCHEMA, "world_preset": "cave_dense", "seed": 424242, "stations": rows}


def discovered(scene_set, poses):
    """Return a copy of the scene set with the given rows discovered at the given poses."""
    result = copy.deepcopy(scene_set)
    for _, row in stations.scene_rows(result):
        if row["id"] in poses:
            row["pose"] = poses[row["id"]]
            row["status"] = scene.STATUS_DISCOVERED
    return result


POSE = {"x": Decimal("12.5"), "y": Decimal("-40.25"), "z": 7, "yaw": Decimal("-90.0"), "pitch": Decimal("-5.5")}
LEVEL = {"x": 0, "y": Decimal("81.8"), "z": 0, "yaw": 0, "pitch": 0}


class EngineReaderParityTests(unittest.TestCase):
    def parse(self, text):
        return stations.parse_manifest(text.encode("utf-8"), "cave_dense", 424242)

    def test_engine_accepted_manifest_parses(self):
        obj = self.parse(engine_manifest(ENGINE_ROW))
        self.assertEqual(obj["stations"][0]["pose"], {"x": 4, "y": -48, "z": -8, "yaw": -90, "pitch": 0})

    def test_engine_rejected_inputs_are_refused(self):
        texts = ["", engine_manifest(""), engine_manifest(ENGINE_ROW + "," + ENGINE_ROW),
                 engine_manifest(ENGINE_ROW) + "{}"]
        for before, after in (("cave-1", "elevated"), ("cave-1", "../bad"), ("deep-interior", "invented"),
                              ("-48", "true"), ("-48", "8388607.75"), ("deep-interior", "horizon-16km"),
                              ("-90", "180"), ("-48", '2,"y":-48'), ("424242", "17"),
                              ("cave_dense", "default")):
            texts.append(engine_manifest(ENGINE_ROW).replace(before, after, 1))
        for text in texts:
            with self.subTest(text=text):
                with self.assertRaises(stations.StationError):
                    self.parse(text)

    def test_pose_domain_boundaries(self):
        for pose in ({"yaw": -180}, {"yaw": Decimal("179.5")}, {"pitch": 89}, {"pitch": -89},
                     {"x": 8388608}, {"x": -8388608}, {"y": Decimal("1048576.5")}):
            with self.subTest(valid=pose):
                stations.check_manifest(manifest(**pose))
        for pose in ({"yaw": 180}, {"yaw": Decimal("-180.5")}, {"pitch": Decimal("89.5")}, {"pitch": -90},
                     {"x": 8388609}, {"z": float("inf")}, {"z": float("nan")}, {"x": Decimal("8388607.75")},
                     {"x": True}, {"x": None}, {"x": "1"}):
            with self.subTest(invalid=pose):
                with self.assertRaises(stations.StationError):
                    stations.check_manifest(manifest(**pose))
        level = manifest()
        level["stations"][0]["kind"] = "horizon-16km"
        level["stations"][0]["pose"].update(yaw=0, pitch=0)
        stations.check_manifest(level)
        for field in ("yaw", "pitch"):
            tilted = copy.deepcopy(level)
            tilted["stations"][0]["pose"][field] = 1
            with self.assertRaisesRegex(stations.StationError, "level"):
                stations.check_manifest(tilted)

    def test_shape_counts_names_and_seed(self):
        stations.check_manifest(manifest(stations.MAX_STATIONS))
        for broken in (manifest(stations.MAX_STATIONS + 1), dict(manifest(), extra=1),
                       {k: v for k, v in manifest().items() if k != "seed"}):
            with self.assertRaises(stations.StationError):
                stations.check_manifest(broken)
        obj = manifest()
        obj["stations"][0]["extra"] = 1
        with self.assertRaises(stations.StationError):
            stations.check_manifest(obj)
        obj = manifest()
        del obj["stations"][0]["pose"]["pitch"]
        with self.assertRaises(stations.StationError):
            stations.check_manifest(obj)
        for name in ("a" * stations.MAX_NAME_BYTES, "a_b-9", "9"):
            obj = manifest()
            obj["stations"][0]["name"] = name
            stations.check_manifest(obj)
        for name in ("a" * (stations.MAX_NAME_BYTES + 1), "", "-a", "_a", "A", "a b", "a.b", "a/b", 7,
                     *stations.FIXED_VIEWS):
            obj = manifest()
            obj["stations"][0]["name"] = name
            with self.subTest(name=name):
                with self.assertRaises(stations.StationError):
                    stations.check_manifest(obj)
        for seed, valid in ((0, True), (stations.MAX_SEED, True), (stations.MAX_SEED + 1, False),
                            (-1, False), (True, False), (424242.0, False)):
            obj = manifest()
            obj["seed"] = seed
            with self.subTest(seed=seed):
                if valid:
                    stations.check_manifest(obj)
                else:
                    with self.assertRaises(stations.StationError):
                        stations.check_manifest(obj)

    def test_byte_and_depth_limits(self):
        raw = (json.dumps(manifest()) + "\n").encode()
        stations.parse_manifest(raw[:-1] + b" " * (stations.MAX_MANIFEST_BYTES - len(raw)) + b"\n")
        with self.assertRaisesRegex(stations.StationError, "bytes"):
            stations.parse_manifest(raw + b" " * stations.MAX_MANIFEST_BYTES)
        deep = manifest()
        deep["stations"][0]["pose"]["x"] = [[[[[[1]]]]]]
        with self.assertRaisesRegex(stations.StationError, "nesting"):
            stations.parse_manifest(json.dumps(deep).encode())
        with self.assertRaises(stations.StationError):
            stations.parse_manifest(b"\xff")


class SceneSetManifestTests(unittest.TestCase):
    def setUp(self):
        self.scene_set = load_json_file(ROOT / SCENE_PATH)

    def test_every_scene_row_has_exactly_one_engine_kind(self):
        ids = [spec[0] for spec in scene.STATIONS + scene.CONTROLS + scene.COVERAGE]
        self.assertEqual(sorted(ids), sorted(stations.ROW_KINDS))
        self.assertTrue(set(stations.ROW_KINDS.values()) <= set(stations.KINDS))
        self.assertEqual(stations.ROW_KINDS["horizon-16km"], "horizon-16km")
        self.assertEqual(stations.ROW_KINDS["tunnel-interior"], "deep-interior")

    def test_worlds_and_pending_rows_are_refused(self):
        worlds = stations.worlds(self.scene_set)
        self.assertEqual(worlds, [("cave_dense", 424242), ("default", 424242),
                                  ("mountains", 424242), ("archipelago", 424242)])
        for preset, seed in worlds:
            with self.subTest(preset=preset):
                with self.assertRaisesRegex(stations.StationError, "pending native discovery"):
                    stations.build_manifest(self.scene_set, preset, seed)
        with self.assertRaisesRegex(stations.StationError, "no scene-set row"):
            stations.build_manifest(self.scene_set, "flat_lands", 424242)

    def test_discovery_placed_kinds_only_plan_on_engine_discovery_presets(self):
        # #30: engine discovery places the arch on cave_dense only, so the arch row lives there.
        planned = stations.plan(self.scene_set, "cave_dense", 424242)
        self.assertIn(("arch-8km", "arch", None), planned)
        self.assertEqual(stations.DISCOVERY_PRESETS, {"mouth": ("cave_dense", "default"), "arch": ("cave_dense",)})
        for row_id, preset in (("arch-8km", "caverns"), ("arch-8km", "default"), ("cave-mouth-2km", "mountains")):
            moved = copy.deepcopy(self.scene_set)
            for _, row in stations.scene_rows(moved):
                if row["id"] == row_id:
                    row["preset"] = preset
            with self.subTest(row=row_id, preset=preset):
                with self.assertRaisesRegex(stations.StationError, "placed by engine discovery only on"):
                    stations.plan(moved, preset, 424242)

    def test_partial_discovery_still_refuses_the_world(self):
        partial = discovered(self.scene_set, {"tunnel-interior": POSE, "cave-mouth-2km": POSE})
        with self.assertRaisesRegex(stations.StationError, "cave-opening"):
            stations.build_manifest(partial, "cave_dense", 424242)

    def test_discovered_world_emits_an_engine_readable_manifest(self):
        full = discovered(self.scene_set, {"horizon-16km": LEVEL, "empty-tile": POSE, "default": POSE})
        obj = stations.build_manifest(full, "default", 424242)
        self.assertEqual([(row["name"], row["kind"]) for row in obj["stations"]],
                         [("horizon-16km", "horizon-16km"), ("empty-tile", "coverage"), ("default", "coverage")])
        raw = stations.manifest_bytes(obj)
        self.assertTrue(raw.endswith(b"}\n"))
        self.assertEqual(stations.parse_manifest(raw, "default", 424242), obj)
        self.assertEqual(obj["stations"][1]["pose"], {"x": 12.5, "y": -40.25, "z": 7, "yaw": -90.0, "pitch": -5.5})

    def test_scene_validator_refuses_poses_the_engine_would_refuse(self):
        ctx = Context(str(ROOT), True, False)
        good = discovered(self.scene_set, {"horizon-16km": LEVEL, "tunnel-interior": POSE})
        self.assertEqual(scene.check_scene_set(SCENE_PATH, good, ctx), [])
        for row_id, pose, fragment in (("horizon-16km", dict(LEVEL, yaw=Decimal("10.0")), "level"),
                                       ("tunnel-interior", dict(POSE, pitch=90), "pitch"),
                                       ("tunnel-interior", dict(POSE, yaw=180), "yaw"),
                                       ("tunnel-interior", dict(POSE, x=Decimal("8388607.75")), "float32")):
            bad = discovered(self.scene_set, {row_id: pose})
            with self.subTest(row=row_id, fragment=fragment):
                problems = scene.check_scene_set(SCENE_PATH, bad, ctx)
                self.assertEqual(len(problems), 1)
                self.assertIn(fragment, problems[0])


class CommandLineTests(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scene_stations.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_list_emit_and_check(self):
        code, out, _ = self.run_main(["list", "--root", str(ROOT)])
        self.assertEqual(code, 0)
        self.assertIn("cave_dense seed 424242: tunnel-interior=deep-interior", out)
        self.assertIn("(3 pending)", out)
        code, out, err = self.run_main(["emit", "--root", str(ROOT), "--preset", "cave_dense"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("pending native discovery", err)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "stations.json")
            with open(path, "wb") as handle:
                handle.write(engine_manifest(ENGINE_ROW).encode())
            code, out, _ = self.run_main(["check", path, "--preset", "cave_dense", "--seed", "424242"])
            self.assertEqual(code, 0)
            self.assertIn("ok (cave_dense seed 424242, 1 stations)", out)
            code, _, err = self.run_main(["check", path, "--preset", "default"])
            self.assertEqual(code, 1)
            self.assertIn("expected 'default'", err)


if __name__ == "__main__":
    unittest.main()
