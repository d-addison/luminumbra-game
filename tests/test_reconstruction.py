"""v0.8.0 reconstruction/latency option catalogue and visual/input workloads.

The real documents must pass; each mutation must be refused with the named
reason. Nothing here measures anything: timing belongs to engine v0.8.0.
"""

import copy
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError, load_json_file  # noqa: E402
from validators import discover  # noqa: E402
from validators import reconstruction  # noqa: E402
import validate_content  # noqa: E402

OPTIONS = ROOT / reconstruction.OPTIONS_PATH
WORKLOADS = ROOT / reconstruction.WORKLOADS_PATH


def option(doc, option_id):
    return next(o for o in doc["options"] if o["id"] == option_id)


class RealDocumentsTest(unittest.TestCase):
    def test_registered_and_tree_passes(self):
        schemas, _ = discover()
        self.assertIn(reconstruction.OPTIONS_SCHEMA, schemas)
        self.assertIn(reconstruction.WORKLOADS_SCHEMA, schemas)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])

    def test_only_engine_supported_options_are_available(self):
        options = reconstruction.check_options(load_json_file(OPTIONS))
        live = sorted(name for name, row in options.items() if row["state"] != "unavailable")
        self.assertEqual(live, ["frame-cap", "render-scale", "taau", "vsync"])

    def test_nothing_is_accepted_yet(self):
        self.assertIsNone(load_json_file(OPTIONS)["evidence"])
        for row in load_json_file(WORKLOADS)["workloads"]:
            self.assertNotEqual(row["status"], "accepted", row["id"])
            self.assertIsNone(row["evidence"])


class OptionCatalogueTest(unittest.TestCase):
    def doc(self):
        return copy.deepcopy(load_json_file(OPTIONS))

    def refused(self, doc, reason):
        with self.assertRaisesRegex(SchemaError, reason):
            reconstruction.check_options(doc)

    def test_unavailable_option_cannot_be_on_or_sourced(self):
        doc = self.doc()
        option(doc, "fsr")["values"] = {"choices": [False, True]}
        self.refused(doc, "an unavailable option can only be off")
        doc = self.doc()
        option(doc, "fsr")["engine_source"] = "somewhere"
        self.refused(doc, "has no engine source")
        doc = self.doc()
        del option(doc, "fsr")["blockers"]
        self.refused(doc, "must name its blockers")

    def test_fallback_must_exist_and_be_live(self):
        doc = self.doc()
        option(doc, "fsr")["fallback"] = "xess"
        self.refused(doc, "must name an option that is not unavailable")
        doc = self.doc()
        option(doc, "fsr")["fallback"] = "nothing"
        self.refused(doc, "must name an option that is not unavailable")
        doc = self.doc()
        option(doc, "vsync")["fallback"] = "frame-cap"
        self.refused(doc, "only an unavailable option has a fallback")

    def test_available_option_cannot_depend_on_unavailable_prerequisite(self):
        doc = self.doc()
        row = option(doc, "dynamic-resolution")
        row.update({"state": "available", "engine_source": "x", "values": {"choices": [False, True]},
                    "fallback": None, "requires": [["fsr"]]})
        del row["blockers"]
        self.refused(doc, "would appear active while every prerequisite")

    def test_frame_generation_prerequisites(self):
        doc = self.doc()
        option(doc, "frame-generation")["requires"] = [["dlss-super-resolution", "fsr", "xess"]]
        self.refused(doc, "needs a latency any-of group")
        doc = self.doc()
        option(doc, "frame-generation")["requires"] = [["amd-anti-lag", "nvidia-reflex"]]
        self.refused(doc, "needs a reconstruction any-of group")

    def test_requirement_references_and_cycles(self):
        doc = self.doc()
        option(doc, "fsr")["requires"] = [["fsr"]]
        self.refused(doc, "is not another option")
        doc = self.doc()
        option(doc, "fsr")["requires"] = [["frame-generation"]]
        self.refused(doc, "requirement cycle")

    def test_native_baseline_is_full_scale_and_live(self):
        doc = self.doc()
        doc["native_baseline"]["render-scale"] = Decimal("0.67")
        self.refused(doc, "native rendering is full scale")
        doc = self.doc()
        doc["native_baseline"]["fsr"] = False
        self.refused(doc, "must be an option that is not unavailable")
        doc = self.doc()
        doc["native_baseline"]["frame-cap"] = 75
        self.refused(doc, "value is not selectable")

    def test_hardware_change_rules(self):
        doc = self.doc()
        doc["hardware_change"][0]["notify"] = False
        self.refused(doc, "always told")
        doc = self.doc()
        doc["hardware_change"].pop()
        self.refused(doc, "exactly one rule")

    def test_value_shapes(self):
        doc = self.doc()
        option(doc, "render-scale")["values"] = {"min": 1, "max": Decimal("0.5")}
        self.refused(doc, "min below max")
        doc = self.doc()
        option(doc, "frame-cap")["values"] = {"choices": [0, 0]}
        self.refused(doc, "duplicate choice")

    def test_timing_bar_refused(self):
        doc = self.doc()
        option(doc, "nvidia-reflex")["latency_ms"] = 10
        self.refused(doc, "timing bars belong to engine v0.8.0")


class WorkloadsTest(unittest.TestCase):
    def doc(self):
        return copy.deepcopy(load_json_file(WORKLOADS))

    def refused(self, doc, reason, root=ROOT):
        with self.assertRaisesRegex(SchemaError, reason):
            reconstruction.check_workloads(doc, str(root))

    def workload(self, doc, workload_id):
        return next(w for w in doc["workloads"] if w["id"] == workload_id)

    def option_set(self, doc, set_id):
        return next(s for s in doc["option_sets"] if s["id"] == set_id)

    def test_unavailable_request_forces_pending_engine_with_blockers(self):
        doc = self.doc()
        row = self.workload(doc, "cave-walk-occlusion")
        row["option_sets"] = ["native", "upscaled"]
        self.refused(doc, "so it is pending-engine")
        row["status"] = "pending-engine"
        row["blockers"] = ["d-addison/luminumbra#98"]
        self.refused(doc, "blockers: missing d-addison/luminumbra#97")

    def test_option_set_values_and_requirements(self):
        doc = self.doc()
        self.option_set(doc, "reduced-scale")["options"]["render-scale"] = Decimal("0.3")
        self.refused(doc, "value is not selectable")
        doc = self.doc()
        self.option_set(doc, "generated")["options"].pop("nvidia-reflex")
        self.refused(doc, "requires one of")
        doc = self.doc()
        self.option_set(doc, "upscaled")["options"]["fsr"] = False
        self.refused(doc, "only listed to request it")
        doc = self.doc()
        self.option_set(doc, "native")["options"]["taau"] = True
        self.refused(doc, "engine-fixed options are not requested")
        doc = self.doc()
        self.option_set(doc, "native")["options"]["sharpening"] = 1
        self.refused(doc, "not in content/rendering")

    def test_native_set_rules(self):
        doc = self.doc()
        self.option_set(doc, "native")["options"]["render-scale"] = Decimal("0.67")
        self.refused(doc, "render at scale 1.0")
        doc = self.doc()
        self.workload(doc, "edited-world-tour")["option_sets"] = ["reduced-scale"]
        self.refused(doc, "every runnable workload measures the native set")

    def test_aspect_coverage_and_sources(self):
        doc = self.doc()
        for row in doc["workloads"]:
            row["aspects"] = [a for a in row["aspects"] if a != "ui"] or ["water"]
        self.refused(doc, "no workload exercises ui")
        doc = self.doc()
        self.workload(doc, "cave-walk-occlusion")["source"]["ref"] = "content/workloads/missing.json"
        self.refused(doc, "does not exist")
        doc = self.doc()
        self.workload(doc, "cave-walk-occlusion")["source"]["ref"] = "content/workloads/../items/items.json"
        self.refused(doc, "must be a JSON file under")
        doc = self.doc()
        self.workload(doc, "temporal-stability")["source"]["ref"] = "made_up_smoke"
        self.refused(doc, "not an engine runtime scenario")

    def test_measurement_contract(self):
        doc = self.doc()
        doc["measurement_owner"] = "game"
        self.refused(doc, "belong to engine-v0.8.0")
        doc = self.doc()
        doc["measurements"].remove("input-response")
        self.refused(doc, "must measure input-response independently")
        doc = self.doc()
        doc["invariants"].remove("simulation-hash-unchanged")
        self.refused(doc, "must include simulation-hash-unchanged")
        doc = self.doc()
        doc["workloads"][0]["target_fps"] = 120
        self.refused(doc, "timing bars belong to engine v0.8.0")

    def test_accepted_workload_needs_evidence(self):
        doc = self.doc()
        self.workload(doc, "edited-world-tour")["status"] = "accepted"
        self.refused(doc, "evidence: not an object")

    def test_missing_catalogue_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / reconstruction.WORKLOADS_PATH
            dest.parent.mkdir(parents=True)
            shutil.copyfile(WORKLOADS, dest)
            problems = validate_content.validate_tree(tmp, True, False)
        self.assertEqual(len(problems), 1)
        self.assertIn("cannot read content/rendering/reconstruction-latency.json", problems[0])


if __name__ == "__main__":
    unittest.main()
