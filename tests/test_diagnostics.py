"""Game commands, widgets, inspectors and capture context manifest."""

import copy
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import diagnostics  # noqa: E402

PENDING = Context(str(ROOT), True, False)
STRICT = Context(str(ROOT), False, False)


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / diagnostics.DIAGNOSTICS_PATH).read_bytes())

    def command(self, doc, name):
        return next(row for row in doc["commands"] if row["name"] == name)

    def refused(self, doc, fragment):
        with self.assertRaises(SchemaError) as caught:
            diagnostics.check_diagnostics(doc, PENDING)
        self.assertIn(fragment, str(caught.exception))

    def test_shipping_manifest_and_registry(self):
        schemas, _ = discover()
        self.assertIs(schemas[diagnostics.DIAGNOSTICS_SCHEMA], diagnostics.validate_diagnostics)
        self.assertEqual(diagnostics.validate_diagnostics(diagnostics.DIAGNOSTICS_PATH, self.doc, PENDING), [])
        problems = diagnostics.validate_diagnostics(diagnostics.DIAGNOSTICS_PATH, self.doc, STRICT)
        self.assertIn("pending-engine-seam is not allowed", problems[0])
        self.assertLessEqual(len(self.doc["inspectors"]), diagnostics.MAX_PANELS)

    def test_command_names(self):
        for name, fragment in (("help.game", "engine command root"), ("render.farm", "engine command root"),
                               ("weather.set", "namespace must be one of"), ("farm", "namespaced command name"),
                               ("farm..inspect", "namespaced command name"), (".farm", "namespaced command name"),
                               ("farm.inspect.", "namespaced command name"), ("farm.in spect", "namespaced command name"),
                               ("farm." + "x" * 128, "namespaced command name")):
            with self.subTest(name=name):
                doc = copy.deepcopy(self.doc)
                self.command(doc, "farm.inspect")["name"] = name
                self.refused(doc, fragment)

    def test_command_fields(self):
        cases = (
            (lambda c: c.__setitem__("authority", "server"), "authority"),
            (lambda c: c.__setitem__("entry_points", []), "nonempty list"),
            (lambda c: c.__setitem__("entry_points", ["menu"]), "unknown entry point"),
            (lambda c: c.__setitem__("description", "x" * 4097), "exceeds 4096 bytes"),
            (lambda c: c.__setitem__("description", "x" * 4000 + "y" * 80), "exceed 4096 bytes"),
            (lambda c: c.__setitem__("arguments", [{"name": "a", "type": "bool"}] * 17), "at most 16"),
        )
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.doc)
                mutate(self.command(doc, "creature.labels"))
                self.refused(doc, fragment)

    def test_argument_rules(self):
        cases = (
            ([{"name": "x", "type": "int"}], "type"),
            ([{"name": "x", "type": "float"}], "minimum and maximum"),
            ([{"name": "x", "type": "float", "minimum": 2, "maximum": 1}], "minimum <= maximum"),
            ([{"name": "x", "type": "float", "minimum": True, "maximum": 1}], "minimum <= maximum"),
            ([{"name": "x", "type": "bool", "minimum": 0, "maximum": 1}], "only float arguments"),
            ([{"name": "x", "type": "enum"}], "choices: requires a list"),
            ([{"name": "x", "type": "enum", "choices": []}], "nonempty list"),
            ([{"name": "x", "type": "enum", "choices": ["a b"]}], "one console argument"),
            ([{"name": "x", "type": "enum", "choices": ["a", "a"]}], "duplicate entry"),
            ([{"name": "x", "type": "string", "choices": ["a"]}], "only enum arguments"),
            ([{"name": "x", "type": "bool", "optional": True}, {"name": "y", "type": "bool"}], "cannot follow"),
            ([{"name": "x", "type": "bool"}, {"name": "x", "type": "string"}], "duplicate argument"),
            ([{"name": "x", "type": "bool", "optional": 1}], "requires a boolean"),
        )
        for arguments, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.doc)
                self.command(doc, "creature.labels")["arguments"] = arguments
                self.refused(doc, fragment)
        doc = copy.deepcopy(self.doc)
        self.command(doc, "creature.labels")["arguments"] = [
            {"name": "scale", "type": "float", "minimum": Decimal("0.5"), "maximum": 4},
            {"name": "mode", "type": "enum", "choices": ["all", "nearest"], "optional": True}]
        diagnostics.check_diagnostics(doc, PENDING)

    def test_widget_rules(self):
        doc = copy.deepcopy(self.doc)
        doc["widgets"][0]["presentation"] = "window"
        self.refused(doc, "presentation")
        doc = copy.deepcopy(self.doc)
        doc["widgets"][0].update(presentation="action_only", default_visible=True)
        self.refused(doc, "no panel to show")
        doc = copy.deepcopy(self.doc)
        doc["widgets"][0]["id"] = "player.state"
        self.refused(doc, "outside the game namespaces")
        legacy = [row["id"] for row in self.doc["widgets"] if row["id"] in diagnostics.LEGACY_WIDGET_IDS]
        self.assertEqual(legacy, ["world.creature_labels"])

    def test_inspector_rules(self):
        doc = copy.deepcopy(self.doc)
        doc["inspectors"][0]["metrics"] = doc["inspectors"][0]["metrics"] * 5
        self.refused(doc, "requires 1..8 metrics")
        doc = copy.deepcopy(self.doc)
        doc["inspectors"][0]["metrics"].append(copy.deepcopy(doc["inspectors"][0]["metrics"][0]))
        self.refused(doc, "duplicate metric")
        doc = copy.deepcopy(self.doc)
        doc["inspectors"][0]["title"] = "t" * 81
        self.refused(doc, "exceeds 80 bytes")
        doc = copy.deepcopy(self.doc)
        doc["inspectors"][0]["metrics"][0]["max_age_frames"] = -1
        self.refused(doc, "unsigned integer")
        doc = copy.deepcopy(self.doc)
        template = doc["inspectors"][0]
        doc["inspectors"] = [dict(copy.deepcopy(template), id="farm.panel_%d" % n) for n in range(9)]
        self.refused(doc, "at most 8 entries")

    def test_capture_context_rules(self):
        doc = copy.deepcopy(self.doc)
        private = next(row for row in doc["capture_context"] if row["privacy"] == "private_world")
        private["default_included"] = True
        self.refused(doc, "explicit inclusion")
        doc = copy.deepcopy(self.doc)
        doc["capture_context"][0]["privacy"] = "secret"
        self.refused(doc, "privacy")

    def test_sorted_and_unique(self):
        doc = copy.deepcopy(self.doc)
        doc["commands"].reverse()
        self.refused(doc, "must be sorted by id")
        doc = copy.deepcopy(self.doc)
        doc["capture_context"].append(copy.deepcopy(doc["capture_context"][-1]))
        self.refused(doc, "duplicate id")


if __name__ == "__main__":
    unittest.main()
