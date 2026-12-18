"""Rule composition against the pinned engine SystemConfig inventory."""

import copy
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError, load_json_bytes  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import rules_composition as rules  # noqa: E402
import pin_engine_config  # noqa: E402

PENDING = Context(str(ROOT), True, False)
STRICT = Context(str(ROOT), False, False)
FIXTURE = ROOT / "tests/fixtures/rules/contrasting-composition.json"
REVISION = "a" * 40


def config_schema(keys, params):
    return json.dumps({"$schema_version": 1, "keys": keys, "params": params}).encode("utf-8")


class RulesCompositionTests(unittest.TestCase):
    def setUp(self):
        self.inventory, self.index = rules.load_config_inventory(ROOT)
        self.doc = load_json_bytes((ROOT / rules.COMPOSITION_PATH).read_bytes())

    def check(self, doc, root=None):
        return rules.check_composition(doc, self.inventory, self.index, root=root, ctx=PENDING)

    def refused(self, doc, fragment, root=None):
        with self.assertRaises(SchemaError) as caught:
            self.check(doc, root)
        self.assertIn(fragment, str(caught.exception))

    def test_shipping_manifest_and_registry(self):
        schemas, _ = discover()
        self.assertIs(schemas[rules.COMPOSITION_SCHEMA], rules.validate_composition)
        self.assertEqual(rules.validate_composition(rules.COMPOSITION_PATH, self.doc, PENDING), [])
        problems = rules.validate_composition(rules.COMPOSITION_PATH, self.doc, STRICT)
        self.assertIn("pending-engine-seam is not allowed", problems[0])
        # The shipping selection keeps every engine system on its shipping value.
        for section in rules.SECTIONS:
            self.assertEqual(set(self.doc["systems"][section]), set(self.index[section]))
            for entry in self.doc["systems"][section].values():
                self.assertEqual(entry, {"enabled": True})

    def test_contrasting_fixture(self):
        fixture = load_json_bytes(FIXTURE.read_bytes())
        self.check(fixture, root=str(ROOT))
        self.assertFalse(fixture["systems"]["sim"]["reproduction"]["enabled"])
        self.assertEqual(fixture["systems"]["sim"]["thirst"]["params"]["rise_rate_per_second"], Decimal("0.06"))
        self.assertNotEqual(fixture["systems"], self.doc["systems"])

    def test_system_selection_rules(self):
        cases = (
            (lambda s: s["sim"].pop("thirst"), "engine key 'thirst' must be listed"),
            (lambda s: s["sim"].__setitem__("gravity", {"enabled": True}), "unknown engine key 'gravity'"),
            (lambda s: s["sim"].__setitem__("taau", {"enabled": True}), "unknown engine key 'taau'"),
            (lambda s: s["sim"].__setitem__("thirst", {"enabled": "yes"}), "requires a boolean"),
            (lambda s: s["sim"].__setitem__("thirst", {}), "missing key 'enabled'"),
            (lambda s: s["sim"].__setitem__("thirst", {"enabled": False, "params": {"seek_threshold": 0.2}}),
             "a disabled system uses compiled defaults"),
            (lambda s: s["sim"].__setitem__("thirst", {"enabled": True, "params": {"speed": 1}}),
             "unknown engine param 'speed'"),
            (lambda s: s["sim"].__setitem__("thirst", {"enabled": True, "params": {"seek_threshold": True}}),
             "requires a number"),
            (lambda s: s["sim"].__setitem__("thirst", {"enabled": True, "params": {"seek_threshold": "0.2"}}),
             "requires a number"),
            (lambda s: s["render"].__setitem__("moonlight", {"enabled": True, "params": {"color": [1, 1]}}),
             "three numbers"),
            (lambda s: s["render"].__setitem__("moonlight", {"enabled": True, "params": {"strength": [1, 1, 1]}}),
             "requires a number"),
            (lambda s: s["render"].__setitem__("far_world_ladder", {"enabled": True, "params": {"cave_field": 2}}),
             "integer code"),
            (lambda s: s["render"].__setitem__(
                "far_world_ladder", {"enabled": True, "params": {"cave_field": Decimal("1.0")}}), "integer code"),
            (lambda s: s.pop("render"), "missing key 'render'"),
        )
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.doc)
                mutate(doc["systems"])
                self.refused(doc, fragment)

    def test_package_rules(self):
        for field, value, fragment in (
                ("id", "game", "dotted lowercase"), ("id", "Luminumbra.game", "dotted lowercase"),
                ("id", "luminumbra..game", "dotted lowercase"), ("id", "a." + "b" * 127, "dotted lowercase"),
                ("version", "v0.1.0", "strict SemVer"), ("version", "01.0.0", "strict SemVer"),
                ("version", "0.1", "strict SemVer"), ("version", "0.1.0-01", "strict SemVer"),
                ("tier", "native", "package.tier")):
            with self.subTest(value=value):
                doc = copy.deepcopy(self.doc)
                doc["package"][field] = value
                self.refused(doc, fragment)
        for version in ("0.1.0", "1.20.3-rc.1", "2.0.0-dev+build.7"):
            doc = copy.deepcopy(self.doc)
            doc["package"]["version"] = version
            self.check(doc)
        doc = copy.deepcopy(self.doc)
        doc["package"]["tier"] = "client_cosmetic"
        self.check(doc)
        doc["systems"]["sim"]["erosion"] = {"enabled": False}
        self.refused(doc, "client_cosmetic package cannot change sim systems")

    def test_mirror_pin(self):
        doc = copy.deepcopy(self.doc)
        doc["mirrors"]["engine_revision"] = REVISION
        self.refused(doc, "must match the pinned config inventory")
        doc = copy.deepcopy(self.doc)
        doc["mirrors"]["sources"].remove(rules.CONFIG_SOURCE)
        self.refused(doc, "must include")

    def test_content_modules(self):
        module = self.doc["content_modules"][0]
        cases = (
            (lambda m: m.reverse(), "unique and sorted"),
            (lambda m: m.append(copy.deepcopy(m[-1])), "unique and sorted"),
            (lambda m: m[0].__setitem__("path", "docs/notes.json"), "content/ relative"),
            (lambda m: m[0].__setitem__("path", "content/../tools/x.json"), "content/ relative"),
            (lambda m: m[0].__setitem__("path", rules.COMPOSITION_PATH), "cannot list itself"),
            (lambda m: m[0].__setitem__("residency", "client"), "must be sim or render"),
        )
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.doc)
                mutate(doc["content_modules"])
                self.refused(doc, fragment)
        doc = copy.deepcopy(self.doc)
        doc["content_modules"][0]["schema"] = "luminumbra.game.other.v1"
        self.check(doc)
        self.refused(doc, "file schema does not match", root=str(ROOT))
        doc = copy.deepcopy(self.doc)
        doc["content_modules"].insert(0, dict(module, path="content/aaa/missing.json"))
        self.refused(doc, "missing file", root=str(ROOT))

    def test_inventory_rules(self):
        cases = (
            (lambda inv: inv.__setitem__("source", "data/common/systems.json"), "unexpected source"),
            (lambda inv: inv.__setitem__("source_sha256", "0" * 63), "SHA-256"),
            (lambda inv: inv["keys"].append(copy.deepcopy(inv["keys"][0])), "duplicate key"),
            (lambda inv: inv["keys"][0].__setitem__("residency", "excluded"), "must be hashed"),
            (lambda inv: inv["params"][0].__setitem__("key", "missing"), "unknown key"),
            (lambda inv: inv["params"][0].__setitem__("type", "vec4"), "invalid param"),
            (lambda inv: inv["params"].append(copy.deepcopy(inv["params"][0])), "duplicate param"),
            (lambda inv: inv.__setitem__("keys", []), "nonempty list"),
        )
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                inventory = copy.deepcopy(self.inventory)
                mutate(inventory)
                with self.assertRaises(SchemaError) as caught:
                    rules.validate_config_inventory(inventory)
                self.assertIn(fragment, str(caught.exception))


class PinEngineConfigTests(unittest.TestCase):
    KEYS = [{"enum": "SimThirst", "section": "sim", "residency": "hashed", "json_name": "thirst"},
            {"enum": "RenderMoon", "section": "render", "residency": "excluded", "json_name": "moonlight"}]
    PARAMS = [{"enum": "ThirstRise", "owner": "SimThirst", "json_name": "rise_rate_per_second",
               "type": "scalar", "default": 0.04},
              {"enum": "MoonColor", "owner": "RenderMoon", "json_name": "color", "type": "vec3",
               "default": [0.6, 0.7, 1.0]}]

    def test_build_inventory(self):
        raw = config_schema(self.KEYS, self.PARAMS)
        inventory = pin_engine_config.build_inventory(raw, REVISION)
        self.assertEqual(inventory["keys"], [{"section": "sim", "name": "thirst", "residency": "hashed"},
                                             {"section": "render", "name": "moonlight", "residency": "excluded"}])
        self.assertEqual(inventory["params"][1], {"section": "render", "key": "moonlight", "name": "color",
                                                  "type": "vec3"})
        index = rules.validate_config_inventory(inventory)
        self.assertEqual(index["sim"]["thirst"], {"rise_rate_per_second": "scalar"})

    def test_build_refusals(self):
        def keyed(**changes):
            return [dict(self.KEYS[0], **changes)]
        cases = (
            (config_schema(self.KEYS, self.PARAMS), "HEAD", "40 lowercase hex"),
            (b"{", REVISION, "not valid JSON"),
            (b'{"$schema_version": 2, "keys": []}', REVISION, "$schema_version 1"),
            (config_schema([], []), REVISION, "declares no keys"),
            (config_schema(keyed(residency="excluded"), []), REVISION, "sim keys are hashed"),
            (config_schema(keyed(section="net"), []), REVISION, "unsupported key row"),
            (config_schema(keyed(enum=["x"]), []), REVISION, "unsupported key row"),
            (config_schema(self.KEYS + keyed(enum="Other"), []), REVISION, "duplicate key"),
            (config_schema(["row"], []), REVISION, "unsupported key row"),
            (config_schema(self.KEYS, [dict(self.PARAMS[0], owner="Missing")]), REVISION, "unsupported param row"),
            (config_schema(self.KEYS, [dict(self.PARAMS[0], type="int")]), REVISION, "unsupported type"),
            (config_schema(self.KEYS, self.PARAMS + self.PARAMS[:1]), REVISION, "duplicate param"),
            (b'{"$schema_version": 1, "keys": [], "params": [], "x": NaN}', REVISION, "not valid JSON"),
        )
        for raw, revision, fragment in cases:
            with self.subTest(fragment=fragment):
                with self.assertRaises(pin_engine_config.PinError) as caught:
                    pin_engine_config.build_inventory(raw, revision)
                self.assertIn(fragment, str(caught.exception))

    def test_cli_writes_validated_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, output = os.path.join(tmp, "ConfigSchema.json"), os.path.join(tmp, "out.json")
            Path(source).write_bytes(config_schema(self.KEYS, self.PARAMS))
            self.assertEqual(pin_engine_config.main(
                ["--source", source, "--engine-revision", REVISION, "--output", output]), 0)
            written = load_json_bytes(Path(output).read_bytes(), final_lf=True)
            rules.validate_config_inventory(written)
            self.assertEqual(pin_engine_config.main(
                ["--source", os.path.join(tmp, "absent.json"), "--engine-revision", REVISION,
                 "--output", output]), 1)

    def test_pinned_inventory_records_its_source(self):
        inventory, _ = rules.load_config_inventory(ROOT)
        self.assertEqual(inventory["source"], pin_engine_config.SOURCE_PATH)
        self.assertEqual(inventory["schema"], pin_engine_config.INVENTORY_SCHEMA)


if __name__ == "__main__":
    unittest.main()
