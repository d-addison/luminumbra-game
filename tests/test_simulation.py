"""H1 author contracts; no simulated runtime, callback or terrain qualification."""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib import identity  # noqa: E402
from lumlib.engine_inventory import (load_inventory, validate_inventory,
                                     verify_engine_sources)  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402
from lumlib.species_identity import resolved_species, species_id  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import simulation as sim  # noqa: E402
import validate_content  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/simulation"


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.inventory = load_inventory(ROOT)
        self.policy = json.loads((FIXTURES / "valid-policy.json").read_bytes())
        self.population = json.loads((FIXTURES / "valid-population.json").read_bytes())

    def test_shipping_and_registry(self):
        schemas, _ = discover()
        self.assertIs(schemas[sim.POLICY_SCHEMA], sim.validate_policy)
        self.assertIs(schemas[sim.POPULATION_SCHEMA], sim.validate_population)
        shipping = sim.parse_policy((ROOT / sim.POLICY_PATH).read_bytes(), self.inventory)
        self.assertFalse(sim.is_unauthored(shipping))
        self.assertIs(sim.check_shipping_policy(shipping, self.inventory), shipping)
        shipped = sim.parse_population((ROOT / sim.POPULATION_PATH).read_bytes(), self.inventory)
        self.assertLessEqual({r["species"] for r in shipped["rules"]}, set(shipping["creature_species"]))
        sim.parse_population((FIXTURES / "valid-population.json").read_bytes(), self.inventory)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])
        ctx = Context(str(ROOT), True, False)
        self.assertIn("must allow every pinned creature", sim.validate_policy(sim.POLICY_PATH, self.policy, ctx)[0])
        self.assertTrue(sim.validate_population("content/other.json", self.population, ctx))

    def test_dedicated_fixtures(self):
        for path in sorted(FIXTURES.glob("*policy*.json")):
            with self.subTest(path=path.name):
                if path.name.startswith("valid-"):
                    sim.parse_policy(path.read_bytes(), self.inventory)
                else:
                    with self.assertRaises(SchemaError):
                        sim.parse_policy(path.read_bytes(), self.inventory)
        for path in sorted(FIXTURES.glob("*population*.json")):
            with self.subTest(path=path.name):
                if path.name.startswith("valid-"):
                    sim.parse_population(path.read_bytes(), self.inventory)
                else:
                    with self.assertRaises(SchemaError):
                        sim.parse_population(path.read_bytes(), self.inventory)

    def test_every_policy_numeric_boundary_and_type(self):
        for key, species, fields in (("creature_species", "grovestrider", sim.CREATURE_FIELDS),
                                      ("plant_species", "annual", sim.PLANT_FIELDS)):
            for field, (low, high) in fields.items():
                for value in (low, high):
                    obj = copy.deepcopy(self.policy)
                    obj[key][species][field] = value
                    with self.subTest(field=field, valid=value):
                        sim.check_policy(obj, self.inventory)
                for value in (low - 1, high + 1, True, False, None, "1", Decimal("1.0"), 1.0):
                    obj = copy.deepcopy(self.policy)
                    obj[key][species][field] = value
                    with self.subTest(field=field, invalid=value):
                        with self.assertRaises(SchemaError):
                            sim.check_policy(obj, self.inventory)
                # Token-level exponent refusal for every field.
                obj = copy.deepcopy(self.policy)
                obj[key][species][field] = 123456
                raw = (json.dumps(obj).replace('123456', '1e0') + '\n').encode()
                with self.subTest(field=field, token="1e0"):
                    with self.assertRaisesRegex(SchemaError, "exponent"):
                        sim.parse_policy(raw, self.inventory)

    def test_policy_exact_shape_at_every_level_and_transactional_refusal(self):
        for key in self.policy:
            for operation in ("missing", "extra"):
                obj = copy.deepcopy(self.policy)
                if operation == "missing":
                    del obj[key]
                else:
                    obj["extra"] = 1
                if operation == "missing" and key == "plant_species":
                    # The engine reader treats plant_species as optional.
                    sim.check_policy(obj, self.inventory)
                    continue
                with self.assertRaises(SchemaError):
                    sim.check_policy(obj, self.inventory)
        for collection, species in (("creature_species", "grovestrider"), ("plant_species", "annual")):
            for field in self.policy[collection][species]:
                obj = copy.deepcopy(self.policy)
                del obj[collection][species][field]
                with self.assertRaises(SchemaError):
                    sim.check_policy(obj, self.inventory)
            for value in (None, [], True, 1):
                obj = copy.deepcopy(self.policy); obj[collection] = value
                with self.assertRaises(SchemaError): sim.check_policy(obj, self.inventory)
            obj = copy.deepcopy(self.policy)
            obj[collection][species + "-typo"] = obj[collection].pop(species)
            with self.assertRaisesRegex(SchemaError, "unknown species"):
                sim.check_policy(obj, self.inventory)
        previous = sim.check_policy(copy.deepcopy(self.policy), self.inventory)
        before = copy.deepcopy(previous)
        with self.assertRaises(SchemaError):
            candidate = sim.parse_policy(b'{broken}\n', self.inventory)
            previous = candidate
        self.assertEqual(previous, before)

    def test_population_limits_mirror_engine_reader(self):
        self.assertEqual(sim.default_population(),
                         {"max_creatures": 16384, "max_per_species": 16384, "max_per_region": 16384})
        for creatures in (1, 2, sim.MAX_CREATURES):
            for other in (1, creatures):
                obj = copy.deepcopy(self.policy)
                obj["population"] = {"max_creatures": creatures, "max_per_species": other,
                                     "max_per_region": other}
                with self.subTest(creatures=creatures, other=other):
                    sim.check_policy(obj, self.inventory)
        for field, value in (("max_creatures", 0), ("max_creatures", sim.MAX_CREATURES + 1),
                             ("max_per_species", 0), ("max_per_region", 0),
                             ("max_per_species", sim.MAX_CREATURES + 1),
                             ("max_per_region", sim.MAX_CREATURES + 1),
                             ("max_creatures", True), ("max_creatures", None), ("max_creatures", 1.0),
                             ("max_per_region", "8")):
            obj = copy.deepcopy(self.policy)
            obj["population"][field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(SchemaError):
                    sim.check_policy(obj, self.inventory)
        # Per-species and per-region caps may not exceed the global cap.
        for field in ("max_per_species", "max_per_region"):
            obj = copy.deepcopy(self.policy)
            obj["population"] = {"max_creatures": 8, "max_per_species": 8, "max_per_region": 8}
            obj["population"][field] = 9
            with self.subTest(over=field):
                with self.assertRaisesRegex(SchemaError, "1..8"):
                    sim.check_policy(obj, self.inventory)
        for operation in ("missing", "extra"):
            obj = copy.deepcopy(self.policy)
            if operation == "missing":
                del obj["population"]["max_per_region"]
            else:
                obj["population"]["max_per_biome"] = 1
            with self.subTest(operation=operation):
                with self.assertRaises(SchemaError):
                    sim.check_policy(obj, self.inventory)
        legacy = {"schema": sim.POLICY_SCHEMA, "creature_species": {}, "plant_species": {}}
        with self.assertRaises(SchemaError):
            sim.check_policy(legacy, self.inventory)

    def test_unauthored_policy_is_recognised_and_authored_tables_are_allowlists(self):
        self.assertTrue(sim.is_unauthored(sim.empty_policy()))
        without_plants = sim.empty_policy(); del without_plants["plant_species"]
        self.assertTrue(sim.is_unauthored(sim.check_policy(without_plants, self.inventory)))
        self.assertFalse(sim.is_unauthored(self.policy))
        capped = sim.empty_policy(); capped["population"]["max_per_region"] = 64
        self.assertFalse(sim.is_unauthored(capped))
        plants_only = sim.empty_policy(); plants_only["plant_species"] = copy.deepcopy(self.policy["plant_species"])
        # Delivering this would admit no distant creatures; it counts as authored.
        self.assertFalse(sim.is_unauthored(plants_only))
        ctx = Context(str(ROOT), True, False)
        for obj in (capped, plants_only):
            self.assertIn("must allow every pinned creature", sim.validate_policy(sim.POLICY_PATH, obj, ctx)[0])
        for obj in (sim.empty_policy(), without_plants):
            self.assertIn("must be authored", sim.validate_policy(sim.POLICY_PATH, obj, ctx)[0])

    def test_complete_policy_inventory_entry_bounds(self):
        obj = sim.empty_policy()
        for collection, kind, fields in (("creature_species", "creatures", sim.CREATURE_FIELDS),
                                          ("plant_species", "plants", sim.PLANT_FIELDS)):
            obj[collection] = {row["name"]: {f: low for f, (low, _) in fields.items()}
                               for row in self.inventory[kind]}
        sim.check_policy(obj, self.inventory)
        self.assertEqual(len(obj["creature_species"]), 10)
        self.assertEqual(len(obj["plant_species"]), 2)
        for key in ("creature_species", "plant_species"):
            candidate = copy.deepcopy(obj); candidate[key]["extra"] = {}
            with self.assertRaisesRegex(SchemaError, "entry limit"):
                sim.check_policy(candidate, self.inventory)

    def test_absence_malformed_nonregular_read_failure_and_encoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.json"
            self.assertEqual(sim.load_policy(path, self.inventory), sim.empty_policy())
            self.assertEqual(sim.semantic_identity(sim.load_policy(path, self.inventory)),
                             sim.semantic_identity(sim.empty_policy()))
            path.mkdir()
            with self.assertRaises(SchemaError): sim.load_policy(path, self.inventory)
            path.rmdir(); path.write_bytes(b'broken\n')
            with self.assertRaises(SchemaError): sim.load_policy(path, self.inventory)
            raw = (json.dumps(sim.empty_policy()) + '\n').encode()
            path.write_bytes(raw)
            with patch("lumlib.engine_inventory.os.open", side_effect=PermissionError("denied")):
                with self.assertRaisesRegex(SchemaError, "cannot read"):
                    sim.load_policy(path, self.inventory)
            for parser, good in ((sim.parse_policy, raw), (sim.parse_population, (json.dumps(self.population)+'\n').encode())):
                for bad in (b'\xef\xbb\xbf' + good, good.replace(b'\n', b'\r\n'), good[:-1], b'\xff\n',
                            good + b' ' * sim.MAX_POLICY_BYTES):
                    with self.subTest(parser=parser.__name__, length=len(bad)):
                        with self.assertRaises(SchemaError): parser(bad, self.inventory)
                exact = good[:-1] + b' ' * (sim.MAX_POLICY_BYTES - len(good)) + b'\n'
                parser(exact, self.inventory)
            path.write_bytes(raw + b' ' * sim.MAX_POLICY_BYTES)
            with self.assertRaisesRegex(SchemaError, "byte limit"):
                sim.load_policy(path, self.inventory)

    def test_population_numeric_domains(self):
        for count in (1, 8):
            for attempts in (count, 128):
                obj = copy.deepcopy(self.population)
                obj["rules"][0].update(count=count, max_attempts=attempts)
                sim.check_population(obj, self.inventory)
        for field, invalids in (("count", [0, -1, 9]), ("max_attempts", [0, 1, 129])):
            for value in invalids + [True, False, None, "2", Decimal("2.0")]:
                obj = copy.deepcopy(self.population); obj["rules"][0][field] = value
                with self.subTest(field=field, value=value):
                    with self.assertRaises(SchemaError): sim.check_population(obj, self.inventory)
            for token in ("2.0", "2e0"):
                raw = json.dumps(self.population).replace('"%s": %d' % (field, self.population['rules'][0][field]), '"%s": %s' % (field, token))
                with self.assertRaises(SchemaError): sim.parse_population((raw+'\n').encode(), self.inventory)

    def test_rule_order_unique_ids_ascii_length_biomes_and_creatures_only(self):
        row = self.population["rules"][0]
        for name in ("a", "a" * 64):
            obj = copy.deepcopy(self.population); obj["rules"][0]["id"] = name
            sim.check_population(obj, self.inventory)
        for name in ("", "a" * 65, "Bad", "bad_id", "é", "bad-", None, True):
            obj = copy.deepcopy(self.population); obj["rules"][0]["id"] = name
            with self.assertRaises(SchemaError): sim.check_population(obj, self.inventory)
        ordered = {"schema": sim.POPULATION_SCHEMA, "rules": [dict(row, id="a"), dict(row, id="b")]}
        before = copy.deepcopy(ordered)
        sim.check_population(ordered, self.inventory)
        self.assertEqual(ordered, before)
        for rules in ([dict(row, id="b"), dict(row, id="a")], [row, row]):
            with self.assertRaises(SchemaError): sim.check_population(dict(ordered, rules=rules), self.inventory)
        for biomes in ([], ["plains", "plains"], ["unknown"], "plains", None, [True], [{}]):
            with self.assertRaises(SchemaError):
                sim.check_population(dict(ordered, rules=[dict(row, biomes=biomes)]), self.inventory)
        for species in ("wheat", "farming-seed", "grove-strider", {}, None):
            with self.assertRaises(SchemaError):
                sim.check_population(dict(ordered, rules=[dict(row, species=species)]), self.inventory)

    def test_population_exact_keys_future_schema_duplicate_keys(self):
        for key in self.population:
            obj = copy.deepcopy(self.population); del obj[key]
            with self.assertRaises(SchemaError): sim.check_population(obj, self.inventory)
        for key in self.population["rules"][0]:
            obj = copy.deepcopy(self.population); del obj["rules"][0][key]
            with self.assertRaises(SchemaError): sim.check_population(obj, self.inventory)
        for obj in (dict(self.population, unknown=1), dict(self.population, schema=sim.POPULATION_SCHEMA[:-1]+"2"),
                    dict(self.population, rules=None)):
            with self.assertRaises(SchemaError): sim.check_population(obj, self.inventory)
        raw = json.dumps(self.population).replace('"count": 2', '"count": 2, "count": 3')
        with self.assertRaisesRegex(SchemaError, "duplicate"):
            sim.parse_population((raw+'\n').encode(), self.inventory)

    def test_rule_attempt_and_staging_caps(self):
        row = self.population["rules"][0]
        def rules(number, count):
            return {"schema": sim.POPULATION_SCHEMA, "rules": [dict(row, id="rule-%02d" % i, count=count, max_attempts=128) for i in range(number)]}
        sim.check_population(rules(32, 2), self.inventory)  # exactly 32 rules, 64 staged creatures
        sim.check_population(rules(8, 8), self.inventory)
        sim.check_population(rules(0, 1), self.inventory)
        with self.assertRaisesRegex(SchemaError, "at most 32"):
            sim.check_population(rules(33, 1), self.inventory)
        obj = rules(32, 2); obj["rules"][-1]["count"] = 3
        with self.assertRaisesRegex(SchemaError, "staging cap 64"):
            sim.check_population(obj, self.inventory)
        with self.assertRaises(SchemaError): sim.check_population(rules(9, 8), self.inventory)


class SpeciesInventoryTests(unittest.TestCase):
    def test_exact_vectors_utf8_and_zero_remap_collision(self):
        vectors = json.loads((FIXTURES / "species-vectors.json").read_bytes())["vectors"]
        for row in vectors:
            self.assertEqual(species_id(row["name"]), row["id"])
        with self.assertRaisesRegex(SchemaError, "collision"):
            resolved_species([vectors[-2]["name"], vectors[-1]["name"]])
        for name in ("", "bad\0name", None, "\ud800"):
            with self.assertRaises(SchemaError): species_id(name)
        with self.assertRaises(SchemaError): resolved_species(["wheat", "wheat"])
        # Independent byte-loop check for non-ASCII input; no normalization.
        h = 1469598103934665603
        for b in "é".encode("utf-8"): h = ((h ^ b) * 1099511628211) % (1 << 64)
        self.assertEqual(species_id("é"), ((h ^ (h >> 32)) & 65535) or 1)
        self.assertEqual(identity.FNV64_OFFSET, 14695981039346656037)

    def test_whole_inventory_collision_even_with_empty_authored_policy(self):
        inventory = load_inventory(ROOT)
        vectors = json.loads((FIXTURES / "species-vectors.json").read_bytes())["vectors"]
        for row, vector in zip(inventory["creatures"][:2], vectors[-2:]):
            row.update(name=vector["name"], species_id=1,
                       source="data/common/creatures/species/%s.json" % vector["name"])
        inventory["creatures"].sort(key=lambda row: row["name"])
        for checker, obj in ((sim.check_policy, sim.empty_policy()),
                             (sim.check_population, {"schema": sim.POPULATION_SCHEMA, "rules": []})):
            with self.assertRaisesRegex(SchemaError, "collision"): checker(obj, inventory)

    def test_pinned_names_expected_ids_and_provenance(self):
        inventory = load_inventory(ROOT)
        self.assertEqual(inventory["engine_revision"], "fe22e6bb8eb7a5acbb05586103d85502755e56c9")
        self.assertEqual([r["name"] for r in inventory["creatures"]],
                         ["ashen_corvid", "dusk_heron", "ember_skink", "glimmer_finch", "gloomstalker", "grovestrider", "lumen_moth", "mire_lurker", "ridgeback_stalker", "tide_grazer"])
        self.assertEqual([r["name"] for r in inventory["plants"]], ["annual", "perennial"])
        for kind in ("creatures", "plants"):
            for row in inventory[kind]:
                self.assertEqual(species_id(row["name"]), row["species_id"])
                self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
        broken = copy.deepcopy(inventory); broken["plants"][0]["species_id"] += 1
        with self.assertRaisesRegex(SchemaError, "ID mismatch"): validate_inventory(broken)

    def test_resolved_source_inventory_refuses_changes_and_missing_extra_files(self):
        # A portable miniature engine tree exercises the verification seam; actual
        # ds-fields verification is a separate read-only local check, never a CI dependency.
        inventory = load_inventory(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp)
            for kind in ("creatures", "plants"):
                for row in inventory[kind]:
                    path = engine / row["source"]; path.parent.mkdir(parents=True, exist_ok=True)
                    raw = (json.dumps({"id": row["name"]})+'\n').encode(); path.write_bytes(raw)
                    row["sha256"] = hashlib.sha256(raw).hexdigest()
            row = inventory["biomes"]
            raw = (json.dumps({"biomes": row["entries"]})+'\n').encode()
            (engine / row["source"]).write_bytes(raw); row["sha256"] = hashlib.sha256(raw).hexdigest()
            verify_engine_sources(inventory, engine)
            path = engine / inventory["creatures"][0]["source"]
            original = path.read_bytes(); path.write_bytes(original + b' ')
            with self.assertRaisesRegex(SchemaError, "hash mismatch"): verify_engine_sources(inventory, engine)
            path.write_bytes(original); path.unlink()
            with self.assertRaisesRegex(SchemaError, "file set changed"): verify_engine_sources(inventory, engine)
            path.write_bytes(original)
            extra = path.parent / "new.json"; extra.write_bytes(b'{}\n')
            with self.assertRaisesRegex(SchemaError, "file set changed"): verify_engine_sources(inventory, engine)


class ShippingPolicyTests(unittest.TestCase):
    """#31: the authored distant policy ships; its first-pass rates are pinned here."""

    FIRST_PASS = {
        # name: (coarse_need_rate_ppm, coarse_travel_m_per_cadence, promote_distance_m,
        #        lifespan_cadences, reproduce_cadences); all first-pass and tunable.
        "ashen_corvid": (12, 2, 320, 108000, 18000),
        "dusk_heron": (12, 2, 320, 108000, 18000),
        "ember_skink": (16, 1, 192, 72000, 9000),
        "glimmer_finch": (16, 2, 192, 72000, 9000),
        "gloomstalker": (8, 1, 512, 162000, 0),
        "grovestrider": (10, 1, 512, 108000, 18000),
        "lumen_moth": (16, 1, 192, 72000, 9000),
        "mire_lurker": (8, 1, 512, 162000, 0),
        "ridgeback_stalker": (8, 1, 512, 162000, 0),
        "tide_grazer": (10, 1, 512, 108000, 18000),
    }

    def setUp(self):
        self.inventory = load_inventory(ROOT)
        self.shipping = sim.parse_policy((ROOT / sim.POLICY_PATH).read_bytes(), self.inventory)

    def test_first_pass_values_are_pinned(self):
        self.assertEqual(list(sim.CREATURE_FIELDS),
                         ["coarse_need_rate_ppm", "coarse_travel_m_per_cadence", "promote_distance_m",
                          "lifespan_cadences", "reproduce_cadences"])
        self.assertEqual({name: tuple(entry[f] for f in sim.CREATURE_FIELDS)
                          for name, entry in self.shipping["creature_species"].items()}, self.FIRST_PASS)
        self.assertEqual(self.shipping["plant_species"],
                         {"annual": {"max_cadence_shift": 3, "resume_cap_ticks": 900},
                          "perennial": {"max_cadence_shift": 5, "resume_cap_ticks": 2700}})
        self.assertEqual(self.shipping["population"], sim.empty_policy()["population"])
        # Coarse travel is whole metres per cadence: 1 m at 30 ticks/s is 30 m/s for an
        # owner stepping every tick, so no species exceeds 2 m per cadence.
        self.assertLessEqual(max(v[1] for v in self.FIRST_PASS.values()), 2)

    def test_shipping_policy_allows_every_pinned_creature_and_plant(self):
        self.assertEqual(sorted(self.shipping["creature_species"]),
                         [row["name"] for row in self.inventory["creatures"]])
        self.assertEqual(sorted(self.shipping["plant_species"]),
                         [row["name"] for row in self.inventory["plants"]])

    def test_shipping_policy_refuses_unauthored_and_incomplete_tables(self):
        with self.assertRaisesRegex(SchemaError, "must be authored"):
            sim.check_shipping_policy(sim.empty_policy(), self.inventory)
        incomplete = copy.deepcopy(self.shipping); del incomplete["creature_species"]["mire_lurker"]
        with self.assertRaisesRegex(SchemaError, "missing: mire_lurker"):
            sim.check_shipping_policy(incomplete, self.inventory)
        ctx = Context(str(ROOT), True, False)
        self.assertIn("missing: mire_lurker", sim.validate_policy(sim.POLICY_PATH, incomplete, ctx)[0])
        self.assertEqual(sim.validate_policy(sim.POLICY_PATH, self.shipping, ctx), [])

    def test_population_rules_name_allowed_species_within_the_cap(self):
        population = sim.parse_population((ROOT / sim.POPULATION_PATH).read_bytes(), self.inventory)
        self.assertEqual(len(population["rules"]), 10)
        for rule in population["rules"]:
            with self.subTest(rule=rule["id"]):
                self.assertIn(rule["species"], self.shipping["creature_species"])
        self.assertEqual(sum(rule["count"] for rule in population["rules"]), 23)

    def test_atlas_biomes_are_pinned_and_resolve(self):
        biomes = self.inventory["biomes"]
        self.assertEqual(biomes["source"], "data/common/atlas_biomes.json")
        self.assertEqual([row["name"] for row in biomes["entries"]],
                         ["alpine", "badlands", "desert", "highlands", "plains", "strand", "tundra", "wetland", "woodland"])
        for biome in ("badlands", "highlands", "woodland", "strand"):
            with self.subTest(biome=biome):
                sim.check_population({"schema": sim.POPULATION_SCHEMA, "rules": [
                    {"id": "probe", "species": "grovestrider", "biomes": [biome], "count": 1, "max_attempts": 1}]},
                    self.inventory)
        legacy = copy.deepcopy(self.inventory); legacy["biomes"]["source"] = "data/common/biomes.json"
        with self.assertRaises(SchemaError):
            validate_inventory(legacy)


if __name__ == "__main__":
    unittest.main()
