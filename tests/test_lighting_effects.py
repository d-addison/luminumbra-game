"""v0.9.0 lighting tiers and proposed aether effects.

The real documents must pass; each mutation must be refused with the named
reason. Nothing here is approved or accepted: the owner approves the aether art
and field mapping, and timing belongs to engine v0.8.0.
"""

import copy
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError, load_json_file  # noqa: E402
from validators import discover  # noqa: E402
from validators import lighting_effects as le  # noqa: E402
import validate_content  # noqa: E402

TIERS = ROOT / le.TIERS_PATH
EFFECTS = ROOT / le.EFFECTS_PATH


def by_id(rows, row_id):
    return next(row for row in rows if row["id"] == row_id)


class RealDocumentsTest(unittest.TestCase):
    def test_registered_and_tree_passes(self):
        schemas, _ = discover()
        self.assertIn(le.TIERS_SCHEMA, schemas)
        self.assertIn(le.EFFECTS_SCHEMA, schemas)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])

    def test_nothing_is_approved_or_accepted(self):
        effects = load_json_file(EFFECTS)
        self.assertEqual(effects["status"], "proposed")
        self.assertTrue(all(value is None for value in effects["approvals"].values()))
        self.assertIsNone(effects["costs"])
        for doc in (load_json_file(TIERS), effects):
            for scene in doc["scenes"]:
                self.assertNotEqual(scene["status"], "accepted", scene["id"])
                self.assertIsNone(scene["evidence"])

    def test_floor_tier_is_pure_raster(self):
        low = by_id(load_json_file(TIERS)["tiers"], "low")
        self.assertFalse(low["rt"])
        self.assertNotIn("rt", low["features"].values())


class LightingTiersTest(unittest.TestCase):
    def doc(self):
        return copy.deepcopy(load_json_file(TIERS))

    def refused(self, doc, reason):
        with self.assertRaisesRegex(SchemaError, reason):
            le.check_tiers(doc, str(ROOT))

    def tier(self, doc, tier_id):
        return by_id(doc["tiers"], tier_id)

    def test_tier_ids_follow_engine(self):
        doc = self.doc()
        doc["tiers"].reverse()
        self.refused(doc, "must be exactly")
        doc = self.doc()
        doc["engine_contract"]["tier_issue"] = "d-addison/luminumbra#1"
        self.refused(doc, "tier ids follow")

    def test_rt_only_on_rt_tier_with_an_rt_path(self):
        doc = self.doc()
        self.tier(doc, "high")["features"]["sun-shadows"] = "rt"
        self.refused(doc, "only used on an RT tier")
        doc = self.doc()
        self.tier(doc, "ultra-rt")["features"]["local-lights"] = "rt"
        self.refused(doc, "has no RT path")

    def test_required_feature_never_off(self):
        doc = self.doc()
        self.tier(doc, "low")["features"]["sun-shadows"] = "off"
        self.refused(doc, "a required feature is never off")
        doc = self.doc()
        del self.tier(doc, "high")["features"]["volumetrics"]
        self.refused(doc, "must give a mode for every feature")

    def test_fallbacks_are_explicit_and_lower(self):
        doc = self.doc()
        self.tier(doc, "ultra-rt")["notify_on_fallback"] = False
        self.refused(doc, "never silently refused")
        doc = self.doc()
        self.tier(doc, "high")["fallback_tier"] = "ultra-rt"
        self.refused(doc, "must name a lower tier")
        doc = self.doc()
        high = self.tier(doc, "high")
        high["rt"] = True
        high["required_capabilities"] = ["ray-queries"]
        self.refused(doc, "an RT tier falls back to a raster tier")
        doc = self.doc()
        self.tier(doc, "low")["fallback_tier"] = "high"
        self.refused(doc, "nothing to fall back to")
        doc = self.doc()
        self.tier(doc, "ultra-rt")["required_capabilities"] = []
        self.refused(doc, "names the capabilities it needs")

    def test_floor_tier(self):
        doc = self.doc()
        self.tier(doc, "low")["floor_hardware"] = []
        self.refused(doc, "only the floor tier names floor hardware")
        doc = self.doc()
        doc["colour_reference_tier"] = "ultra-rt"
        self.refused(doc, "judged against the raster floor tier")

    def test_feature_states(self):
        doc = self.doc()
        by_id(doc["features"], "sun-shadows")["rt"]["blockers"] = []
        self.refused(doc, "a pending RT path names blockers")
        doc = self.doc()
        by_id(doc["features"], "volumetrics")["raster"]["engine_source"] = "src/elsewhere.h"
        self.refused(doc, "must be one of engine_contract.sources")
        doc = self.doc()
        doc["status"] = "pending-native-capture"
        doc["blockers"] = []
        self.refused(doc, "still pending engine work")

    def test_scenes(self):
        doc = self.doc()
        doc["scenes"] = [s for s in doc["scenes"] if "foliage" not in s["aspects"]]
        self.refused(doc, "no scene exercises foliage")
        doc = self.doc()
        doc["scenes"][0]["tiers"] = ["high", "ultra-rt"]
        self.refused(doc, "keeps the raster baseline")
        doc = self.doc()
        doc["scenes"][0]["captures"] = ["baseline-image"]
        self.refused(doc, "captures: must be")
        doc = self.doc()
        doc["scenes"][0]["source"] = {"kind": "game-workload", "ref": "content/workloads/missing.json"}
        self.refused(doc, "does not exist")
        doc = self.doc()
        doc["scenes"][0]["status"] = "accepted"
        doc["scenes"][0]["blockers"] = []
        self.refused(doc, "evidence: not an object")

    def test_timing_bar_refused(self):
        doc = self.doc()
        self.tier(doc, "low")["target_fps"] = 60
        self.refused(doc, "timing bars belong to engine v0.8.0")


class AetherEffectsTest(unittest.TestCase):
    def doc(self):
        return copy.deepcopy(load_json_file(EFFECTS))

    def refused(self, doc, reason):
        with self.assertRaisesRegex(SchemaError, reason):
            le.check_effects(doc, str(ROOT))

    def effect(self, doc, effect_id):
        return by_id(doc["effects"], effect_id)

    def test_engine_stays_independent_of_aether(self):
        doc = self.doc()
        self.effect(doc, "aether-motes")["adapter"] = "engine-surface-glow-tap"
        self.refused(doc, "engine stays independent of aether")
        doc = self.doc()
        by_id(doc["adapters"], "engine-surface-glow-tap").update({"state": "available", "blockers": []})
        self.refused(doc, "is legacy-engine-named, not available")
        doc = self.doc()
        self.effect(doc, "aether-motes")["interim_adapter"] = "field-to-render"
        self.refused(doc, "must be null or an existing engine path")

    def test_no_blanket_whitening(self):
        doc = self.doc()
        self.effect(doc, "aether-motes")["colour_rgb"] = [Decimal("0.9"), Decimal("0.9"), Decimal("0.95")]
        self.refused(doc, "too close to white")
        doc = self.doc()
        self.effect(doc, "aether-motes")["colour_rgb"] = [Decimal("0.95"), Decimal("0.5"), Decimal("0.4")]
        self.refused(doc, "leans blue-violet")
        doc = self.doc()
        self.effect(doc, "aether-crystals")["surface_scope"] = "all-surfaces"
        self.refused(doc, "only emissive materials respond")
        doc = self.doc()
        doc["accessibility"]["non_emissive_colour"] = "tinted"
        self.refused(doc, "natural material colour is preserved")

    def test_concentration_mapping(self):
        doc = self.doc()
        self.effect(doc, "aether-motes")["mapping"]["energy"] = "brightness"
        self.refused(doc, "concentration maps to")
        doc = self.doc()
        self.effect(doc, "aether-motes")["response_curve"] = [Decimal("0.2"), 0, 0, 0, 1]
        self.refused(doc, "no concentration shows no effect")
        doc = self.doc()
        self.effect(doc, "aether-motes")["response_curve"] = [0, Decimal("0.5"), Decimal("0.4"), 1, 1]
        self.refused(doc, "must not decrease")
        doc = self.doc()
        self.effect(doc, "aether-motes")["response_curve"] = [0, 1]
        self.refused(doc, "requires 5 points")

    def test_accessibility(self):
        doc = self.doc()
        self.effect(doc, "aether-motes")["pulse_hz"] = 4
        self.refused(doc, "requires a number from 0 to 3")
        doc = self.doc()
        doc["accessibility"]["max_pulse_hz"] = Decimal("0.4")
        self.refused(doc, "above accessibility.max_pulse_hz")
        doc = self.doc()
        self.effect(doc, "aether-currents")["reduced_motion"]["streak_aspect"] = 4
        self.refused(doc, "reduced motion draws no streaks")
        doc = self.doc()
        self.effect(doc, "aether-crystals")["reduced_motion"]["pulse_hz"] = Decimal("0.25")
        self.refused(doc, "reduced motion stops pulsing")
        doc = self.doc()
        doc["accessibility"]["reduced_motion_setting"] = False
        self.refused(doc, "always lower intensity and reduce motion")

    def test_budgets(self):
        doc = self.doc()
        self.effect(doc, "aether-motes")["budget"]["instances"] = 3000
        self.refused(doc, "exceed the game share")
        doc = self.doc()
        doc["game_share"]["instances"] = 8192
        self.refused(doc, "fit the ambient share per visible biome")
        doc = self.doc()
        doc["engine_contract"]["particle_limits"]["max_emitters"] = 512
        self.refused(doc, "must match the engine ParticlePass limits")
        doc = self.doc()
        self.effect(doc, "aether-currents")["max_streak_aspect"] = 20
        self.refused(doc, "requires a number from 1 to 16")
        doc = self.doc()
        self.effect(doc, "aether-crystals")["budget"]["instances"] = 10
        self.refused(doc, "a material effect spends no particles")

    def test_authority_is_presentation_only(self):
        doc = self.doc()
        doc["authority"]["feeds_hash"] = True
        self.refused(doc, "never feed a hash")

    def test_approval_and_acceptance(self):
        doc = self.doc()
        doc["status"] = "approved"
        self.refused(doc, "names every owner decision")
        doc = self.doc()
        doc["blockers"].remove("d-addison/luminumbra#2474")
        self.refused(doc, "missing d-addison/luminumbra#2474")
        doc = self.doc()
        scene = doc["scenes"][0]
        scene["status"] = "pending-native-capture"
        scene["blockers"] = []
        le.check_effects(doc, str(ROOT))
        doc["scenes"][0]["field_states"] = ["high", "low"]
        self.refused(doc, "compares the field off")

    def test_timing_bar_refused(self):
        doc = self.doc()
        doc["game_share"]["frame_time_ms"] = 1
        self.refused(doc, "timing bars belong to engine v0.8.0")


if __name__ == "__main__":
    unittest.main()
