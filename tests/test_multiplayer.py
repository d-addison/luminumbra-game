"""v0.4 multiplayer authoring contracts: data and rules only, no runtime acceptance."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from lumlib.schema import SchemaError  # noqa: E402
from validators import Context, discover  # noqa: E402
from validators import multiplayer as mp  # noqa: E402
import validate_content  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/multiplayer"


def load(rel):
    return json.loads((ROOT / rel).read_bytes())


class Base(unittest.TestCase):
    def setUp(self):
        self.flows = load(mp.FLOWS_PATH)
        self.browser = load(mp.BROWSER_PATH)
        self.appearance = load(mp.APPEARANCE_PATH)
        self.ai = load(mp.AI_PATH)
        self.previews = load(mp.PREVIEWS_PATH)
        self.connections = json.loads((FIXTURES / "valid-connections.json").read_bytes())

    def refuses(self, check, doc, fragment, *args):
        with self.assertRaises(SchemaError) as caught:
            check(doc, *args)
        self.assertIn(fragment, str(caught.exception))


class RegistryTests(Base):
    def test_registry_and_shipping_documents(self):
        schemas, _ = discover()
        for schema, fn in mp.SCHEMAS.items():
            self.assertIs(schemas[schema], fn)
        mp.check_flows(self.flows)
        mp.check_browser(self.browser)
        mp.check_appearance(self.appearance)
        mp.check_ai_players(self.ai, mp.session_capacity(self.flows), self.appearance["body"]["profile"])
        mp.check_previews(self.previews, self.flows, self.ai)
        self.assertEqual(validate_content.validate_tree(str(ROOT), True, False), [])

    def test_pending_documents_are_refused_without_flag_and_in_release(self):
        pending = sorted(rel for rel in (mp.FLOWS_PATH, mp.BROWSER_PATH, mp.APPEARANCE_PATH, mp.AI_PATH,
                                         mp.PREVIEWS_PATH) if load(rel)["status"] == mp.STATUS_PENDING)
        self.assertEqual(len(pending), 5)
        for allow, release in ((False, False), (False, True)):
            errors = validate_content.validate_tree(str(ROOT), allow, release)
            for rel in pending:
                self.assertTrue(any(error.startswith(rel + ":") for error in errors), (rel, allow, release))

    def test_wrong_path_and_shipped_connection_store_are_refused(self):
        ctx = Context(str(ROOT), True, False)
        self.assertIn("must live at", mp.validate_flows("content/other.json", self.flows, ctx)[0])
        self.assertIn("user profile data",
                      mp.validate_connections("content/connections.json", self.connections, ctx)[0])

    def test_status_header(self):
        doc = copy.deepcopy(self.browser)
        doc["blocked_by"] = []
        self.refuses(mp.check_browser, doc, "blocked_by")
        doc["blocked_by"] = ["luminumbra#83"]
        self.refuses(mp.check_browser, doc, "d-addison/luminumbra")
        doc = copy.deepcopy(self.browser)
        doc["status"] = mp.STATUS_READY
        self.refuses(mp.check_browser, doc, "ready document")
        doc["status"] = "done"
        self.refuses(mp.check_browser, doc, "status")
        doc = copy.deepcopy(self.flows)
        doc["status"] = mp.STATUS_READY
        doc["blocked_by"] = []
        mp.check_flows(doc)
        mp.check_status(doc, False, True)
        with self.assertRaises(SchemaError):
            mp.check_status(self.flows, True, True)
        with self.assertRaises(SchemaError):
            mp.check_status(self.flows, False, False)
        mp.check_status(self.flows, True, False)


class FlowTests(Base):
    def test_session_models(self):
        doc = copy.deepcopy(self.flows)
        doc["session_models"][1]["max_peers"] = 3
        self.refuses(mp.check_flows, doc, "2..2")
        doc = copy.deepcopy(self.flows)
        doc["session_models"][0]["max_peers"] = 65
        self.refuses(mp.check_flows, doc, "max_peers")
        doc = copy.deepcopy(self.flows)
        doc["session_models"][1]["first_time_admission"] = "any-tick"
        self.refuses(mp.check_flows, doc, "before-start")
        doc = copy.deepcopy(self.flows)
        doc["session_models"][0]["bots_count_in_capacity"] = False
        self.refuses(mp.check_flows, doc, "normal capacity")

    def test_flow_steps(self):
        doc = copy.deepcopy(self.flows)
        steps = doc["flows"][1]["steps"]
        steps.insert(3, dict(steps[2], kind="credential-check"))
        self.refuses(mp.check_flows, doc, "in order")
        doc = copy.deepcopy(self.flows)
        doc["flows"][2]["steps"] = [s for s in doc["flows"][2]["steps"] if s["kind"] != "credential-check"]
        self.refuses(mp.check_flows, doc, "in order")
        doc = copy.deepcopy(self.flows)
        doc["flows"][1]["steps"][-2]["cancellable"] = True
        self.refuses(mp.check_flows, doc, "cancellable")
        doc = copy.deepcopy(self.flows)
        doc["flows"][1]["steps"][0]["cancellable"] = False
        self.refuses(mp.check_flows, doc, "cancellable")
        doc = copy.deepcopy(self.flows)
        for step in doc["flows"][1]["steps"]:
            if step["kind"] == "checkpoint-transfer":
                step["progress"] = "indeterminate"
        self.refuses(mp.check_flows, doc, "bytes progress")
        doc = copy.deepcopy(self.flows)
        doc["flows"][0]["steps"] = [s for s in doc["flows"][0]["steps"] if s["kind"] != "advertise"]
        mp.check_flows(doc)

    def test_identity_and_refusals(self):
        doc = copy.deepcopy(self.flows)
        doc["identity"]["in_connection_store"] = True
        self.refuses(mp.check_flows, doc, "never enter")
        doc = copy.deepcopy(self.flows)
        doc["refusals"] = [r for r in doc["refusals"] if r["code"] != "full"]
        self.refuses(mp.check_flows, doc, "missing codes full")
        doc = copy.deepcopy(self.flows)
        next(r for r in doc["refusals"] if r["code"] == "full")["engine"] = "existing"
        self.refuses(mp.check_flows, doc, "name the blocker")
        doc = copy.deepcopy(self.flows)
        doc["refusals"][0]["actions"] = ["retry", "teleport"]
        self.refuses(mp.check_flows, doc, "unknown action")
        doc = copy.deepcopy(self.flows)
        doc["refusals"][0]["text"] = "x" * 161
        self.refuses(mp.check_flows, doc, "1..160")
        doc = copy.deepcopy(self.flows)
        doc["refusals"].reverse()
        self.refuses(mp.check_flows, doc, "sorted")

    def test_body_reject_reasons_cover_engine_enum(self):
        self.assertEqual(len(mp.BODY_REJECT_REASONS), 14)
        doc = copy.deepcopy(self.flows)
        del doc["body_reject_reasons"]["Lead"]
        self.refuses(mp.check_flows, doc, "BodyRejectReason")
        doc = copy.deepcopy(self.flows)
        doc["body_reject_reasons"]["Lead"] = "nope"
        self.refuses(mp.check_flows, doc, "unknown refusal code")

    def test_timing_keys_are_refused_everywhere(self):
        for check, doc in ((mp.check_flows, self.flows), (mp.check_previews, self.previews)):
            mutated = copy.deepcopy(doc)
            mutated["flows" if check is mp.check_flows else "load"][0]["join_timeout_ms"] = 5000
            self.refuses(check, mutated, "engine v0.8.0")
        for key in ("frame_ms", "tick_rate_hz", "p99_duration", "soak_seconds", "min_fps"):
            with self.assertRaises(SchemaError):
                mp.refuse_timing_keys({"a": [{key: 1}]})
        mp.refuse_timing_keys({"ticks": 1, "window_ticks": 2, "latency_ticks": 3})


class BrowserAndConnectionTests(Base):
    def test_browser_rules(self):
        doc = copy.deepcopy(self.browser)
        doc["sources"][1]["needs_directory"] = True
        self.refuses(mp.check_browser, doc, "only the public list")
        doc = copy.deepcopy(self.browser)
        doc["columns"].remove("ping")
        self.refuses(mp.check_browser, doc, "columns")
        doc = copy.deepcopy(self.browser)
        doc["compatibility_rule"]["game_version"] = "same-major"
        self.refuses(mp.check_browser, doc, "same-minor")
        doc = copy.deepcopy(self.browser)
        doc["limits"]["max_favorites"] = 65
        self.refuses(mp.check_browser, doc, "max_favorites")
        doc = copy.deepcopy(self.browser)
        doc["directory_down"]["keep_sources"].remove("lan")
        self.refuses(mp.check_browser, doc, "stays usable")
        doc = copy.deepcopy(self.browser)
        doc["states"]["admission"].append("open")
        self.refuses(mp.check_browser, doc, "states")

    def test_connection_fixture_and_rules(self):
        mp.parse_connections((FIXTURES / "valid-connections.json").read_bytes())
        cases = [
            (lambda d: d["recent"].reverse(), "strictly decreasing"),
            (lambda d: d["recent"][0].__setitem__("password", "x"), "password"),
            (lambda d: d["favorites"][0]["endpoint"].__setitem__("port", 0), "port"),
            (lambda d: d["favorites"][0]["endpoint"].__setitem__("host", "Bad_Host"), "DNS name"),
            (lambda d: d["favorites"][0]["endpoint"].__setitem__("host", "fd00:0::14"), "canonical"),
            (lambda d: d["favorites"].append(copy.deepcopy(d["favorites"][0])), "duplicate"),
            (lambda d: d["recent"][0].__setitem__("last_result", "maybe"), "last_result"),
            (lambda d: d["recent"][0].__setitem__("source", "recent"), "source"),
            (lambda d: d["recent"][0].__setitem__("world_fingerprint", "AB" * 32), "fingerprint"),
            (lambda d: d["recent"][0].update(returning=True, world_fingerprint=None), "fingerprint"),
        ]
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.connections)
                mutate(doc)
                self.refuses(mp.check_connections, doc, fragment)
        with self.assertRaises(SchemaError):
            mp.parse_connections((FIXTURES / "valid-connections.json").read_bytes().rstrip(b"\n"))

    def test_record_connection_is_newest_first_and_bounded(self):
        store = mp.empty_connections()
        for index in range(mp.MAX_RECENT + 3):
            store = mp.record_connection(store, label="World %d" % index,
                                         endpoint={"host": "10.0.0.%d" % (index + 1), "port": 27015},
                                         source="lan", world_fingerprint=None, returning=False,
                                         last_result="joined")
        self.assertEqual(len(store["recent"]), mp.MAX_RECENT)
        self.assertEqual(store["recent"][0]["sequence"], mp.MAX_RECENT + 3)
        self.assertEqual(store["recent"][0]["endpoint"]["host"], "10.0.0.%d" % (mp.MAX_RECENT + 3))
        again = mp.record_connection(store, label="Again", endpoint={"host": "10.0.0.10", "port": 27015},
                                     source="favorites", world_fingerprint="a" * 64, returning=True,
                                     last_result="full")
        self.assertEqual(len(again["recent"]), mp.MAX_RECENT)
        self.assertEqual(sum(r["endpoint"]["host"] == "10.0.0.10" for r in again["recent"]), 1)
        self.assertEqual(again["recent"][0]["last_result"], "full")
        self.assertEqual(len(store["recent"]), mp.MAX_RECENT)

    def test_set_favorite(self):
        store = mp.set_favorite(self.connections, label="Home", endpoint={"host": "10.1.1.1", "port": 1},
                                favorite=True)
        self.assertEqual(len(store["favorites"]), 3)
        store = mp.set_favorite(store, label="Home", endpoint={"host": "10.1.1.1", "port": 1}, favorite=False)
        self.assertEqual(store["favorites"], self.connections["favorites"])
        full = mp.empty_connections()
        for index in range(mp.MAX_FAVORITES):
            full["favorites"].append({"label": "F%d" % index,
                                      "endpoint": {"host": "10.2.%d.%d" % (index // 200, index % 200 + 1),
                                                   "port": 27015}})
        mp.check_connections(full)
        with self.assertRaises(SchemaError):
            mp.set_favorite(full, label="One more", endpoint={"host": "10.9.9.9", "port": 1}, favorite=True)


class AppearanceTests(Base):
    def test_rules(self):
        cases = [
            (lambda d: d["clips"]["core"].append("jump"), "core clips"),
            (lambda d: d["clips"]["procedural"].append("dance"), "procedural"),
            (lambda d: d["body"].__setitem__("motion_preset", "fast"), "motion_preset"),
            (lambda d: d["body"]["kit"].__setitem__("manifest_sha256", "0" * 64), "generated proxy"),
            (lambda d: d["body"]["kit"].__setitem__("source", "body-kit"), "manifest digest"),
            (lambda d: d["camera"].__setitem__("third_person", "always"), "third_person"),
            (lambda d: d["camera"].__setitem__("local_head", "hide-head"), "interior head faces"),
            (lambda d: d["variants"][0]["tints"].__setitem__("accent", "#FFFFFF"), "lowercase"),
            (lambda d: d["variants"][1].__setitem__("tints", dict(d["variants"][0]["tints"])), "duplicate"),
            (lambda d: d["variants"].reverse(), "sorted"),
            (lambda d: d["limits"].__setitem__("max_detailed_rigs", 33), "max_detailed_rigs"),
        ]
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.appearance)
                mutate(doc)
                self.refuses(mp.check_appearance, doc, fragment)

    def test_select_variant_is_stable(self):
        ids = [row["id"] for row in self.appearance["variants"]]
        self.assertEqual(mp.select_variant("player-1", self.appearance), "ember")
        picks = {mp.select_variant("player-%d" % index, self.appearance) for index in range(64)}
        self.assertEqual(picks, set(ids))
        with self.assertRaises(SchemaError):
            mp.select_variant("", self.appearance)


class AiPlayerTests(Base):
    def check(self, doc):
        return mp.check_ai_players(doc, mp.session_capacity(self.flows), "player-biped")

    def test_rules(self):
        cases = [
            (lambda d: d["client"].__setitem__("admission", "trusted"), "human admission"),
            (lambda d: d["client"].__setitem__("input", "teleport"), "human admission"),
            (lambda d: d["client"].__setitem__("profile", "bot-biped"), "player avatar profile"),
            (lambda d: d["stuck_recovery"]["steps"].insert(0, "teleport"), "never teleport"),
            (lambda d: d["stuck_recovery"]["steps"].pop(), "disconnect-reconnect"),
            (lambda d: d["goals"][0].__setitem__("waypoints", 999), "waypoints"),
            (lambda d: d["goals"][0].__setitem__("kind", "fly"), "goal kind"),
            (lambda d: d["scenarios"][0].__setitem__("humans", 0), "exactly both slots"),
            (lambda d: d["scenarios"][0]["bots"][0].__setitem__("count", 2), "lockstep capacity"),
            (lambda d: d["scenarios"][1]["bots"][2].__setitem__("count", 14), "max_bots_per_host"),
            (lambda d: d["scenarios"][1].__setitem__("humans", 60), "capacity"),
            (lambda d: d["scenarios"][2]["reconnects"][0].__setitem__("bot", 2), "reconnects.bot"),
            (lambda d: d["scenarios"][2]["reconnects"][0].__setitem__("leave_tick", 3550), "rejoin before"),
            (lambda d: d["scenarios"][2].__setitem__("ticks", 36001), "ticks"),
            (lambda d: d["scenarios"][2].__setitem__("seed", -1), "seed"),
            (lambda d: d["scenarios"][2]["bots"][0].__setitem__("goal", "nope"), "unknown goal"),
        ]
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.ai)
                mutate(doc)
                self.refuses(self.check, doc, fragment)

    def test_overlapping_reconnect_is_refused(self):
        doc = copy.deepcopy(self.ai)
        scenario = doc["scenarios"][2]
        scenario["reconnects"].append({"bot": 0, "leave_tick": 950, "rejoin_after_ticks": 10})
        self.refuses(self.check, doc, "before it rejoined")

    def test_roster_is_deterministic(self):
        roster = mp.expand_roster(self.ai, "mixed-edits")
        self.assertEqual([row["goal"] for row in roster],
                         ["follow-human", "shoreline", "shoreline", "visit-edits", "visit-edits", "visit-edits"])
        self.assertEqual(roster[0], {"index": 0, "identity": "bot-mixed-edits-00", "goal": "follow-human",
                                     "seed": 2291692993})
        self.assertEqual(roster, mp.expand_roster(copy.deepcopy(self.ai), "mixed-edits"))
        self.assertEqual(len({row["seed"] for row in roster}), len(roster))
        with self.assertRaises(SchemaError):
            mp.expand_roster(self.ai, "missing")


class LockstepBotSlotTests(Base):
    """Owner ruling: a seeded network bot may take one of the two lockstep slots."""

    def ai_check(self, doc, flows=None):
        flows = flows or self.flows
        return mp.check_ai_players(doc, mp.session_capacity(flows), "player-biped", mp.session_bot_slots(flows))

    def lockstep_scenario(self, doc):
        return next(row for row in doc["scenarios"] if row["session_model"] == "lockstep")

    def test_session_model_declares_one_bot_slot(self):
        models = {row["id"]: row for row in self.flows["session_models"]}
        self.assertEqual((models["lockstep"]["max_peers"], models["lockstep"]["max_bot_peers"]), (2, 1))
        self.assertEqual(models["authoritative"]["max_bot_peers"], mp.MAX_BOTS_PER_HOST)
        self.assertEqual(mp.session_bot_slots(self.flows), {"authoritative": 16, "lockstep": 1})
        for value, fragment in ((2, "max_bot_peers"), (0, "max_bot_peers")):
            with self.subTest(value=value):
                doc = copy.deepcopy(self.flows)
                doc["session_models"][1]["max_bot_peers"] = value
                self.refuses(mp.check_flows, doc, fragment)
        doc = copy.deepcopy(self.flows)
        doc["session_models"][0]["max_bot_peers"] = 17
        self.refuses(mp.check_flows, doc, "max_bot_peers")
        doc = copy.deepcopy(self.flows)
        del doc["session_models"][1]["max_bot_peers"]
        self.refuses(mp.check_flows, doc, "max_bot_peers")

    def test_one_human_one_bot_lockstep_is_accepted(self):
        scenario = self.lockstep_scenario(self.ai)
        self.assertEqual((scenario["humans"], sum(e["count"] for e in scenario["bots"])), (1, 1))
        self.ai_check(self.ai)
        roster = mp.expand_roster(self.ai, scenario["id"])
        self.assertEqual([row["identity"] for row in roster], ["bot-lockstep-bot-peer-00"])
        # The bot reconnects as an established lockstep peer with the same identity.
        self.assertEqual(scenario["reconnects"][0]["bot"], 0)
        self.assertEqual(roster, mp.expand_roster(copy.deepcopy(self.ai), scenario["id"]))
        load = next(row for row in self.previews["load"] if row["session_model"] == "lockstep")
        self.assertEqual((load["humans"], load["bots"]), (1, 1))
        mp.check_previews(self.previews, self.flows, self.ai)
        bots_slice = next(row for row in self.previews["previews"] if row["slice"] == "bots")
        self.assertIn(scenario["id"], bots_slice["bot_scenarios"])
        # Two humans with no bot still fill a lockstep session.
        doc = copy.deepcopy(self.previews)
        next(row for row in doc["load"] if row["session_model"] == "lockstep").update(humans=2, bots=0)
        mp.check_previews(doc, self.flows, self.ai)

    def test_lockstep_population_refusals(self):
        cases = [
            ({"humans": 0, "count": 2}, "lockstep bot slots 1"),
            ({"humans": 0, "count": 1}, "exactly both slots"),
            ({"humans": 1, "count": 2}, "lockstep capacity"),
            ({"humans": 2, "count": 1}, "lockstep capacity"),
        ]
        for case, fragment in cases:
            with self.subTest(case=case):
                doc = copy.deepcopy(self.ai)
                scenario = self.lockstep_scenario(doc)
                scenario["humans"] = case["humans"]
                scenario["bots"][0]["count"] = case["count"]
                self.refuses(self.ai_check, doc, fragment)
        doc = copy.deepcopy(self.previews)
        next(row for row in doc["load"] if row["session_model"] == "lockstep").update(humans=0, bots=2)
        self.refuses(mp.check_previews, doc, "lockstep bot slots 1", self.flows, self.ai)
        # Without the flows document the built-in session models apply the same slot.
        self.refuses(mp.check_previews, doc, "lockstep bot slots 1")


class OwnerLimitTests(Base):
    """Limits the lockstep ruling keeps unchanged: 16 bots per host, 64/16/256 list caps."""

    def test_shipped_limits(self):
        self.assertEqual(mp.MAX_BOTS_PER_HOST, 16)
        self.assertEqual(self.ai["limits"]["max_bots_per_host"], 16)
        self.assertEqual(mp.BROWSER_LIMITS["max_favorites"], 64)
        self.assertEqual(mp.BROWSER_LIMITS["max_recent"], 16)
        self.assertEqual(mp.BROWSER_LIMITS["max_entries"], 256)
        limits = self.browser["limits"]
        self.assertEqual((limits["max_favorites"], limits["max_recent"], limits["max_entries"]), (64, 16, 256))

    def test_bots_per_host_cap(self):
        check = lambda doc: mp.check_ai_players(doc, mp.session_capacity(self.flows), "player-biped",
                                                 mp.session_bot_slots(self.flows))
        doc = copy.deepcopy(self.ai)
        doc["limits"]["max_bots_per_host"] = 17
        self.refuses(check, doc, "limits.max_bots_per_host")
        doc = copy.deepcopy(self.ai)
        scenario = next(row for row in doc["scenarios"] if row["id"] == "pair-wander")
        scenario["bots"][0]["count"] = 16
        check(doc)
        scenario["bots"][0]["count"] = 17
        self.refuses(check, doc, "bots.count")
        scenario["bots"] = [{"goal": "follow-human", "count": 8}, {"goal": "wander", "count": 9}]
        self.refuses(check, doc, "17 bots exceed max_bots_per_host")
        doc = copy.deepcopy(self.previews)
        doc["load"][0].update(humans=1, bots=17, concurrent_joins=1)
        self.refuses(mp.check_previews, doc, "max_bots_per_host", self.flows, self.ai)
        doc["load"][0].update(bots=16)
        mp.check_previews(doc, self.flows, self.ai)

    def test_list_caps(self):
        for key, cap in (("max_entries", 256), ("max_favorites", 64), ("max_recent", 16)):
            with self.subTest(key=key):
                doc = copy.deepcopy(self.browser)
                doc["limits"][key] = cap
                mp.check_browser(doc)
                doc["limits"][key] = cap + 1
                self.refuses(mp.check_browser, doc, "limits." + key)
        favorites = [{"label": "f%d" % i, "endpoint": {"host": "10.1.0.%d" % i, "port": 7777}}
                     for i in range(65)]
        store = mp.empty_connections()
        store["favorites"] = favorites[:64]
        mp.check_connections(store)
        store["favorites"] = favorites
        self.refuses(mp.check_connections, store, "favorites")
        recent = [{"sequence": 100 - i, "label": "r%d" % i, "endpoint": {"host": "10.2.0.%d" % i, "port": 7777},
                   "source": "direct", "world_fingerprint": None, "returning": False, "last_result": "joined"}
                  for i in range(17)]
        store = mp.empty_connections()
        store["recent"] = recent[:16]
        mp.check_connections(store)
        store["recent"] = recent
        self.refuses(mp.check_connections, store, "recent")


class PreviewTests(Base):
    def check(self, doc):
        return mp.check_previews(doc, self.flows, self.ai)

    def test_rules(self):
        cases = [
            (lambda d: d["previews"].reverse(), "in order"),
            (lambda d: d["previews"][0].__setitem__("bot_scenarios", ["pair-wander"]), "only the bots slice"),
            (lambda d: d["previews"][4].__setitem__("bot_scenarios", ["missing"]), "unknown scenario"),
            (lambda d: d["previews"][2]["flows"].remove("reconnect-returning"), "reconnect flow"),
            (lambda d: d["previews"][4].__setitem__("browser", False), "browser"),
            (lambda d: d["previews"][4].__setitem__("session_models", ["authoritative"]), "both session models"),
            (lambda d: d["evidence"].remove("native-captures"), "evidence"),
            (lambda d: d["faults"].pop(), "missing"),
            (lambda d: d["faults"][0].__setitem__("expect", "converge"), "must expect"),
            (lambda d: next(f for f in d["faults"] if f["kind"] == "network-conditions").pop("drop_one_in"),
             "drop_one_in"),
            (lambda d: d["faults"][0].__setitem__("kind", "meteor"), "unknown fault kind"),
            (lambda d: d["load"][0].__setitem__("humans", 70), "humans"),
            (lambda d: d["load"][2].__setitem__("humans", 0), "exactly both slots"),
            (lambda d: d["load"][2].__setitem__("humans", 2), "lockstep capacity"),
            (lambda d: d["load"][0].__setitem__("concurrent_joins", 99), "concurrent_joins"),
            (lambda d: d["load"].pop(), "per session model"),
            (lambda d: d["load_report"].remove("refused"), "load_report"),
        ]
        for mutate, fragment in cases:
            with self.subTest(fragment=fragment):
                doc = copy.deepcopy(self.previews)
                mutate(doc)
                self.refuses(self.check, doc, fragment)

    def test_refusal_expectations_track_flow_codes(self):
        flows = copy.deepcopy(self.flows)
        flows["refusals"] = [r for r in flows["refusals"] if r["code"] != "full"]
        with self.assertRaises(SchemaError):
            mp.check_previews(self.previews, flows, self.ai)

    def test_counts_only(self):
        text = (ROOT / mp.PREVIEWS_PATH).read_text("utf-8")
        for word in ("_ms", "seconds", "fps", "duration", "budget"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
