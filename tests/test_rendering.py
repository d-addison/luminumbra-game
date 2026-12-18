"""v0.7.0 rendering-foundation data: graphics settings, scene acceptance and parity matrix.

The real documents must pass; each mutation below must be refused with the named
reason. Nothing here proves runtime behaviour: acceptance needs native captures.
"""

import copy
import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError, load_json_file  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import rendering  # noqa: E402
import validate_content  # noqa: E402

SETTINGS = ROOT / rendering.SETTINGS_PATH
SCENES = ROOT / rendering.SCENES_PATH
PARITY = ROOT / rendering.PARITY_PATH
SHA256 = "ab" * 32
SHA1 = "cd" * 20


def evidence(backend="gl", platform="linux-native"):
    return {"backend": backend, "capture_sha256": SHA256, "content_sha256": SHA256, "driver": "driver 1",
            "engine_revision": SHA1, "game_revision": SHA1, "hardware": "gpu 1", "platform": platform,
            "settings": "low"}


class RealDocumentsTest(unittest.TestCase):
    def test_registered_and_tree_passes(self):
        schemas, _ = discover()
        for schema in (rendering.SETTINGS_SCHEMA, rendering.SCENES_SCHEMA, rendering.PARITY_SCHEMA):
            self.assertIn(schema, schemas)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])

    def test_real_documents_pass_direct_checks(self):
        rendering.check_graphics_settings(load_json_file(SETTINGS))
        rendering.check_scene_acceptance(load_json_file(SCENES), str(ROOT))
        rendering.check_parity_matrix(load_json_file(PARITY), str(ROOT))

    def test_nothing_is_accepted_yet(self):
        self.assertEqual(load_json_file(SETTINGS)["evidence"], None)
        for scene in load_json_file(SCENES)["scenes"]:
            self.assertNotEqual(scene["status"], "accepted", scene["id"])
        self.assertEqual(load_json_file(PARITY)["cells"], [])

    def test_wrong_path_refused(self):
        ctx = Context(str(ROOT), True, False)
        problems = rendering.SCHEMAS[rendering.SETTINGS_SCHEMA]("content/x.json", load_json_file(SETTINGS), ctx)
        self.assertEqual(problems, ["content/x.json: must live at " + rendering.SETTINGS_PATH])


class _Mutation(unittest.TestCase):
    path = None

    def doc(self):
        return copy.deepcopy(load_json_file(self.path))

    def refused(self, doc, reason):
        with self.assertRaisesRegex(SchemaError, reason):
            self.check(doc)


class GraphicsSettingsTest(_Mutation):
    path = SETTINGS

    def check(self, doc):
        rendering.check_graphics_settings(doc)

    def preset(self, doc, preset_id):
        return next(p for p in doc["presets"] if p["id"] == preset_id)

    def test_override_outside_engine_range_refused(self):
        for key, value in (("render_scale", Decimal("0.4")), ("far_terrain_radius_m", 4000),
                           ("grass_density", Decimal("2.5"))):
            doc = self.doc()
            self.preset(doc, "vista")["overrides"][key] = value
            with self.subTest(key=key):
                self.refused(doc, "outside the engine range")

    def test_override_choice_and_unknown_key_refused(self):
        doc = self.doc()
        self.preset(doc, "vista")["overrides"]["shadow_resolution"] = 4096
        self.refused(doc, "must be one of")
        doc = self.doc()
        self.preset(doc, "vista")["overrides"]["msaa"] = 4
        self.refused(doc, "not an engine-overridable graphics key")
        doc = self.doc()
        self.preset(doc, "vista")["overrides"]["grass_enabled"] = 1
        self.refused(doc, "requires a boolean")

    def test_fade_order_is_checked_after_overrides(self):
        doc = self.doc()
        self.preset(doc, "vista")["overrides"]["grass_fade_start_m"] = 70
        self.refused(doc, "grass fade start must be below fade end")

    def test_redundant_override_refused(self):
        doc = self.doc()
        self.preset(doc, "vista")["overrides"]["shadow_resolution"] = 1536
        self.refused(doc, "repeats the base preset value")

    def test_base_presets_must_stay_unmodified(self):
        doc = self.doc()
        self.preset(doc, "low")["overrides"]["render_scale"] = Decimal("0.9")
        self.refused(doc, "must be the unmodified engine base preset")
        doc = self.doc()
        doc["presets"] = [p for p in doc["presets"] if p["id"] != "medium"]
        self.refused(doc, "missing 'medium'")

    def test_tier_gpu_must_match_engine_classifier(self):
        doc = self.doc()
        doc["hardware_tiers"][0]["reference_gpus"].append("RTX 3070")
        self.refused(doc, "not on the engine allowlist for low")
        doc = self.doc()
        doc["hardware_tiers"][3]["reference_gpus"] = ["RTX 3070"]
        self.refused(doc, "not on the engine allowlist")

    def test_every_classifier_gpu_is_covered(self):
        doc = self.doc()
        doc["hardware_tiers"][1]["reference_gpus"].remove("RTX 2060")
        self.refused(doc, "missing from every tier: RTX 2060")

    def test_tier_default_must_not_exceed_recommendation(self):
        doc = self.doc()
        doc["hardware_tiers"][0]["default_game_preset"] = "vista"
        self.refused(doc, "must not exceed the engine recommendation")

    def test_tier_order_and_lighting_tier(self):
        doc = self.doc()
        doc["hardware_tiers"].reverse()
        self.refused(doc, "strictly rising")
        doc = self.doc()
        doc["hardware_tiers"][3]["lighting_tier"] = "ultra-rt"
        self.refused(doc, "lighting tier ids are not defined yet")

    def test_unavailable_option_needs_blocker_and_no_section(self):
        doc = self.doc()
        backend = next(o for o in doc["options"] if o["id"] == "backend")
        del backend["blockers"]
        self.refused(doc, "must name its blockers")
        doc = self.doc()
        backend = next(o for o in doc["options"] if o["id"] == "backend")
        backend["section"] = "user.graphics"
        self.refused(doc, "never persisted")

    def test_available_option_cannot_name_blockers(self):
        doc = self.doc()
        doc["options"][0]["blockers"] = ["d-addison/luminumbra#94"]
        self.refused(doc, "must not name blockers")

    def test_engine_override_cannot_be_marked_unavailable(self):
        doc = self.doc()
        option = next(o for o in doc["options"] if o["id"] == "render_scale")
        option.update({"state": "unavailable", "section": None, "blockers": ["d-addison/luminumbra#94"]})
        self.refused(doc, "engine-overridable keys are available")

    def test_timing_bar_refused(self):
        doc = self.doc()
        doc["hardware_tiers"][0]["target_fps"] = 60
        self.refused(doc, "timing bars belong to engine v0.8.0")
        doc = self.doc()
        doc["presets"][0]["frame_time_ms"] = 16
        self.refused(doc, "timing bars belong to engine v0.8.0")

    def test_acceptance_needs_evidence(self):
        doc = self.doc()
        doc["status"] = "accepted"
        doc["blockers"] = []
        self.refused(doc, "evidence")
        doc = self.doc()
        doc["evidence"] = evidence()
        self.refused(doc, "must be null until the row is accepted")

    def test_pending_without_blocker_refused(self):
        doc = self.doc()
        doc["blockers"] = []
        self.refused(doc, "must name at least one blocker")

    def test_engine_revision_mirror_pinned(self):
        doc = self.doc()
        doc["engine_contract"]["preset_revision"] = 5
        self.refused(doc, "preset revision 4")


class SceneAcceptanceTest(_Mutation):
    path = SCENES

    def check(self, doc):
        rendering.check_scene_acceptance(doc, str(ROOT))

    def scene(self, doc, scene_id):
        return next(s for s in doc["scenes"] if s["id"] == scene_id)

    def test_unknown_engine_vocabulary_refused(self):
        cases = (
            ("engine_scenario", "made_up_smoke", "not an engine runtime scenario"),
            ("verdict_checks", ["frame_health", "made_up", "run_complete"], "unknown value 'made_up'"),
            ("forbidden_flags", ["MADE_UP"], "unknown value 'MADE_UP'"),
            ("physical_materials", ["granite"], "unknown value 'granite'"),
            ("finish_classes", ["clearcoat"], "unknown value 'clearcoat'"),
            ("graphics_presets", ["potato"], "unknown value 'potato'"),
        )
        for key, value, reason in cases:
            doc = self.doc()
            self.scene(doc, "material-palette-noon")[key] = value
            with self.subTest(key=key):
                self.refused(doc, reason)

    def test_sweep_labels_checked(self):
        doc = self.doc()
        self.scene(doc, "water-shore-noon")["labels"]["weather"] = "fog"
        self.refused(doc, "not a world_visual_sweep label")
        doc = self.doc()
        self.scene(doc, "weather-precipitation")["labels"] = {"time": "noon"}
        self.refused(doc, "only world_visual_sweep scenes take sweep labels")
        doc = self.doc()
        del self.scene(doc, "water-shore-noon")["labels"]
        self.refused(doc, "labels")

    def test_required_verdicts(self):
        doc = self.doc()
        self.scene(doc, "water-visual")["verdict_checks"] = ["frame_health"]
        self.refused(doc, "must include run_complete")

    def test_distant_station_must_exist(self):
        doc = self.doc()
        self.scene(doc, "long-view-far-ladder")["distant_stations"] = ["horizon-64km"]
        self.refused(doc, "unknown value 'horizon-64km'")
        doc = self.doc()
        self.scene(doc, "water-visual")["distant_stations"] = ["horizon-16km"]
        self.refused(doc, "only long-view scenes")

    def test_pending_engine_scene_names_blockers(self):
        doc = self.doc()
        self.scene(doc, "material-refractive-glass")["blockers"] = []
        self.refused(doc, "must name at least one blocker")
        doc = self.doc()
        self.scene(doc, "water-visual")["blockers"] = ["d-addison/luminumbra#95"]
        self.refused(doc, "only a pending-engine row may name blockers")
        doc = self.doc()
        self.scene(doc, "material-refractive-glass")["blockers"] = ["luminumbra#2743"]
        self.refused(doc, "must be an issue reference")

    def test_acceptance_needs_full_evidence(self):
        doc = self.doc()
        self.scene(doc, "water-visual")["status"] = "accepted"
        self.refused(doc, "evidence: not an object")
        doc = self.doc()
        row = self.scene(doc, "water-visual")
        row["status"] = "accepted"
        row["evidence"] = evidence()
        self.check(doc)
        row["evidence"]["capture_sha256"] = "x"
        self.refused(doc, "requires 64 lowercase hex")

    def test_every_category_needed(self):
        doc = self.doc()
        doc["scenes"] = [s for s in doc["scenes"] if s["category"] != "water"]
        self.refused(doc, "no water scene")

    def test_timing_bar_refused(self):
        doc = self.doc()
        self.scene(doc, "water-visual")["settle_seconds"] = 5
        self.refused(doc, "timing bars belong to engine v0.8.0")


class ParityMatrixTest(_Mutation):
    path = PARITY

    def check(self, doc):
        rendering.check_parity_matrix(doc, str(ROOT))

    def test_backend_rules(self):
        doc = self.doc()
        doc["backends"][1]["blockers"] = []
        self.refused(doc, "must name at least one blocker")
        doc = self.doc()
        doc["backends"][0]["id"] = "d3d12"
        self.refused(doc, "engine RHI backend name")
        doc = self.doc()
        doc["backends"].reverse()
        self.refused(doc, "in that order")

    def test_unknown_references_refused(self):
        doc = self.doc()
        doc["compositions"][0]["scenes"] = ["no-such-scene"]
        self.refused(doc, "unknown value 'no-such-scene'")
        doc = self.doc()
        doc["ui_flows"][0]["documents"] = ["inventory.rml"]
        self.refused(doc, "unknown value 'inventory.rml'")
        doc = self.doc()
        doc["ui_flows"][-1]["documents"] = ["hud.rml"]
        self.refused(doc, "only RmlUi flows name documents")

    def test_ids_must_not_collide(self):
        doc = self.doc()
        doc["ui_flows"][0]["id"] = "terrain"
        self.refused(doc, "must not collide")

    def test_cells_require_shipping_backend_and_evidence(self):
        doc = self.doc()
        doc["cells"] = [{"backend": "vulkan", "platform": "linux-native", "target": "terrain",
                         "status": "accepted", "evidence": evidence("vulkan")}]
        self.refused(doc, "backend is not shipping")
        doc = self.doc()
        doc["cells"] = [{"backend": "gl", "platform": "linux-native", "target": "terrain",
                         "status": "accepted", "evidence": evidence()}]
        self.check(doc)
        doc["cells"][0]["evidence"]["platform"] = "windows-native"
        self.refused(doc, "backend and platform must match")
        doc["cells"][0]["evidence"]["platform"] = "linux-native"
        doc["cells"].append(copy.deepcopy(doc["cells"][0]))
        self.refused(doc, "duplicate cell")

    def test_accepted_matrix_requires_every_cell(self):
        doc = self.doc()
        doc["status"] = "accepted"
        doc["blockers"] = []
        self.refused(doc, "accepted requires every backend, platform and target cell")


class CrossFileTest(unittest.TestCase):
    def test_missing_sibling_reported_through_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "content" / "rendering"
            dest.mkdir(parents=True)
            shutil.copyfile(PARITY, dest / "parity-matrix.json")
            problems = validate_content.validate_tree(tmp, True, False)
        self.assertEqual(len(problems), 1)
        self.assertIn("cannot read content/rendering/scene-acceptance.json", problems[0])

    def test_scene_presets_follow_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            for rel in (rendering.SETTINGS_PATH, rendering.SCENES_PATH, rendering.DISTANT_SCENES_PATH):
                dest = Path(tmp) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / rel, dest)
            settings = json.loads((Path(tmp) / rendering.SETTINGS_PATH).read_text("utf-8"))
            settings["presets"] = [p for p in settings["presets"] if p["id"] != "vista"]
            (Path(tmp) / rendering.SETTINGS_PATH).write_text(json.dumps(settings, indent=2) + "\n", "utf-8", newline="\n")
            with self.assertRaisesRegex(SchemaError, "unknown value 'vista'"):
                rendering.check_scene_acceptance(load_json_file(Path(tmp) / rendering.SCENES_PATH), tmp)


if __name__ == "__main__":
    unittest.main()
