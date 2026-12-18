"""Engine compatibility fixtures (#5): normalisation, capture tool and validator."""

import copy
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib import engine_compat as ec  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import engine_compat as vc  # noqa: E402
import capture_engine_compat  # noqa: E402
import validate_content  # noqa: E402

REVISION = "0123456789abcdef0123456789abcdef01234567"

FAKE_SERVER = textwrap.dedent('''\
    import json, os, sys
    args = sys.argv[1:]
    value = lambda flag: args[args.index(flag) + 1]
    out = value("--artifact")
    root = value("--root")
    assert os.path.isdir(os.path.join(root, "data")), "runtime root has no data"
    assert os.path.isdir(os.path.join(root, "worlds", "saves")), "no save directory"
    world = "%016x" % (os.getpid() if os.environ.get("FAKE_DIVERGE") else 42)
    subs = {"terrain": "00000000000000a1", "ecology": "00000000000000b2"}
    run = {"ok": True, "world_hash": world, "sub_hashes": dict(subs, plants="0"),
           "entity_count_start": 3, "entity_count_end": 3, "world_id": "w-%d" % os.getpid(),
           "ticks_executed": 90, "frames_executed": 90, "chunks_streamed": 12,
           "simulated_seconds": 3.0, "wall_seconds": 1.0 / os.getpid(),
           "autosave_passes": 0, "autosave_writes": 0,
           "shutdown_save": {"chunks_total": 4, "chunks_dirty": 1, "chunks_saved": 1,
                             "saved": True}}
    if "--populated-continuation" in args:
        point = {"tick": 45, "next_id": 7, "ecology": "00000000000000c3",
                 "projection": {"creatures": [{"x": 511.75, "hunger": 0.00001}]}}
        branch = {"initial": point, "checkpoint": point, "final": point, "events": []}
        doc = {"schema": "luminumbra.populated_continuation.v1", "tick_rate_hz": 30,
               "ticks": 90, "uninterrupted": branch, "continued": dict(branch, restored=point)}
    else:
        doc = {"schema": "luminumbra.server_tick.v1", "generated_by": "x", "preset": "default",
               "seed": "1337", "tick_rate_hz": 30.0, "ticks_requested": 90,
               "surface_radius": 4, "collision_radius": 2, "runs": [run, dict(run)],
               "world_hash": world, "world_hash_replay": world, "sub_hashes": subs,
               "sub_hashes_replay": subs, "sub_hashes_match": True,
               "entity_count_start": 3, "entity_count_end": 3,
               "entity_count_start_replay": 3, "entity_count_end_replay": 3,
               "deterministic": True, "passed": True,
               "main_wait_ms": {"p50": 1.0 / os.getpid()}}
        if "--sim-budget" in args:
            doc["sim_budget"] = {"schema": "luminumbra.sim_budget.v2", "work_replay_match": True,
                                 "stages": [{"name": "creatures", "samples": 2, "work_total": 5,
                                             "work_trace": [{"tick": 1, "work": 2},
                                                            {"tick": 2, "work": 3}],
                                             "duration_ms": {"p50": 0.5}}]}
        if os.environ.get("FAKE_NEW_MEMBER"):
            doc["brand_new_member"] = 1
    with open(out, "w") as handle:
        json.dump(doc, handle)
''')


def _smoke_artifact():
    run = {"ok": True, "world_hash": "00000000000000aa", "sub_hashes": {"terrain": "1"},
           "entity_count_start": 0, "entity_count_end": 0, "world_id": "abc",
           "ticks_executed": 90, "frames_executed": 90, "chunks_streamed": 9,
           "simulated_seconds": 3.0, "wall_seconds": 0.25, "autosave_passes": 0,
           "autosave_writes": 0, "shutdown_save": {"saved": True}}
    return {"schema": "luminumbra.server_tick.v1", "generated_by": "luminumbra_server_app",
            "preset": "default", "seed": "1337", "tick_rate_hz": 30.0, "ticks_requested": 90,
            "surface_radius": 4, "collision_radius": 2, "runs": [run, copy.deepcopy(run)],
            "world_hash": "00000000000000aa", "world_hash_replay": "00000000000000aa",
            "sub_hashes": {"terrain": "1"}, "sub_hashes_replay": {"terrain": "1"},
            "sub_hashes_match": True, "entity_count_start": 0, "entity_count_end": 0,
            "entity_count_start_replay": 0, "entity_count_end_replay": 0,
            "deterministic": True, "passed": True,
            "main_wait_ms": {"p50": 0.1, "total": 2.5},
            "sim_budget": {"schema": "luminumbra.sim_budget.v2", "work_replay_match": True,
                           "stages": [{"name": "wind", "samples": 3, "work_total": 6,
                                       "work_trace": [{"tick": 4, "work": 1},
                                                      {"tick": 5, "work": 2},
                                                      {"tick": 6, "work": 3}],
                                       "duration_ms": {"p50": 0.01}}]}}


class NormaliseTests(unittest.TestCase):
    def test_smoke_drops_timing_and_local_values(self):
        observed = ec.normalise_smoke(_smoke_artifact())
        self.assertNotIn("main_wait_ms", observed)
        self.assertNotIn("generated_by", observed)
        for run in observed["runs"]:
            self.assertNotIn("wall_seconds", run)
            self.assertNotIn("world_id", run)
            self.assertEqual(run["simulated_seconds"], 3)
        stage = observed["sim_budget"]["stages"][0]
        self.assertNotIn("duration_ms", stage)
        self.assertEqual(stage["work_trace"], {"first_tick": 4, "work": [1, 2, 3]})
        self.assertEqual(observed["tick_rate_hz"], 30)

    def test_smoke_refuses_unknown_members_and_failures(self):
        artifact = _smoke_artifact()
        artifact["new_member"] = 1
        with self.assertRaisesRegex(ec.CompatError, "new_member"):
            ec.normalise_smoke(artifact)
        artifact = _smoke_artifact()
        artifact["runs"][0]["new_run_member"] = 1
        with self.assertRaisesRegex(ec.CompatError, "new_run_member"):
            ec.normalise_smoke(artifact)
        for flag in ("deterministic", "passed"):
            artifact = _smoke_artifact()
            artifact[flag] = False
            with self.assertRaises(ec.CompatError):
                ec.normalise_smoke(artifact)
        artifact = _smoke_artifact()
        artifact["schema"] = "luminumbra.server_tick.v2"
        with self.assertRaisesRegex(ec.CompatError, "schema"):
            ec.normalise_smoke(artifact)
        artifact = _smoke_artifact()
        artifact["runs"].pop()
        with self.assertRaisesRegex(ec.CompatError, "replay"):
            ec.normalise_smoke(artifact)

    def test_fractions_become_exact_strings(self):
        self.assertEqual(ec._clean({"a": 0.00001, "b": 1.5, "c": [2.0]}, "x"),
                         {"a": "0.00001", "b": "1.5", "c": [2]})
        with self.assertRaises(ec.CompatError):
            ec._clean(float("nan"), "x")

    def test_non_consecutive_traces_stay_lists(self):
        trace = [{"tick": 1, "work": 1}, {"tick": 3, "work": 2}]
        self.assertEqual(ec._clean(trace, "x"), trace)

    def test_continuation_and_heavy_verdicts(self):
        point = {"tick": 1}
        branch = {"initial": point, "checkpoint": point, "final": point, "events": []}
        doc = {"schema": "luminumbra.populated_continuation.v1", "tick_rate_hz": 30, "ticks": 90,
               "uninterrupted": branch, "continued": dict(branch, restored=point)}
        self.assertEqual(ec.normalise_continuation(doc)["ticks"], 90)
        broken = copy.deepcopy(doc)
        broken["continued"]["final"] = {"tick": 2}
        with self.assertRaisesRegex(ec.CompatError, "final"):
            ec.normalise_continuation(broken)
        heavy = {"schema": "luminumbra.server_tick_heavy.v1", "world_id": "x",
                 "roundtrip_match": True, "resim_match": True, "settle_contract_ok": True,
                 "passed": True}
        self.assertNotIn("world_id", ec.normalise_heavy(heavy))
        heavy["resim_match"] = False
        with self.assertRaisesRegex(ec.CompatError, "resim_match"):
            ec.normalise_heavy(heavy)

    def test_compare_reports_paths(self):
        self.assertEqual(ec.compare({"a": [1, 2]}, {"a": [1, 2]}), [])
        diffs = ec.compare({"a": [1, 2], "b": 1}, {"a": [1, 3], "c": 1})
        self.assertEqual(diffs, ["observed.a[1]: expected 2, got 3",
                                 "observed.b: missing (expected 1)",
                                 "observed.c: unexpected 1"])
        self.assertEqual(ec.compare(1, True), ["observed: expected 1, got true"])

    def test_config_positions(self):
        keys = [{"enum": "Sim%s" % k, "section": "sim", "residency": "hashed", "json_name": k}
                for k in ec.SIM_KEYS]
        keys.append({"enum": "RenderTaau", "section": "render", "residency": "excluded",
                     "json_name": "taau"})
        params = [{"enum": "P", "owner": "Simecology", "json_name": "rate", "type": "scalar",
                   "default": 0.05},
                  {"enum": "Q", "owner": "Simerosion", "json_name": "dir", "type": "vec3",
                   "default": [0.0, 1, 0.25]}]
        raw = json.dumps({"keys": keys, "params": params}).encode()
        doc = ec.config_positions(raw, REVISION)
        self.assertEqual(doc["hash_order"], ["sim.%s" % k for k in ec.SIM_KEYS])
        owners = {k["key"]: k["proposed_owner"] for k in doc["keys"]}
        self.assertEqual(owners["sim.ecology"], "game")
        self.assertEqual(owners["sim.erosion"], "engine")
        self.assertEqual(owners["render.taau"], "unassigned")
        self.assertEqual(doc["params"][0]["default"], "0.05")
        self.assertEqual(doc["params"][1]["default"], ["0.0", "1", "0.25"])
        self.assertEqual(vc.validate_config(
            "%s/%s" % (ec.FIXTURE_DIR, ec.CONFIG_NAME), doc, Context("/", False, False)), [])
        with self.assertRaisesRegex(ec.CompatError, "simulation keys"):
            ec.config_positions(json.dumps({"keys": keys[1:], "params": []}).encode(), REVISION)


class CaptureToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.engine = base / "engine"
        (self.engine / "data").mkdir(parents=True)
        (self.engine / "worlds" / "atlas" / "presets").mkdir(parents=True)
        (self.engine / "worlds" / "atlas" / "presets" / "default.json").write_text("{}")
        schema = self.engine / ec.CONFIG_SOURCE
        schema.parent.mkdir(parents=True)
        keys = [{"enum": k, "section": "sim", "residency": "hashed", "json_name": k}
                for k in ec.SIM_KEYS]
        schema.write_text(json.dumps({"keys": keys, "params": []}))
        if os.name == "nt":
            # Windows cannot run a shebang script; launch it through a batch wrapper.
            script = base / "fake_server.py"
            script.write_text(FAKE_SERVER, encoding="utf-8", newline="\n")
            self.server = base / "fake_server.cmd"
            self.server.write_text('@"%s" -I "%s" %%*\r\n' % (sys.executable, script),
                                   encoding="utf-8", newline="")
        else:
            self.server = base / "fake_server"
            self.server.write_text("#!%s -I\n%s" % (sys.executable, FAKE_SERVER),
                                   encoding="utf-8", newline="\n")
            self.server.chmod(self.server.stat().st_mode | stat.S_IXUSR)
        self.out = base / "repo" / ec.FIXTURE_DIR
        self.base = base

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, work, *extra):
        argv = ["--server", str(self.server), "--engine-root", str(self.engine),
                "--engine-revision", REVISION, "--work", str(self.base / work),
                "--out", str(self.out)] + list(extra)
        with patch("sys.stdout"), patch("sys.stderr"):
            return capture_engine_compat.main(argv)

    def test_capture_then_check_then_validate(self):
        self.assertEqual(self._run("w1"), 0)
        names = sorted(p.name for p in self.out.iterdir())
        self.assertEqual(names, sorted([n + ".json" for n in ec.CASES] +
                                       [ec.CONFIG_NAME, ec.INDEX_NAME]))
        off = json.loads((self.base / "w1" / "systems-off.json").read_text())
        self.assertEqual(off, ec.all_sim_off_config())
        fixture = json.loads((self.out / "populated-continuation.json").read_text())
        point = fixture["observed"]["continued"]["restored"]
        self.assertEqual(point["projection"]["creatures"][0]["hunger"], "0.00001")
        self.assertEqual(self._run("w2", "--check"), 0)
        self.assertEqual(self._run("w3", "--check", "--cases", "populated"), 0)

        repo = self.base / "repo"
        problems = validate_content.validate_tree(str(repo), True, False)
        self.assertEqual(problems, [])

        # A committed observation that the engine no longer reproduces is drift.
        fixture = json.loads((self.out / "populated.json").read_text())
        fixture["observed"]["entity_count_end"] = 99
        fixture["observed_sha256"] = ec.sha256_hex(ec.canonical_bytes(fixture["observed"]))
        (self.out / "populated.json").write_bytes(ec.canonical_bytes(fixture))
        self.assertEqual(self._run("w4", "--check"), 1)
        problems = validate_content.validate_tree(str(repo), True, False)
        self.assertTrue(any("sha256 for populated.json" in p for p in problems), problems)

    def test_capture_refuses_disagreeing_processes(self):
        with patch.dict(os.environ, {"FAKE_DIVERGE": "1"}):
            self.assertEqual(self._run("w"), 1)
        self.assertFalse(self.out.exists())

    def test_capture_refuses_unknown_members(self):
        with patch.dict(os.environ, {"FAKE_NEW_MEMBER": "1"}):
            self.assertEqual(self._run("w"), 1)
        self.assertFalse(self.out.exists())

    def test_argument_checks(self):
        self.assertEqual(self._run("w", "--cases", "populated"), 1)
        argv = ["--server", str(self.server), "--engine-root", str(self.engine),
                "--engine-revision", "HEAD", "--work", str(self.base / "w"),
                "--out", str(self.out)]
        with patch("sys.stdout"), patch("sys.stderr"):
            self.assertEqual(capture_engine_compat.main(argv), 1)
        self.assertEqual(self._run("w5", "--check", "--cases", "nope"), 1)
        (self.base / "w6" / "populated" / "a").mkdir(parents=True)
        self.assertEqual(self._run("w6", "--check", "--cases", "populated"), 1)


class CommittedFixtureTests(unittest.TestCase):
    """The committed fixtures pass the validator; tampering is caught."""

    def setUp(self):
        self.dir = ROOT / ec.FIXTURE_DIR

    def _load(self, name):
        raw = (self.dir / name).read_bytes()
        return raw, json.loads(raw)

    def _check(self, name, obj, raw=None):
        schemas, _ = discover()
        path = "%s/%s" % (ec.FIXTURE_DIR, name)
        raw = ec.canonical_bytes(obj) if raw is None else raw
        return schemas[obj["schema"]](path, obj, Context(str(ROOT), True, False, raw=raw))

    def test_registered(self):
        schemas, _ = discover()
        self.assertIs(schemas[ec.RUN_SCHEMA], vc.validate_run)
        self.assertIs(schemas[ec.CONFIG_SCHEMA], vc.validate_config)
        self.assertIs(schemas[ec.INDEX_SCHEMA], vc.validate_index)

    def test_committed_fixtures_validate(self):
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertIn(ec.INDEX_NAME, names)
        for name in names:
            raw, obj = self._load(name)
            self.assertEqual(self._check(name, obj, raw), [], name)

    def test_every_case_is_committed_with_its_definition(self):
        _, index = self._load(ec.INDEX_NAME)
        files = {f["file"] for f in index["fixtures"]}
        self.assertEqual(files, {n + ".json" for n in ec.CASES} | {ec.CONFIG_NAME})
        for case in ec.CASES:
            _, obj = self._load(case + ".json")
            self.assertEqual(obj["arguments"], ec.case_arguments(case))
            self.assertEqual(obj["engine"], index["engine"])

    def test_tampering_is_reported(self):
        raw, obj = self._load("populated.json")
        bad = copy.deepcopy(obj)
        bad["observed"]["world_hash_replay"] = "f" * 16
        self.assertTrue(any("observed_sha256" in p for p in self._check("populated.json", bad)))
        bad = copy.deepcopy(obj)
        bad["observed"]["runs"][0]["wall_seconds"] = 1
        problems = self._check("populated.json", bad)
        self.assertTrue(any("wall-clock" in p for p in problems), problems)
        bad = copy.deepcopy(obj)
        bad["observed"]["preset"] = "/".join(["", "srv", "preset"])
        self.assertTrue(any("local path" in p for p in self._check("populated.json", bad)))
        bad = copy.deepcopy(obj)
        bad["arguments"] = bad["arguments"][:-1]
        self.assertTrue(any("arguments" in p for p in self._check("populated.json", bad)))
        self.assertTrue(any("canonical" in p for p in
                            self._check("populated.json", obj, raw + b"\n")))
        bad = copy.deepcopy(obj)
        bad["observed"]["sim_budget"]["work_replay_match"] = False
        bad["observed_sha256"] = ec.sha256_hex(ec.canonical_bytes(bad["observed"]))
        self.assertTrue(any("work_replay_match" in p
                            for p in self._check("populated.json", bad)))

    def test_continuation_verdict_is_rechecked(self):
        _, obj = self._load("populated-continuation.json")
        bad = copy.deepcopy(obj)
        bad["observed"]["continued"]["events"] = ["x"]
        bad["observed_sha256"] = ec.sha256_hex(ec.canonical_bytes(bad["observed"]))
        problems = self._check("populated-continuation.json", bad)
        self.assertTrue(any("continued.events" in p for p in problems), problems)

    def test_config_owners_follow_the_plan(self):
        _, obj = self._load(ec.CONFIG_NAME)
        bad = copy.deepcopy(obj)
        for key in bad["keys"]:
            if key["key"] == "sim.ecology":
                key["proposed_owner"] = "engine"
        self.assertTrue(any("proposed_owner" in p for p in self._check(ec.CONFIG_NAME, bad)))
        bad = copy.deepcopy(obj)
        bad["hash_order"].reverse()
        self.assertTrue(any("hash_order" in p for p in self._check(ec.CONFIG_NAME, bad)))


if __name__ == "__main__":
    unittest.main()
