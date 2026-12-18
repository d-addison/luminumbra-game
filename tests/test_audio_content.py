"""Environmental audio authoring contracts; no device, playback or listening qualification."""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib import audio_model  # noqa: E402
from lumlib.schema import SchemaError, loads_document  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import audio  # noqa: E402
import audio_tuning_report  # noqa: E402
import validate_content  # noqa: E402


def _doc(path):
    return loads_document((ROOT / path).read_text(encoding="utf-8"))


class AudioContentTests(unittest.TestCase):
    def setUp(self):
        self.inventory = audio.load_inventory(str(ROOT))
        self.biomes = audio._biomes(str(ROOT))
        self.soundscape = _doc(audio.SOUNDSCAPE_PATH)
        self.profiles = _doc(audio.PROFILES_PATH)
        self.coverage = _doc(audio.COVERAGE_PATH)
        self.ids = audio.check_soundscape(self.soundscape, self.inventory)

    def coverage_problem(self, doc, **kwargs):
        with self.assertRaises(SchemaError) as caught:
            audio.check_coverage(doc, self.inventory, self.ids, **kwargs)
        return str(caught.exception)

    def soundscape_problem(self, doc):
        with self.assertRaises(SchemaError) as caught:
            audio.check_soundscape(doc, self.inventory)
        return str(caught.exception)

    def profiles_problem(self, doc):
        with self.assertRaises(SchemaError) as caught:
            audio.check_profiles(doc, self.inventory, self.biomes)
        return str(caught.exception)

    def test_registry_and_shipping_tree(self):
        schemas, _ = discover()
        self.assertIs(schemas[audio.SOUNDSCAPE_SCHEMA], audio.validate_soundscape)
        self.assertIs(schemas[audio.PROFILES_SCHEMA], audio.validate_profiles)
        self.assertIs(schemas[audio.COVERAGE_SCHEMA], audio.validate_coverage)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])
        audio.check_profiles(self.profiles, self.inventory, self.biomes)
        audio.check_coverage(self.coverage, self.inventory, self.ids)

    def test_misplaced_documents_refused(self):
        ctx = Context(str(ROOT), True, False)
        self.assertIn("must live at", audio.validate_soundscape("content/other.json", self.soundscape, ctx)[0])
        self.assertIn("must live at", audio.validate_profiles("content/other.json", self.profiles, ctx)[0])
        self.assertIn("must live at", audio.validate_coverage("content/other.json", self.coverage, ctx)[0])

    def test_pending_native_rows_follow_mode(self):
        self.assertIn("not allowed in this mode",
                      self.coverage_problem(self.coverage, allow_pending=False))
        self.assertIn("not allowed in this mode", self.coverage_problem(self.coverage, release=True))
        ctx = Context(str(ROOT), False, False)
        self.assertTrue(audio.validate_coverage(audio.COVERAGE_PATH, self.coverage, ctx))

    def test_native_evidence_cannot_be_claimed(self):
        doc = copy.deepcopy(self.coverage)
        doc["rows"][0]["native_evidence"] = {"capture": "x"}
        self.assertIn("native_evidence must be null", self.coverage_problem(doc))
        doc = copy.deepcopy(self.coverage)
        doc["rows"][0]["native_status"] = "accepted"
        self.assertIn("native_status", self.coverage_problem(doc))

    def test_coverage_cross_checks(self):
        cases = []
        doc = copy.deepcopy(self.coverage)
        doc["rows"] = [r for r in doc["rows"] if r["soundscape_ref"] != "rain"]
        cases.append((doc, "without a coverage row: rain"))
        doc = copy.deepcopy(self.coverage)
        doc["rows"] = [r for r in doc["rows"] if r["category"] != "thunder"]
        cases.append((doc, "missing categories: thunder"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "weather-rain")
        row["event"] = "ambient_wind"
        cases.append((doc, "referenced soundscape entry"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "ui-button-click")
        row["event"] = "ui_button_missing"
        cases.append((doc, "pinned engine bank event"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "footstep-metal")
        row["event"] = "footstep_stone"
        cases.append((doc, "absent from the pinned banks"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "weather-snow")
        row["native_status"] = audio.NATIVE_PENDING
        cases.append((doc, "not-implemented must agree"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "weather-rain")
        row["offline_refs"] = []
        cases.append((doc, "offline_refs are required"))
        doc = copy.deepcopy(self.coverage)
        row = next(r for r in doc["rows"] if r["id"] == "weather-rain")
        row["offline_refs"] = ["test/../secret.cpp"]
        cases.append((doc, "engine test paths"))
        doc = copy.deepcopy(self.coverage)
        doc["rows"].reverse()
        cases.append((doc, "sorted by id"))
        doc = copy.deepcopy(self.coverage)
        doc["engine_revision"] = "0" * 40
        cases.append((doc, "must match the pinned"))
        for doc, expected in cases:
            with self.subTest(expected=expected):
                self.assertIn(expected, self.coverage_problem(doc))

    def test_soundscape_rules(self):
        cases = []
        doc = copy.deepcopy(self.soundscape)
        doc["weather_loops"][0]["stop_below"] = doc["weather_loops"][0]["start_above"]
        cases.append((doc, "hysteresis"))
        doc = copy.deepcopy(self.soundscape)
        doc["weather_loops"][0]["bus"] = "events"
        cases.append((doc, "ambient bus"))
        doc = copy.deepcopy(self.soundscape)
        doc["thunder"]["bus"] = "ambient"
        cases.append((doc, "events bus"))
        doc = copy.deepcopy(self.soundscape)
        doc["thunder"]["speed_of_sound_m_s"] = Decimal("34.3")
        cases.append((doc, "speed_of_sound_m_s"))
        doc = copy.deepcopy(self.soundscape)
        doc["thunder"]["fallback"]["interval_s"] = Decimal("0.5")
        cases.append((doc, "interval_s"))
        doc = copy.deepcopy(self.soundscape)
        doc["transitions"][0]["sun_elevation"] = 0
        cases.append((doc, "off the horizon"))
        doc = copy.deepcopy(self.soundscape)
        doc["transitions"][0]["music"] = "thunder"
        cases.append((doc, "music bank event"))
        doc = copy.deepcopy(self.soundscape)
        doc["ambient_layers"] = [l for l in doc["ambient_layers"] if l["gate"] != "night"]
        cases.append((doc, "crossfade pair"))
        doc = copy.deepcopy(self.soundscape)
        doc["ambient_layers"][0]["crossfade_tau_s"] = 0
        cases.append((doc, "crossfade_tau_s"))
        doc = copy.deepcopy(self.soundscape)
        mod = next(l for l in doc["ambient_layers"] if l["wind_modulation"])["wind_modulation"]
        mod["full_gain"] = Decimal("0.1")
        cases.append((doc, "at least calm_gain"))
        doc = copy.deepcopy(self.soundscape)
        doc["ambient_layers"][0]["event"] = "assets/audio/private.wav"
        cases.append((doc, "pinned engine bank event"))
        doc = copy.deepcopy(self.soundscape)
        doc["transitions"][1]["id"] = "rain"
        cases.append((doc, "repeats another soundscape id"))
        doc = copy.deepcopy(self.soundscape)
        doc["ambient_layers"][0]["volume"] = 1
        cases.append((doc, "unknown key 'volume'"))
        doc = copy.deepcopy(self.soundscape)
        doc["weather_loops"][0]["start_above"] = True
        cases.append((doc, "requires a number"))
        for doc, expected in cases:
            with self.subTest(expected=expected):
                self.assertIn(expected, self.soundscape_problem(doc))

    def test_profile_rules(self):
        cases = []
        doc = copy.deepcopy(self.profiles)
        doc["profiles"].pop()
        cases.append((doc, "one profile per pinned engine biome"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"].reverse()
        cases.append((doc, "sorted by biome"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0]["decay_s"] = Decimal("9.0")
        cases.append((doc, "decay_s"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0].update(wet=1, dry=1, decay_s=3)
        cases.append((doc, "coherent peak gain"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0].update(wet=0, dry=0)
        cases.append((doc, "both be silent"))
        doc = copy.deepcopy(self.profiles)
        doc["max_coherent_peak_gain"] = Decimal("0.5")
        cases.append((doc, "max_coherent_peak_gain"))
        ir = {"id": "alpine-hall", "sha256": "a" * 64, "sample_rate_hz": 48000,
              "seconds": Decimal("2.5"), "supply": "private"}
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0]["impulse_response"] = dict(ir, supply="repository")
        cases.append((doc, "supplied privately"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0]["impulse_response"] = dict(ir, sample_rate_hz=22050)
        cases.append((doc, "sample_rate_hz"))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0]["impulse_response"] = dict(ir, path="ir/alpine.wav")
        cases.append((doc, "unknown key 'path'"))
        for doc, expected in cases:
            with self.subTest(expected=expected):
                self.assertIn(expected, self.profiles_problem(doc))
        doc = copy.deepcopy(self.profiles)
        doc["profiles"][0]["impulse_response"] = ir
        audio.check_profiles(doc, self.inventory, self.biomes)

    def test_offline_measurements_match_engine_formulas(self):
        # Engine EnvironmentalAudioModel: feedback = min(0.85, d / (d + 1.2)), 90 ms line.
        self.assertAlmostEqual(audio_model.proxy_feedback(1.0), 1.0 / 2.2)
        self.assertEqual(audio_model.proxy_feedback(100.0), 0.85)
        self.assertEqual(audio_model.proxy_feedback(0.0), 0.0)
        self.assertEqual(audio_model.proxy_t60_s(0.0), 0.0)
        self.assertAlmostEqual(audio_model.proxy_t60_s(1.0), 0.788, places=3)
        self.assertAlmostEqual(audio_model.coherent_peak_gain(0.45, 0.8, 1.0), 1.625)
        # Engine IAudioManager ThunderCueGain and FrameAudio speed of sound.
        self.assertAlmostEqual(audio_model.thunder_gain(1, 600), 0.5)
        self.assertEqual(audio_model.thunder_gain(2, 0), 1.0)
        self.assertAlmostEqual(audio_model.thunder_delay_s(686), 2.0)
        report = audio_tuning_report.build_report(str(ROOT))
        self.assertEqual([r["biome"] for r in report["profiles"]], self.biomes)
        for row in report["profiles"]:
            self.assertLessEqual(row["coherent_peak_gain"], report["max_coherent_peak_gain"])

    def test_inventory_refresh_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp)
            (engine / "data/audio").mkdir(parents=True)
            inventory = copy.deepcopy(self.inventory)
            for bank in inventory["banks"]:
                events = {row["event"]: {"files": [], "is_3d": row["positional"], "looping": row["looping"]}
                          for row in bank["events"]}
                raw = b"\xef\xbb\xbf" + json.dumps({"bank_id": bank["bank"], "events": events}).encode()
                (engine / bank["source"]).write_bytes(raw)
                bank["sha256"] = hashlib.sha256(raw).hexdigest()
            audio.verify_engine_sources(inventory, str(engine))
            inventory["banks"][1]["events"].pop()
            with self.assertRaises(SchemaError):
                audio.verify_engine_sources(inventory, str(engine))
            inventory = copy.deepcopy(self.inventory)
            with self.assertRaises(SchemaError):
                audio.verify_engine_sources(inventory, str(engine))

    def test_inventory_shape(self):
        bad = copy.deepcopy(self.inventory)
        bad["banks"][0]["events"].reverse()
        with self.assertRaises(SchemaError):
            audio.validate_inventory(bad)
        bad = copy.deepcopy(self.inventory)
        bad["banks"][0]["source"] = "data/audio/other.bank.json"
        with self.assertRaises(SchemaError):
            audio.validate_inventory(bad)


if __name__ == "__main__":
    unittest.main()
