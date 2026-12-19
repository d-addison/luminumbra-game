"""H2 authoring contracts and real hash refusals; runtime remains unqualified."""

import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib import identity  # noqa: E402
from lumlib.item_identity import item_id, resolved_items  # noqa: E402
from lumlib.parts_library import (  # noqa: E402
    PinnedKitParts,
    load_optional_parts_library,
    load_parts_library,
    parse_kit_part_reference,
)
from lumlib.schema import SchemaError  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import items  # noqa: E402
import validate_content  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/items"
FIXTURE_LIBRARY = FIXTURES / "parts-library"
TEST_PIN = "a" * 64
REFUSALS = {
    "invalid-collision.json": "identity collision",
    "invalid-zero-type.json": "identity is zero",
    "invalid-boolean.json": "requires integer",
    "invalid-decimal.json": "requires integer",
    "invalid-exponent.json": "exponent number",
    "invalid-duplicate-key.json": "duplicate key",
    "invalid-render-unpinned.json": "malformed render model_id",
    "invalid-render-malformed.json": "malformed render model_id",
    "invalid-render-unpinned-kit.json": "unpinned kit",
    "invalid-render-unknown-part.json": "unknown part",
}


def encoded(obj):
    return (json.dumps(obj) + "\n").encode("utf-8")


class ItemIdentityTests(unittest.TestCase):
    def test_binding_vectors_including_real_zero_and_collision(self):
        vectors = json.loads((FIXTURES / "item-vectors.json").read_bytes())["fnv1a32_vectors"]
        for row in vectors:
            name, expected = row["name"], row["type_id"]
            with self.subTest(name=name):
                # Independently recompute from the binding constants, including
                # wrapping after every byte, rather than mocking a zero hash.
                value = 2166136261
                for byte in name.encode("ascii"):
                    value = ((value ^ byte) * 16777619) % (1 << 32)
                self.assertEqual(value, expected)
                self.assertEqual(identity.fnv1a32(name.encode("ascii")), expected)
                if name and expected:
                    self.assertEqual(item_id(name), expected)
                else:
                    with self.assertRaises(SchemaError):
                        item_id(name)
        self.assertEqual(item_id("farming-seed"), 0x1ECC8557)
        for names in (["costarring", "liquid"], ["liquid", "costarring"]):
            with self.assertRaisesRegex(SchemaError, "identity collision"):
                resolved_items(names)
        with self.assertRaisesRegex(SchemaError, "identity is zero"):
            resolved_items(["a", "fxdsatwp"])
        with self.assertRaisesRegex(SchemaError, "duplicate item id"):
            resolved_items(["farming-seed", "farming-seed"])

    def test_exact_ascii_names_and_load_order_independence(self):
        for name in ("", "A", "a_b", "a--b", "-a", "a-", "a b", "é", "\ud800",
                     "a\0b", "a\nb", "a" * 65, None, True, 12, [], {}):
            with self.subTest(name=repr(name)):
                with self.assertRaisesRegex(SchemaError, "lowercase kebab-case"):
                    item_id(name)
        for name in ("a", "a" * 64, "seed-2", "123"):
            self.assertEqual(item_id(name), identity.fnv1a32(name.encode("ascii")))
        names = ["a", "farming-seed", "seed-2"]
        self.assertEqual(resolved_items(names), resolved_items(reversed(names)))
        # Catalogue identity, schema prefixes and durable object IDs are not types.
        self.assertNotEqual(item_id("farming-seed"),
                            identity.fnv1a32(b"luminumbra.game.items.v1:farming-seed"))


class ItemsTests(unittest.TestCase):
    def setUp(self):
        self.catalogue = json.loads((FIXTURES / "valid-items.json").read_bytes())
        self.pinned_kits = load_parts_library(FIXTURE_LIBRARY)

    def test_shipping_exact_first_item_and_dynamic_registry(self):
        schemas, _ = discover()
        self.assertIs(schemas[items.ITEMS_SCHEMA], items.validate_items)
        self.assertEqual(items.parse_items((ROOT / items.ITEMS_PATH).read_bytes()), self.catalogue)
        self.assertEqual(self.catalogue, {"schema": items.ITEMS_SCHEMA, "items": [
            {"id": "farming-seed", "despawn_after": 900, "payload": 0}]})
        ctx = Context(str(ROOT), True, False)
        self.assertEqual(items.validate_items(items.ITEMS_PATH, self.catalogue, ctx), [])
        self.assertIn("must live at", items.validate_items("content/other.json", self.catalogue, ctx)[0])
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])

    def test_dedicated_fixtures_refuse_for_intended_reason_and_repair(self):
        self.assertEqual({p.name for p in FIXTURES.glob("invalid-*.json")}, set(REFUSALS))
        for name, diagnostic in REFUSALS.items():
            raw = (FIXTURES / name).read_bytes()
            with self.subTest(name=name):
                with self.assertRaisesRegex(SchemaError, diagnostic):
                    items.parse_items(raw, pinned_kits=self.pinned_kits)
                # Repair only the intended defect to ensure the fixture did not
                # accidentally refuse earlier for an unrelated constraint.
                if name == "invalid-duplicate-key.json":
                    raw = raw.replace(b'"payload": 0, "payload": 0', b'"payload": 0')
                    items.parse_items(raw, pinned_kits=self.pinned_kits)
                    continue
                obj = json.loads(raw)
                row = obj["items"][0]
                if name == "invalid-collision.json":
                    obj["items"].pop()
                elif name == "invalid-zero-type.json":
                    row["id"] = "a"
                elif name == "invalid-render-unpinned.json":
                    del row["render"]
                elif name in ("invalid-render-malformed.json",
                              "invalid-render-unpinned-kit.json",
                              "invalid-render-unknown-part.json"):
                    obj["items"][1]["render"]["model_id"] = "salvage-v1:tin_cup"
                else:
                    row["despawn_after"] = 900
                items.parse_items(encoded(obj), pinned_kits=self.pinned_kits)

    def test_valid_pinned_render_fixture_requires_matching_pins(self):
        raw = (FIXTURES / "valid-render-pinned.json").read_bytes()
        expected = json.loads(raw)
        self.assertEqual(items.parse_items(raw, pinned_kits=self.pinned_kits), expected)
        with self.assertRaisesRegex(SchemaError, "unpinned kit"):
            items.parse_items(raw)

    def test_all_u32_boundaries_types_and_numeric_tokens(self):
        # A generic fixture tests the schema's full payload domain; the first
        # gameplay seed has the narrower payload-zero semantic contract.
        self.catalogue["items"][0]["id"] = "test-item"
        for field in ("despawn_after", "payload"):
            for value in (0, items.U32_MAX):
                obj = copy.deepcopy(self.catalogue)
                obj["items"][0][field] = value
                self.assertEqual(items.parse_items(encoded(obj)), obj)
            for value in (-1, items.U32_MAX + 1, True, False, None, "1", 1.0, Decimal("1.0"), [], {}):
                obj = copy.deepcopy(self.catalogue)
                obj["items"][0][field] = value
                with self.subTest(field=field, value=repr(value)):
                    with self.assertRaisesRegex(SchemaError, "requires integer"):
                        items.check_items(obj)
            for token in ("1.0", "1e0", "1E+0", "NaN", "Infinity", "-Infinity"):
                obj = copy.deepcopy(self.catalogue)
                obj["items"][0][field] = 123456
                raw = encoded(obj).replace(b"123456", token.encode())
                with self.subTest(field=field, token=token):
                    with self.assertRaises(SchemaError):
                        items.parse_items(raw)

    def test_seed_payload_is_generic_zero(self):
        for value in (1, 7403, items.U32_MAX):
            obj = copy.deepcopy(self.catalogue)
            obj["items"][0]["payload"] = value
            with self.assertRaisesRegex(SchemaError, "must be zero"):
                items.check_items(obj)

    def test_exact_root_and_item_keys_containers_and_schema(self):
        for key in self.catalogue:
            obj = copy.deepcopy(self.catalogue)
            del obj[key]
            with self.assertRaisesRegex(SchemaError, "missing key"):
                items.check_items(obj)
        for key in self.catalogue["items"][0]:
            obj = copy.deepcopy(self.catalogue)
            del obj["items"][0][key]
            with self.assertRaisesRegex(SchemaError, "missing key"):
                items.check_items(obj)
        for extra in ("type", "type_id", "persistent_id", "engine_revision", "status"):
            obj = copy.deepcopy(self.catalogue)
            obj["items"][0][extra] = 1
            with self.assertRaisesRegex(SchemaError, "unknown key"):
                items.check_items(obj)
        obj = dict(self.catalogue, extra=1)
        with self.assertRaisesRegex(SchemaError, "unknown key"):
            items.check_items(obj)
        for value in (None, True, 1, [], "items"):
            with self.assertRaises(SchemaError):
                items.check_items(value)
        for value in (None, {}, True, 1, "items"):
            with self.assertRaises(SchemaError):
                items.check_items(dict(self.catalogue, items=value))
            with self.assertRaises(SchemaError):
                items.check_items(dict(self.catalogue, items=[value]))
        for schema in (items.ITEMS_SCHEMA[:-1] + "2", "other", None, 1):
            with self.assertRaises(SchemaError):
                items.check_items(dict(self.catalogue, schema=schema))

    def test_duplicate_keys_at_root_item_and_render(self):
        raw = encoded(self.catalogue)
        for bad in (raw.replace(b'"items":', b'"schema": "duplicate", "items":'),
                    raw.replace(b'"payload": 0', b'"payload": 0, "payload": 0'),
                    raw.replace(b'"payload": 0', b'"payload": 0, "render": '
                                b'{"model_id": "a", "model_id": "b", "material_id": 2}')):
            with self.assertRaisesRegex(SchemaError, "duplicate key"):
                items.parse_items(bad)

    def test_sorted_unique_full_catalogue_and_definition_cap(self):
        row = self.catalogue["items"][0]
        ordered = dict(self.catalogue, items=[dict(row, id="a"), dict(row, id="b")])
        before = copy.deepcopy(ordered)
        items.check_items(ordered)
        self.assertEqual(ordered, before)
        with self.assertRaisesRegex(SchemaError, "sorted by ID"):
            items.check_items(dict(ordered, items=list(reversed(ordered["items"]))))
        with self.assertRaisesRegex(SchemaError, "duplicate item id"):
            items.check_items(dict(ordered, items=[row, row]))
        items.check_items(dict(ordered, items=[]))
        rows = [dict(row, id="item-%04d" % i) for i in range(items.MAX_ITEM_DEFINITIONS)]
        items.parse_items(encoded(dict(ordered, items=rows)))
        rows.append(dict(row, id="item-4096"))
        with self.assertRaisesRegex(SchemaError, "at most 4096"):
            items.check_items(dict(ordered, items=rows))
        # Collision refusal covers every definition, not just farming-seed.
        collision = [dict(row, id="a"), dict(row, id="costarring"),
                     row, dict(row, id="liquid")]
        with self.assertRaisesRegex(SchemaError, "identity collision"):
            items.check_items(dict(ordered, items=collision))

    def test_render_exact_shape_types_and_kit_part_grammar(self):
        def catalogue(render):
            obj = copy.deepcopy(self.catalogue)
            obj["items"].append({
                "id": "tin-cup",
                "despawn_after": 0,
                "payload": 3,
                "render": render,
            })
            return obj

        for render in (None, [], True, {}, {"model_id": "salvage-v1:tin_cup"},
                       {"material_id": 2},
                       {"model_id": "salvage-v1:tin_cup", "material_id": 2, "extra": 0}):
            with self.assertRaises(SchemaError):
                items.check_items(catalogue(render), pinned_kits=self.pinned_kits)
        for material in (True, False, None, "2", 2.0, Decimal("2.0"), -1, items.U32_MAX + 1):
            with self.assertRaisesRegex(SchemaError, "requires integer"):
                items.check_items(catalogue({"model_id": "salvage-v1:tin_cup", "material_id": material}),
                                  pinned_kits=self.pinned_kits)
        for model in (
            None, True, 2, "", "a\0b",
            "farming-seed", "tin_cup", "salvage-v1", "salvage-v1:", ":tin_cup",
            "salvage:tin_cup", "salvage-v:tin_cup", "salvage-v1.:tin_cup",
            "salvage-v1..2:tin_cup", "salvage-v.1:tin_cup", "-v1:tin_cup",
            "1salvage-v1:tin_cup", "Salvage-v1:tin_cup", "salvage-v1:Tin_cup",
            "salvage-v1:tin-cup", "salvage-v1:1tin", "salvage-v1:tin:cup",
            "salvage-v1/tin_cup", "salvage-v1:" + "a" * 65, "a" * 62 + "-v1:tin_cup",
            "salvage-v1:tin_cup\n", "salvage-v1:café",
        ):
            with self.subTest(malformed=repr(model)):
                self.assertIsNone(parse_kit_part_reference(model))
                with self.assertRaisesRegex(SchemaError, "malformed render model_id") as caught:
                    items.check_items(catalogue({"model_id": model, "material_id": 2}),
                                      pinned_kits=self.pinned_kits)
                self.assertNotIn("unpinned kit", str(caught.exception))
                self.assertNotIn("unknown part", str(caught.exception))

        # Valid kit key and part ID boundaries match the engine grammar.
        boundary_refs = (
            ("a-v1", "b"),
            ("salvage-v1.2.10", "tin_cup"),
            ("old-v2-kit-v3", "tin_2"),
            ("a" * 61 + "-v1", "b" * 64),
        )
        pins = PinnedKitParts()
        for kit_key, part_id in boundary_refs:
            pins.add(kit_key, TEST_PIN, {part_id})
        for kit_key, part_id in boundary_refs:
            model_id = f"{kit_key}:{part_id}"
            with self.subTest(valid=model_id):
                self.assertEqual(parse_kit_part_reference(model_id), (kit_key, part_id))
                for material in (0, items.U32_MAX):
                    obj = catalogue({"model_id": model_id, "material_id": material})
                    self.assertEqual(items.check_items(obj, pinned_kits=pins), obj)
                with self.assertRaisesRegex(SchemaError, "unpinned kit"):
                    items.check_items(catalogue({"model_id": model_id, "material_id": 0}))

    def test_render_unpinned_kit_and_unknown_part_refusals_are_distinct(self):
        def catalogue(model_id):
            obj = copy.deepcopy(self.catalogue)
            obj["items"].append({
                "id": "tin-cup",
                "despawn_after": 0,
                "payload": 3,
                "render": {"model_id": model_id, "material_id": 0},
            })
            return obj

        for model_id in ("salvage-v2:tin_cup", "salvage-v1.1:tin_cup", "pantry-v1:tin_cup"):
            with self.subTest(unpinned=model_id):
                with self.assertRaisesRegex(SchemaError, "unpinned kit") as caught:
                    items.check_items(catalogue(model_id), pinned_kits=self.pinned_kits)
                self.assertNotIn("malformed", str(caught.exception))
                self.assertNotIn("unknown part", str(caught.exception))

        with self.assertRaisesRegex(SchemaError, "unknown part") as caught:
            items.check_items(catalogue("salvage-v1:tin_pot"), pinned_kits=self.pinned_kits)
        self.assertNotIn("malformed", str(caught.exception))
        self.assertNotIn("unpinned kit", str(caught.exception))

        # Without pins no kit is pinned, and invalid pin records are refused transactionally.
        with self.assertRaisesRegex(SchemaError, "unpinned kit"):
            items.check_items(catalogue("salvage-v1:tin_cup"))
        with self.assertRaisesRegex(SchemaError, "PinnedKitParts"):
            items.check_items(self.catalogue, pinned_kits={})

        pins = PinnedKitParts()
        for bad_pin in ("", "a" * 63, "A" * 64, "a" * 65, "g" * 64, None):
            with self.assertRaises(SchemaError):
                pins.add("salvage-v1", bad_pin, {"tin_cup"})
        self.assertIsNone(pins.pin("salvage-v1"))
        for bad_key in ("", "salvage", "Salvage-v1", "a" * 62 + "-v1"):
            with self.assertRaises(SchemaError):
                pins.add(bad_key, TEST_PIN, {"tin_cup"})
        for bad_parts in ("tin_cup", b"tin_cup", 123, {"Tin_cup"}, {"1tin"}, {"tin-cup"}):
            with self.assertRaises(SchemaError):
                pins.add("salvage-v1", TEST_PIN, bad_parts)
        self.assertFalse(pins)
        pins.add("salvage-v1", TEST_PIN, {"tin_cup"})
        with self.assertRaises(SchemaError):
            pins.add("salvage-v1", TEST_PIN, {"glass_cup"})
        self.assertTrue(pins.contains("salvage-v1", "tin_cup"))
        self.assertFalse(pins.contains("salvage-v1", "glass_cup"))

    def test_parts_library_loader_verifies_manifest_bytes_and_refuses_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp) / "parts-library"
            shutil.copytree(FIXTURE_LIBRARY, library)
            pins = load_parts_library(library)
            self.assertEqual(
                pins.pin("salvage-v1"),
                "9dfe73a4fec7082c71c5352aa6ef7e8bdae592a284ebecb8371e40ae40ee4094",
            )
            self.assertTrue(pins.contains("salvage-v1", "tin_cup"))
            self.assertTrue(pins.contains("salvage-v1", "glass_cup"))
            self.assertFalse(pins.contains("salvage-v1", "tin_pot"))

            # Same byte length, one changed part ID byte.
            manifest = library / "manifests/salvage-v1.json"
            original = manifest.read_bytes()
            altered = original.replace(b'"tin_cup"', b'"tin_cap"')
            self.assertEqual(len(altered), len(original))
            manifest.write_bytes(altered)
            with self.assertRaisesRegex(SchemaError, "reviewed manifest does not match its pin: salvage-v1"):
                load_parts_library(library)

            # Wrong recorded size even when sha256 matches.
            manifest.write_bytes(original)
            pins_path = library / "pins.json"
            original_pins = pins_path.read_bytes()
            pins_obj = json.loads(original_pins)
            pins_obj["salvage-v1"]["members"]["manifest.json"]["size"] = len(original) + 1
            pins_path.write_bytes(encoded(pins_obj))
            with self.assertRaisesRegex(SchemaError, "reviewed manifest does not match its pin: salvage-v1"):
                load_parts_library(library)

            # Repeated part ID in a manifest whose bytes match its pin.
            repeated = original.replace(b'"glass_cup"', b'"tin_cup"')
            manifest.write_bytes(repeated)
            pins_obj["salvage-v1"]["members"]["manifest.json"] = {
                "size": len(repeated),
                "sha256": hashlib.sha256(repeated).hexdigest(),
            }
            pins_path.write_bytes(encoded(pins_obj))
            with self.assertRaisesRegex(SchemaError, "repeated part id"):
                load_parts_library(library)

            # Duplicate JSON key in pins.json and missing manifest file.
            manifest.write_bytes(original)
            pins_path.write_bytes(b'{"salvage-v1": {}, "salvage-v1": {}}\n')
            with self.assertRaisesRegex(SchemaError, "duplicate key"):
                load_parts_library(library)
            pins_path.write_bytes(original_pins)
            manifest.unlink()
            with self.assertRaisesRegex(SchemaError, "missing file"):
                load_parts_library(library)

    def test_validate_tree_uses_optional_parts_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / items.ITEMS_PATH
            path.parent.mkdir(parents=True)
            pinned_raw = (FIXTURES / "valid-render-pinned.json").read_bytes()
            path.write_bytes(pinned_raw)

            # Absent parts-library means no kits are pinned.
            problems = validate_content.validate_tree(str(root), True, False)
            self.assertTrue(any("unpinned kit" in p for p in problems), problems)

            # With matching parts-library present, pinned kit part is admitted.
            library = root / items.PARTS_LIBRARY_DIR
            shutil.copytree(FIXTURE_LIBRARY, library)
            self.assertEqual(validate_content.validate_tree(str(root), True, False), [])

            # Unknown part is refused with its distinct reason.
            path.write_bytes((FIXTURES / "invalid-render-unknown-part.json").read_bytes())
            problems = validate_content.validate_tree(str(root), True, False)
            self.assertTrue(any("unknown part" in p for p in problems), problems)

            # Tampered manifest refuses even a valid item document.
            path.write_bytes(pinned_raw)
            manifest = library / "manifests/salvage-v1.json"
            manifest.write_bytes(manifest.read_bytes().replace(b'"tin_cup"', b'"tin_cap"'))
            problems = validate_content.validate_tree(str(root), True, False)
            self.assertTrue(any("does not match its pin" in p for p in problems), problems)

            # Non-directory parts-library is refused.
            shutil.rmtree(library)
            library.write_bytes(b"{}\n")
            problems = validate_content.validate_tree(str(root), True, False)
            self.assertTrue(any("symlink or non-directory" in p for p in problems), problems)

    @unittest.skipIf(os.name == "nt", "symlink privilege is not assumed on Windows CI")
    def test_parts_library_refuses_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_library = base / "real-library"
            shutil.copytree(FIXTURE_LIBRARY, real_library)
            root = base / "root"
            root.mkdir()
            (root / items.PARTS_LIBRARY_DIR).symlink_to(real_library, target_is_directory=True)
            with self.assertRaisesRegex(SchemaError, "symlink"):
                load_optional_parts_library(root)

            # Symlinked manifest inside a real parts-library directory.
            (root / items.PARTS_LIBRARY_DIR).unlink()
            library = root / items.PARTS_LIBRARY_DIR
            shutil.copytree(FIXTURE_LIBRARY, library)
            manifest = library / "manifests/salvage-v1.json"
            other = base / "other.json"
            other.write_bytes(manifest.read_bytes())
            manifest.unlink()
            manifest.symlink_to(other)
            with self.assertRaisesRegex(SchemaError, "not a regular file"):
                load_parts_library(library)

    def test_strict_encoding_exact_byte_cap_and_previous_candidate_unchanged(self):
        raw = encoded(self.catalogue)
        previous = items.parse_items(raw)
        before = copy.deepcopy(previous)
        invalid = (b'broken\n', raw[:-1], raw.replace(b'\n', b'\r\n'),
                   b'\xef\xbb\xbf' + raw, b'\xff\n', raw + b' ' * items.MAX_ITEMS_BYTES,
                   raw.replace(b'farming-seed', b'farm\\u0000seed'),
                   raw.replace(b'farming-seed', b'farm\\ud800seed'))
        for bad in invalid:
            with self.assertRaises(SchemaError):
                previous = items.parse_items(bad)
            self.assertEqual(previous, before)
        exact = raw[:-1] + b' ' * (items.MAX_ITEMS_BYTES - len(raw)) + b'\n'
        self.assertEqual(len(exact), 1048576)
        self.assertEqual(items.parse_items(exact), self.catalogue)
        with self.assertRaisesRegex(SchemaError, "byte limit"):
            items.parse_items(exact + b'\n')

    def test_dispatch_uses_captured_bytes_and_reports_future_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / items.ITEMS_PATH
            path.parent.mkdir(parents=True)
            raw = encoded(self.catalogue)
            path.write_bytes(raw)
            captured = validate_content.read_captured
            def capture_once(full):
                result = captured(full)
                Path(full).write_bytes(b'changed after capture\n')
                return result
            with patch.object(validate_content, "read_captured", side_effect=capture_once) as capture:
                self.assertEqual(validate_content.validate_tree(str(root), True, False), [])
                self.assertEqual(capture.call_count, 1)
            for bad, diagnostic in ((raw[:-1], "final LF"),
                                    (raw + b' ' * items.MAX_ITEMS_BYTES, "byte limit"),
                                    (raw.replace(b'items.v1', b'items.v2'), "not registered")):
                path.write_bytes(bad)
                problems = validate_content.validate_tree(str(root), True, False)
                self.assertTrue(any(diagnostic in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
