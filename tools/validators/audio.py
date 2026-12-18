"""Environmental audio authoring: soundscape, acoustic profiles and event coverage.

Three game-owned documents live in content/audio/. They describe intent and
coverage only; no audio payload is ever stored in this repository. Event ids
must exist in the pinned engine bank inventory, tools/lumlib/engine_audio_inventory.json,
unless a coverage row records them as missing from the bank. A weather loop may
name a pending placeholder event that the bank does not have yet; it is
accepted only with --allow-pending, and its coverage row must record it as
missing from the bank.

The engine does not load these documents yet. Engine issue d-addison/luminumbra#2439
adds the engine-side audio authoring schemas; until then these files record the
game's tuning and the coverage matrix in a form that a later exporter can map.

v1 has no accepted state: every implemented coverage row is pending the owner's
native listening window and carries null native evidence.
"""

import re
from decimal import Decimal

from lumlib import audio_model
from lumlib.engine_inventory import capture_source, parse_author_bytes
from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab

INVENTORY_SCHEMA = "luminumbra.game.engine-audio-inventory.v1"
INVENTORY_PATH = "tools/lumlib/engine_audio_inventory.json"
BIOME_INVENTORY_PATH = "tools/lumlib/engine_inventory.json"
SOUNDSCAPE_SCHEMA = "luminumbra.game.soundscape.v1"
PROFILES_SCHEMA = "luminumbra.game.acoustic-profiles.v1"
COVERAGE_SCHEMA = "luminumbra.game.audio-event-coverage.v1"
SOUNDSCAPE_PATH = "content/audio/soundscape.json"
PROFILES_PATH = "content/audio/acoustic_profiles.json"
COVERAGE_PATH = "content/audio/event_coverage.json"

REVISION_RE = re.compile(r"[0-9a-f]{40}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
EVENT_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
PRESET_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")
TEST_REF_RE = re.compile(r"test/[A-Za-z0-9_][A-Za-z0-9_./-]{0,159}")
BANK_SOURCES = {"music": "data/audio/music.bank.json", "sfx_main": "data/audio/sfx_main.bank.json"}
BUSES = ("ambient", "events", "music", "sfx", "ui")
TUNING_STATES = ("engine-baseline", "authored")
LAYER_GATES = ("always", "day", "night", "near-water", "near-waterfall")
LOOP_INPUTS = ("precipitation", "storm", "snow", "fog")
THUNDER_SOURCES = ("strike-schedule",)
CATEGORIES = ("ambience", "footstep", "music", "thunder", "transition", "ui", "weather")
BANK_STATUSES = ("present", "missing-from-bank", "not-implemented", "no-event")
OFFLINE_STATUSES = ("engine-headless-test", "untested", "not-implemented")
NATIVE_PENDING = "pending-owner-window"
NATIVE_STATUSES = (NATIVE_PENDING, "not-implemented")
MAX_ROWS = 256
MAX_LAYERS = 32
MAX_TRIGGER_CHARS = 200
MAX_PEAK_GAIN_LIMIT = Decimal(4)
MAX_IR_SECONDS = Decimal(10)
IR_SAMPLE_RATES = (44100, 48000)


def _fail(where, message):
    raise SchemaError("%s: %s" % (where, message))


def _number(value, low, high, where, *, low_open=False):
    """Require an int or Decimal (not bool) in the given range and return it as Decimal."""
    if type(value) not in (int, Decimal):
        _fail(where, "requires a number")
    number = Decimal(value)
    if number < Decimal(low) or number > Decimal(high) or (low_open and number == Decimal(low)):
        _fail(where, "requires a number in %s%s..%s" % ("(" if low_open else "", low, high))
    return number


def _enum(value, allowed, where):
    if not isinstance(value, str) or value not in allowed:
        _fail(where, "must be one of " + ", ".join(allowed))
    return value


def _ids(rows, where):
    ids = [row["id"] for row in rows]
    for name in ids:
        if not is_kebab(name) or len(name) > 64:
            _fail(where, "ids require lowercase kebab-case of at most 64 bytes")
    if len(set(ids)) != len(ids):
        _fail(where, "duplicate id")
    if ids != sorted(ids):
        _fail(where, "must be sorted by id")
    return ids


def _revision(obj, inventory, where):
    value = obj["engine_revision"]
    if not isinstance(value, str) or not REVISION_RE.fullmatch(value):
        _fail(where, "engine_revision requires 40 lowercase hex")
    if value != inventory["engine_revision"]:
        _fail(where, "engine_revision must match the pinned engine audio inventory")


# ---------------------------------------------------------------- inventory


def validate_inventory(obj):
    check_schema_id(obj, INVENTORY_SCHEMA, "audio inventory")
    check_keys(obj, {"schema", "engine_revision", "buses", "banks"}, set(), "audio inventory")
    if not isinstance(obj["engine_revision"], str) or not REVISION_RE.fullmatch(obj["engine_revision"]):
        _fail("audio inventory", "invalid engine revision")
    if obj["buses"] != list(BUSES):
        _fail("audio inventory", "buses must be exactly " + ", ".join(BUSES))
    banks = obj["banks"]
    if not isinstance(banks, list) or [b.get("bank") if isinstance(b, dict) else None
                                       for b in banks] != sorted(BANK_SOURCES):
        _fail("audio inventory", "banks must list " + ", ".join(sorted(BANK_SOURCES)) + " in order")
    seen = set()
    for bank in banks:
        where = "audio inventory bank " + bank["bank"]
        check_keys(bank, {"bank", "source", "sha256", "events"}, set(), where)
        if bank["source"] != BANK_SOURCES[bank["bank"]]:
            _fail(where, "unexpected source path")
        if not isinstance(bank["sha256"], str) or not SHA256_RE.fullmatch(bank["sha256"]):
            _fail(where, "invalid source SHA-256")
        events = bank["events"]
        if not isinstance(events, list) or not events:
            _fail(where, "events must be a nonempty list")
        names = []
        for row in events:
            check_keys(row, {"event", "looping", "positional"}, set(), where)
            if not isinstance(row["event"], str) or not EVENT_RE.fullmatch(row["event"]):
                _fail(where, "invalid event name")
            if type(row["looping"]) is not bool or type(row["positional"]) is not bool:
                _fail(where, "looping and positional must be booleans")
            names.append(row["event"])
        if names != sorted(names) or len(set(names)) != len(names):
            _fail(where, "events must be unique and sorted")
        if seen & set(names):
            _fail(where, "event repeated across banks")
        seen.update(names)
    return obj


def load_inventory(root):
    raw = capture_source(root, INVENTORY_PATH)
    return validate_inventory(parse_author_bytes(raw, INVENTORY_PATH))


def inventory_events(inventory):
    """Map each pinned event name to its bank row."""
    return {row["event"]: dict(row, bank=bank["bank"])
            for bank in inventory["banks"] for row in bank["events"]}


def verify_engine_sources(inventory, engine_root):
    """Explicit refresh check against an engine checkout at the pinned revision.

    The caller verifies the checkout revision. Bank files may carry a BOM; the
    event set and flags are compared, and the raw bytes must match the pin.
    """
    import hashlib
    import json

    validate_inventory(inventory)
    for bank in inventory["banks"]:
        raw = capture_source(engine_root, bank["source"])
        if hashlib.sha256(raw).hexdigest() != bank["sha256"]:
            raise SchemaError("audio inventory: source hash mismatch: " + bank["source"])
        obj = json.loads(raw.decode("utf-8-sig"))
        events = [{"event": name,
                   "looping": bool(obj["events"][name].get("looping", False)),
                   "positional": bool(obj["events"][name].get("is_3d", False))}
                  for name in sorted(obj["events"])]
        if obj.get("bank_id") != bank["bank"] or events != bank["events"]:
            raise SchemaError("audio inventory: event set mismatch: " + bank["source"])


# ---------------------------------------------------------------- soundscape


def _event(value, events, where):
    if not isinstance(value, str) or value not in events:
        _fail(where, "event must name a pinned engine bank event")
    return events[value]


def _loop_event(value, events, where, allow_pending, release):
    """A weather loop event: a pinned bank event, or a pending placeholder name the bank lacks."""
    if isinstance(value, str) and value in events:
        return
    if not isinstance(value, str) or not EVENT_RE.fullmatch(value):
        _fail(where, "event must name a pinned engine bank event or a pending placeholder event")
    if release or not allow_pending:
        _fail(where, "event %s is a pending placeholder absent from the pinned banks; "
              "not allowed in this mode" % value)


def pending_events(obj, inventory):
    """Sorted weather loop events that are pending placeholders (absent from the pinned banks)."""
    events = inventory_events(inventory)
    return sorted({loop["event"] for loop in obj["weather_loops"] if loop["event"] not in events})


def select_weather_loops(obj, inputs, playing=()):
    """Return the sorted ids of the weather loops that play at the given input levels.

    inputs maps every loop input name to a level in 0..1 (see
    audio_model.weather_inputs). A silent loop starts when its input rises above
    start_above. A loop in playing keeps playing until its input falls below
    stop_below.
    """
    if set(inputs) != set(LOOP_INPUTS):
        raise ValueError("inputs must give exactly " + ", ".join(LOOP_INPUTS))
    selected = []
    for loop in obj["weather_loops"]:
        level = Decimal(str(inputs[loop["input"]]))
        if loop["id"] in playing:
            on = level >= Decimal(loop["stop_below"])
        else:
            on = level > Decimal(loop["start_above"])
        if on:
            selected.append(loop["id"])
    return sorted(selected)


def check_soundscape(obj, inventory, *, allow_pending=True, release=False):
    """Validate a soundscape document and return its {id: event} map."""
    events = inventory_events(inventory)
    check_schema_id(obj, SOUNDSCAPE_SCHEMA, "soundscape")
    check_keys(obj, {"schema", "pack", "engine_revision", "ambient_layers", "weather_loops",
                     "thunder", "transitions"}, set(), "soundscape")
    _revision(obj, inventory, "soundscape")
    pack = obj["pack"]
    check_keys(pack, {"id", "version", "tuning_state"}, set(), "soundscape.pack")
    if not is_kebab(pack["id"]) or len(pack["id"]) > 64:
        _fail("soundscape.pack.id", "requires lowercase kebab-case")
    if type(pack["version"]) is not int or not 1 <= pack["version"] <= 65535:
        _fail("soundscape.pack.version", "requires integer in 1..65535")
    _enum(pack["tuning_state"], TUNING_STATES, "soundscape.pack.tuning_state")
    used = {}

    layers = obj["ambient_layers"]
    if not isinstance(layers, list) or not 1 <= len(layers) <= MAX_LAYERS:
        _fail("ambient_layers", "requires a list of 1..%d layers" % MAX_LAYERS)
    for layer in layers:
        check_keys(layer, {"id", "event", "bus", "gate", "crossfade_tau_s", "wind_modulation"},
                   set(), "ambient layer")
    _ids(layers, "ambient_layers")
    gates = {}
    for layer in layers:
        where = "ambient layer " + layer["id"]
        _event(layer["event"], events, where)
        if layer["bus"] != "ambient":
            _fail(where, "ambient layers route to the ambient bus")
        gate = _enum(layer["gate"], LAYER_GATES, where + ".gate")
        gates.setdefault(gate, []).append(layer)
        if gate in ("day", "night"):
            _number(layer["crossfade_tau_s"], 0, 10, where + ".crossfade_tau_s", low_open=True)
        elif layer["crossfade_tau_s"] is not None:
            _fail(where, "crossfade_tau_s applies only to day and night beds")
        mod = layer["wind_modulation"]
        if mod is not None:
            check_keys(mod, {"calm_gain", "full_gain", "full_at_m_s"}, set(), where + ".wind_modulation")
            calm = _number(mod["calm_gain"], 0, 2, where + ".calm_gain")
            full = _number(mod["full_gain"], 0, 2, where + ".full_gain")
            if full < calm:
                _fail(where, "full_gain must be at least calm_gain")
            _number(mod["full_at_m_s"], 0, 60, where + ".full_at_m_s", low_open=True)
        used[layer["id"]] = layer["event"]
    for gate in ("day", "night"):
        if len(gates.get(gate, [])) > 1:
            _fail("ambient_layers", "at most one %s bed" % gate)
    if bool(gates.get("day")) != bool(gates.get("night")):
        _fail("ambient_layers", "day and night beds come as a crossfade pair")
    if gates.get("day") and gates["day"][0]["crossfade_tau_s"] != gates["night"][0]["crossfade_tau_s"]:
        _fail("ambient_layers", "day and night beds share one crossfade time")

    loops = obj["weather_loops"]
    if not isinstance(loops, list) or len(loops) > MAX_LAYERS:
        _fail("weather_loops", "requires a list of at most %d loops" % MAX_LAYERS)
    for loop in loops:
        check_keys(loop, {"id", "event", "bus", "input", "start_above", "stop_below"}, set(), "weather loop")
    _ids(loops, "weather_loops")
    for loop in loops:
        where = "weather loop " + loop["id"]
        _loop_event(loop["event"], events, where, allow_pending, release)
        if loop["bus"] != "ambient":
            _fail(where, "weather loops route to the ambient bus")
        _enum(loop["input"], LOOP_INPUTS, where + ".input")
        start = _number(loop["start_above"], 0, 1, where + ".start_above")
        stop = _number(loop["stop_below"], 0, 1, where + ".stop_below")
        if not stop < start:
            _fail(where, "stop_below must be below start_above (hysteresis)")
        used[loop["id"]] = loop["event"]

    thunder = obj["thunder"]
    if thunder is not None:
        check_keys(thunder, {"id", "event", "bus", "source", "speed_of_sound_m_s",
                             "half_gain_distance_m", "fallback"}, set(), "thunder")
        _ids([thunder], "thunder")
        _event(thunder["event"], events, "thunder")
        if thunder["bus"] != "events":
            _fail("thunder", "thunder routes to the events bus")
        _enum(thunder["source"], THUNDER_SOURCES, "thunder.source")
        _number(thunder["speed_of_sound_m_s"], 300, 360, "thunder.speed_of_sound_m_s")
        _number(thunder["half_gain_distance_m"], 0, 20000, "thunder.half_gain_distance_m", low_open=True)
        fallback = thunder["fallback"]
        if fallback is not None:
            check_keys(fallback, {"precipitation_above", "interval_s"}, set(), "thunder.fallback")
            _number(fallback["precipitation_above"], 0, 1, "thunder.fallback.precipitation_above")
            _number(fallback["interval_s"], 5, 600, "thunder.fallback.interval_s")
        if thunder["id"] in used:
            _fail("thunder", "id repeats another soundscape id")
        used[thunder["id"]] = thunder["event"]

    transitions = obj["transitions"]
    if not isinstance(transitions, list) or len(transitions) > MAX_LAYERS:
        _fail("transitions", "requires a list of at most %d transitions" % MAX_LAYERS)
    for item in transitions:
        check_keys(item, {"id", "event", "bus", "music", "sun_elevation"}, set(), "transition")
    _ids(transitions, "transitions")
    for item in transitions:
        where = "transition " + item["id"]
        _event(item["event"], events, where)
        if item["bus"] != "events":
            _fail(where, "transition stings route to the events bus")
        if item["music"] is not None and _event(item["music"], events, where + ".music")["bank"] != "music":
            _fail(where, "music must name a music bank event")
        elevation = _number(item["sun_elevation"], -1, 1, where + ".sun_elevation")
        if elevation == 0:
            _fail(where, "sun_elevation must sit off the horizon so the cue fires once per crossing")
        if item["id"] in used:
            _fail(where, "id repeats another soundscape id")
        used[item["id"]] = item["event"]
    if len(used) != len(layers) + len(loops) + (thunder is not None) + len(transitions):
        _fail("soundscape", "ids must be unique across sections")
    return used


# ---------------------------------------------------------------- acoustic profiles


def _impulse_response(value, where):
    """The reserved convolution slot: null, or an identity for a privately supplied file."""
    if value is None:
        return
    check_keys(value, {"id", "sha256", "sample_rate_hz", "seconds", "supply"}, set(), where)
    if not is_kebab(value["id"]) or len(value["id"]) > 64:
        _fail(where, "id requires lowercase kebab-case")
    if not isinstance(value["sha256"], str) or not SHA256_RE.fullmatch(value["sha256"]):
        _fail(where, "sha256 requires 64 lowercase hex")
    if value["sample_rate_hz"] not in IR_SAMPLE_RATES or type(value["sample_rate_hz"]) is not int:
        _fail(where, "sample_rate_hz must be 44100 or 48000")
    _number(value["seconds"], 0, MAX_IR_SECONDS, where + ".seconds", low_open=True)
    if value["supply"] != "private":
        _fail(where, "impulse responses are supplied privately, never stored in this repository")


def check_profiles(obj, inventory, biomes):
    check_schema_id(obj, PROFILES_SCHEMA, "acoustic profiles")
    check_keys(obj, {"schema", "tuning_state", "engine_revision", "max_coherent_peak_gain", "profiles"},
               set(), "acoustic profiles")
    _enum(obj["tuning_state"], TUNING_STATES, "acoustic profiles.tuning_state")
    _revision(obj, inventory, "acoustic profiles")
    limit = _number(obj["max_coherent_peak_gain"], 1, MAX_PEAK_GAIN_LIMIT, "max_coherent_peak_gain")
    profiles = obj["profiles"]
    if not isinstance(profiles, list):
        _fail("profiles", "requires a list")
    names = []
    for row in profiles:
        check_keys(row, {"biome", "preset", "wet", "dry", "decay_s", "impulse_response"}, set(), "profile")
        names.append(row["biome"])
    if names != sorted(biomes):
        _fail("profiles", "requires exactly one profile per pinned engine biome, sorted by biome: "
              + ", ".join(sorted(biomes)))
    for row in profiles:
        where = "profile " + row["biome"]
        if not isinstance(row["preset"], str) or not PRESET_RE.fullmatch(row["preset"]):
            _fail(where, "preset requires a lowercase snake_case label")
        wet = _number(row["wet"], 0, 1, where + ".wet")
        dry = _number(row["dry"], 0, 1, where + ".dry")
        decay = _number(row["decay_s"], Decimal("0.3"), 3, where + ".decay_s")
        if wet + dry == 0:
            _fail(where, "wet and dry cannot both be silent")
        peak = audio_model.coherent_peak_gain(wet, dry, decay)
        if peak > float(limit):
            _fail(where, "coherent peak gain %.3f exceeds max_coherent_peak_gain %s" % (peak, limit))
        _impulse_response(row["impulse_response"], where + ".impulse_response")
    return obj


def measure_profiles(obj):
    """Offline measurements for each profile, in profile order."""
    rows = []
    for row in obj["profiles"]:
        rows.append({
            "biome": row["biome"],
            "authored_decay_s": float(row["decay_s"]),
            "proxy_feedback": round(audio_model.proxy_feedback(row["decay_s"]), 4),
            "proxy_t60_s": round(audio_model.proxy_t60_s(row["decay_s"]), 3),
            "coherent_peak_gain": round(audio_model.coherent_peak_gain(row["wet"], row["dry"], row["decay_s"]), 4),
        })
    return rows


# ---------------------------------------------------------------- coverage


def check_coverage(obj, inventory, soundscape_ids, *, allow_pending=True, release=False):
    events = inventory_events(inventory)
    check_schema_id(obj, COVERAGE_SCHEMA, "coverage")
    check_keys(obj, {"schema", "engine_revision", "rows"}, set(), "coverage")
    _revision(obj, inventory, "coverage")
    rows = obj["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        _fail("rows", "requires a list of 1..%d rows" % MAX_ROWS)
    keys = {"id", "category", "event", "bank_status", "soundscape_ref", "trigger", "offline_status",
            "offline_refs", "native_status", "native_evidence"}
    for row in rows:
        check_keys(row, keys, set(), "coverage row")
    _ids(rows, "rows")
    covered, categories = set(), set()
    for row in rows:
        where = "coverage row " + row["id"]
        categories.add(_enum(row["category"], CATEGORIES, where + ".category"))
        status = _enum(row["bank_status"], BANK_STATUSES, where + ".bank_status")
        event = row["event"]
        if status == "present":
            _event(event, events, where)
        elif status == "missing-from-bank":
            if not isinstance(event, str) or not EVENT_RE.fullmatch(event) or event in events:
                _fail(where, "missing-from-bank requires an event name absent from the pinned banks")
        elif event is not None:
            _fail(where, "event must be null when bank_status is " + status)
        trigger = row["trigger"]
        if not isinstance(trigger, str) or not 1 <= len(trigger) <= MAX_TRIGGER_CHARS or "\n" in trigger:
            _fail(where, "trigger requires one line of 1..%d characters" % MAX_TRIGGER_CHARS)
        ref = row["soundscape_ref"]
        if ref is not None:
            if ref not in soundscape_ids:
                _fail(where, "soundscape_ref must name a soundscape id")
            if soundscape_ids[ref] != event:
                _fail(where, "event must equal the referenced soundscape entry's event")
            covered.add(ref)
        offline = _enum(row["offline_status"], OFFLINE_STATUSES, where + ".offline_status")
        refs = row["offline_refs"]
        if not isinstance(refs, list) or refs != sorted(set(refs)):
            _fail(where, "offline_refs requires a sorted unique list")
        for item in refs:
            if not isinstance(item, str) or not TEST_REF_RE.fullmatch(item) or ".." in item:
                _fail(where, "offline_refs entries are engine test paths under test/")
        if (offline == "engine-headless-test") != bool(refs):
            _fail(where, "offline_refs are required exactly when offline_status is engine-headless-test")
        native = _enum(row["native_status"], NATIVE_STATUSES, where + ".native_status")
        not_implemented = status == "not-implemented"
        if not_implemented != (offline == "not-implemented") or not_implemented != (native == "not-implemented"):
            _fail(where, "not-implemented must agree across bank_status, offline_status and native_status")
        if row["native_evidence"] is not None:
            _fail(where, "native_evidence must be null; v1 records no native acceptance")
        if native == NATIVE_PENDING and (release or not allow_pending):
            _fail(where, "native_status pending-owner-window is not allowed in this mode")
    missing = sorted(set(CATEGORIES) - categories)
    if missing:
        _fail("rows", "missing categories: " + ", ".join(missing))
    uncovered = sorted(set(soundscape_ids) - covered)
    if uncovered:
        _fail("rows", "soundscape entries without a coverage row: " + ", ".join(uncovered))
    return obj


# ---------------------------------------------------------------- registry


def _load(root, path):
    return parse_author_bytes(capture_source(root, path), path)


def _biomes(root):
    from lumlib.engine_inventory import load_inventory as load_biome_inventory

    return [row["name"] for row in load_biome_inventory(root)["biomes"]["entries"]]


def _registered(path, obj, ctx, expected, checker):
    try:
        if path != expected:
            raise SchemaError("must live at " + expected)
        if ctx.raw is not None:
            parse_author_bytes(ctx.raw, path)
        checker(obj, ctx, load_inventory(ctx.root))
    except (SchemaError, OSError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


def validate_soundscape(path, obj, ctx):
    return _registered(path, obj, ctx, SOUNDSCAPE_PATH,
                       lambda o, c, inv: check_soundscape(o, inv, allow_pending=c.allow_pending,
                                                          release=c.release))


def validate_profiles(path, obj, ctx):
    return _registered(path, obj, ctx, PROFILES_PATH,
                       lambda o, c, inv: check_profiles(o, inv, _biomes(c.root)))


def _coverage(obj, ctx, inventory):
    try:
        soundscape_ids = check_soundscape(_load(ctx.root, SOUNDSCAPE_PATH), inventory)
    except SchemaError as exc:
        raise SchemaError("cannot check coverage until %s validates (%s)" % (SOUNDSCAPE_PATH, exc)) from None
    check_coverage(obj, inventory, soundscape_ids, allow_pending=ctx.allow_pending, release=ctx.release)


def validate_coverage(path, obj, ctx):
    return _registered(path, obj, ctx, COVERAGE_PATH, _coverage)


SCHEMAS = {
    SOUNDSCAPE_SCHEMA: validate_soundscape,
    PROFILES_SCHEMA: validate_profiles,
    COVERAGE_SCHEMA: validate_coverage,
}
