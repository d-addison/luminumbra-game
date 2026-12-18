"""Game screen manifest: shape, input policy and pending status."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import ui_screens  # noqa: E402

PENDING = Context(str(ROOT), True, False)
STRICT = Context(str(ROOT), False, False)


class UiScreensTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / ui_screens.SCREENS_PATH).read_bytes())

    def screen(self, doc, screen_id):
        return next(row for row in doc["screens"] if row["id"] == screen_id)

    def refused(self, doc, fragment):
        with self.assertRaises(SchemaError) as caught:
            ui_screens.check_screens(doc, PENDING)
        self.assertIn(fragment, str(caught.exception))

    def test_shipping_manifest_and_registry(self):
        schemas, _ = discover()
        self.assertIs(schemas[ui_screens.SCREENS_SCHEMA], ui_screens.validate_screens)
        self.assertEqual(ui_screens.validate_screens(ui_screens.SCREENS_PATH, self.doc, PENDING), [])
        ids = [row["id"] for row in self.doc["screens"]]
        self.assertEqual(len(ids), 10)
        self.assertIn("hud", ids)
        self.assertEqual(self.screen(self.doc, "hud")["input"]["cursor"], "captured")

    def test_pending_needs_allow_pending(self):
        problems = ui_screens.validate_screens(ui_screens.SCREENS_PATH, self.doc, STRICT)
        self.assertEqual(len(problems), 1)
        self.assertIn("pending-engine-seam is not allowed", problems[0])

    def test_wrong_path_refused(self):
        problems = ui_screens.validate_screens("content/ui/other.json", self.doc, PENDING)
        self.assertIn("must live at", problems[0])

    def test_status_rules(self):
        doc = copy.deepcopy(self.doc)
        doc["blocked_by"] = []
        self.refused(doc, "must name its engine blockers")
        doc = copy.deepcopy(self.doc)
        doc["status"] = "registered"
        self.refused(doc, "must be empty once registered")
        doc["blocked_by"] = []
        ui_screens.check_screens(doc, STRICT)
        doc = copy.deepcopy(self.doc)
        doc["blocked_by"] = ["luminumbra#76"]
        self.refused(doc, "d-addison/luminumbra#N")

    def test_mirrors_rules(self):
        doc = copy.deepcopy(self.doc)
        doc["mirrors"]["engine_revision"] = "HEAD"
        self.refused(doc, "40 lowercase hex")
        doc = copy.deepcopy(self.doc)
        doc["mirrors"]["sources"] = ["../outside.h"]
        self.refused(doc, "engine-relative posix paths")

    def test_screen_rules(self):
        cases = (
            (lambda s: s.__setitem__("document", "other.rml"), "document"),
            (lambda s: s.__setitem__("layer", "popup"), "layer"),
            (lambda s: s.__setitem__("title", "line\nbreak"), "control characters"),
            (lambda s: s.__setitem__("elements", ["a", "a"]), "duplicate entry"),
            (lambda s: s.__setitem__("elements", ["1bad"]), "not a valid element id"),
            (lambda s: s.__setitem__("host_services", ["network"]), "unknown service"),
            (lambda s: s.__setitem__("host_services", ["world_presets", "world_creation"]), "must be sorted"),
            (lambda s: s.__setitem__("back", "world_creation"), "cannot return to itself"),
            (lambda s: s.__setitem__("back", "missing"), "unknown screen"),
            (lambda s: s.__setitem__("extra", True), "unknown key"),
        )
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.doc)
                mutate(self.screen(doc, "world_creation"))
                self.refused(doc, fragment)

    def test_input_policy(self):
        doc = copy.deepcopy(self.doc)
        self.screen(doc, "pause")["input"]["cursor"] = "captured"
        self.refused(doc, "captured exactly when")
        doc = copy.deepcopy(self.doc)
        self.screen(doc, "hud")["input"]["cursor"] = "visible"
        self.refused(doc, "captured exactly when")
        doc = copy.deepcopy(self.doc)
        self.screen(doc, "hud")["input"]["owner"] = "developer"
        self.refused(doc, "owner")
        doc = copy.deepcopy(self.doc)
        hud = self.screen(doc, "hud")
        hud["input"]["text_entry"] = True
        self.refused(doc, "only rml_ui screens")
        doc = copy.deepcopy(self.doc)
        hud = self.screen(doc, "hud")
        hud["input"] = {"owner": "rml_ui", "cursor": "visible", "text_entry": False}
        self.refused(doc, "a hud layer")

    def test_duplicates_and_cycles(self):
        doc = copy.deepcopy(self.doc)
        doc["screens"].append(copy.deepcopy(self.screen(doc, "pause")))
        self.refused(doc, "duplicate screen id")
        doc = copy.deepcopy(self.doc)
        self.screen(doc, "photo_mode")["back"] = "codex"
        self.screen(doc, "codex")["back"] = "photo_mode"
        self.refused(doc, "cycle")
        doc = copy.deepcopy(self.doc)
        doc["screens"] = []
        self.refused(doc, "requires 1..")


if __name__ == "__main__":
    unittest.main()
