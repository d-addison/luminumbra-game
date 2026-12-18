"""Engine compatibility fixtures captured before game extraction (issue #5).

A fixture records what a pinned engine build produces in headless, deterministic
server runs: the world hash, per-system sub-hashes, entity counts, the ordered
per-stage simulation work trace and the save summary. Moving game code out of
the engine (#6, #7) must reproduce these values exactly.

This module is pure. It defines the cases, normalises engine artifacts and
compares fixtures; tools/capture_engine_compat.py runs the engine.

Normalisation keeps values the engine reports as deterministic and drops
wall-clock observations. It refuses members it does not recognise, so a new
engine artifact member stops the capture instead of entering a fixture
unreviewed.
"""

import decimal
import hashlib
import json
import re

RUN_SCHEMA = "luminumbra.game.engine-compat-run.v1"
CONFIG_SCHEMA = "luminumbra.game.engine-compat-config.v1"
INDEX_SCHEMA = "luminumbra.game.engine-compat-index.v1"

FIXTURE_DIR = "docs/evidence/engine-compat"
INDEX_NAME = "index.json"
CONFIG_NAME = "config-positions.json"
CONFIG_SOURCE = "src/luminumbra_common/core/ConfigSchema.json"
PRODUCER = "luminumbra_server_app"
ENGINE_REPOSITORY = "d-addison/luminumbra"

HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
CASE_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*\Z")

# Arguments shared by every case. Ninety ticks is the engine's own smoke default
# (three seconds at 30 Hz). Each process gets a fresh runtime root, so the
# engine's default world id and save location never reach a fixture.
SEED = "1337"
TICKS = "90"
COMMON_ARGS = ("--seed", SEED, "--preset", "default", "--ticks", TICKS)

# Every simulation gate in the engine's configuration schema. The default-off
# case writes enabled:false for each; render gates are not simulation state.
SIM_KEYS = (
    "plant_growth", "erosion", "ecology", "wildlife_foliage", "thirst",
    "scavenging", "reproduction", "foraging", "hydrology_weather",
    "weather_events", "aether_state", "water_high_res", "active_regions",
)

# Simulation keys the extraction plan moves to the game. The rest stay engine.
GAME_SIM_KEYS = frozenset({
    "plant_growth", "ecology", "wildlife_foliage", "thirst", "scavenging",
    "reproduction", "foraging", "aether_state",
})

SYSTEMS_OFF_PLACEHOLDER = "{systems-off}"


def all_sim_off_config():
    """Return the systems document used by the default-off case."""
    return {"sim": {key: {"enabled": False} for key in SIM_KEYS}}


# Case id -> artifact kind, engine arguments (before COMMON_ARGS) and what the
# case pins.
CASES = {
    "empty-default": {
        "kind": "smoke",
        "args": ("--smoke", "--sim-budget"),
        "pins": "Shipping defaults without rosters: world hash, sub-hashes, "
                "entity counts and the ordered per-stage work trace.",
    },
    "default-off": {
        "kind": "smoke",
        "args": ("--smoke", "--sim-budget", "--systems-config", SYSTEMS_OFF_PLACEHOLDER),
        "pins": "Every simulation gate explicitly off: the hashes and stage work "
                "a world produces with no optional simulation.",
    },
    "populated": {
        "kind": "smoke",
        "args": ("--smoke", "--sim-budget", "--ecology-roster", "--planted-roster"),
        "pins": "Fixed creature and plant rosters: ecology, plant, scent and entity "
                "sub-hashes, roster counts and every game stage's work.",
    },
    "populated-water": {
        "kind": "smoke",
        "args": ("--smoke", "--water-hash-trace", "--ecology-roster", "--planted-roster"),
        "pins": "Populated world with the per-tick water hash trace.",
    },
    "populated-moving": {
        "kind": "smoke",
        "args": ("--smoke-moving", "--avail-trace", "--ecology-roster", "--planted-roster"),
        "pins": "Populated world with a moving streaming anchor and the per-tick "
                "chunk availability trace.",
    },
    "populated-continuation": {
        "kind": "continuation",
        "args": ("--populated-continuation",),
        "pins": "Two admitted creatures saved at the midpoint, reloaded and continued: "
                "ecology sub-hash, persistent ids, creature projection and region "
                "transitions must equal the uninterrupted run.",
    },
}

# Top-level smoke artifact members: kept, or dropped as wall-clock or local.
# Anything else refuses.
_TOP_KEEP = frozenset({
    "schema", "preset", "seed", "tick_rate_hz", "ticks_requested", "surface_radius",
    "collision_radius", "runs", "world_hash", "world_hash_replay", "sub_hashes",
    "sub_hashes_replay", "sub_hashes_match", "entity_count_start", "entity_count_end",
    "entity_count_start_replay", "entity_count_end_replay", "deterministic", "passed",
    "water_cells_simmed_total", "water_awake_chunks_max", "water_mass_ok",
    "water_seam_wet_pairs_max", "availability_trace", "availability_trace_match",
    "availability_trace_first_divergent_tick", "water_hash_trace",
    "water_hash_trace_match", "water_hash_trace_first_divergent_tick",
    "effective_simulation", "regional_cadence", "sim_budget",
})
_TOP_DROP = frozenset({
    "generated_by", "main_wait_ms", "water_phase_ms",
    # A per-tick mean; the total above carries the same evidence exactly.
    "water_cells_simmed_per_tick",
})
_RUN_KEEP = frozenset({
    "ok", "world_hash", "sub_hashes", "entity_count_start", "entity_count_end",
    "ticks_executed", "frames_executed", "chunks_streamed", "simulated_seconds",
    "autosave_passes", "autosave_writes", "shutdown_save", "region_ledger",
})
_RUN_DROP = frozenset({"wall_seconds", "world_id"})


_CONTINUATION_KEEP = frozenset({"schema", "tick_rate_hz", "ticks", "uninterrupted",
                                "continued"})
_HEAVY_KEEP = frozenset({
    "schema", "preset", "seed", "tick_rate_hz", "ticks_before_save", "resim_ticks",
    "original_at_save", "loaded_at_load", "roundtrip_match", "roundtrip_ground_difference",
    "roundtrip_scent_difference", "roundtrip_mesh_match", "roundtrip_water_difference",
    "original_final", "loaded_final", "resim_match", "resim_ground_difference",
    "resim_scent_difference", "resim_mesh_match", "resim_water_difference",
    "boot_settle_original", "boot_settle_loaded", "settle_contract_ok",
    "water_sim_cursor_at_save", "water_sim_cursor_at_load", "authoritative_sections",
    "mesh_excluded_reason", "passed", "roundtrip_owner_difference", "resim_owner_difference",
    "roundtrip_field_page_difference", "resim_field_page_difference",
})
_HEAVY_DROP = frozenset({"generated_by", "world_id"})

ARTIFACT_SCHEMAS = {
    "smoke": "luminumbra.server_tick.v1",
    "continuation": "luminumbra.populated_continuation.v1",
    "heavy": "luminumbra.server_tick_heavy.v1",
}


class CompatError(ValueError):
    """An engine artifact or fixture cannot be used as compatibility evidence."""


def is_timing_key(key):
    """True for member names that carry wall-clock measurements."""
    return key.endswith("_ms") or key in ("wall_seconds", "duration_ms")


def _select(obj, keep, drop, where):
    if not isinstance(obj, dict):
        raise CompatError("%s: not an object" % where)
    unknown = sorted(set(obj) - keep - drop)
    if unknown:
        raise CompatError("%s: unrecognised member(s) %s; classify them in "
                          "lumlib/engine_compat.py before capturing" % (where, ", ".join(unknown)))
    return {k: obj[k] for k in obj if k in keep}


def _clean(value, where):
    """Drop timing members, compact tick traces and reject unusable numbers."""
    if isinstance(value, dict):
        return {k: _clean(v, "%s.%s" % (where, k))
                for k, v in value.items() if not is_timing_key(k)}
    if isinstance(value, list):
        return _compact_trace(value, where)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise CompatError("%s: non-finite number" % where)
        if value == int(value):
            return int(value)
        # Shortest round-trip text, written without an exponent.
        return format(decimal.Decimal(repr(value)), "f")
    return value


def _compact_trace(items, where):
    """Rewrite [{"tick": t, "work": w}, ...] as {"first_tick": t0, "work": [...]}.

    Applies only when every element has exactly tick and work members and the
    ticks are consecutive; other lists are cleaned element by element.
    """
    if items and all(isinstance(i, dict) and set(i) == {"tick", "work"} for i in items):
        ticks = [i["tick"] for i in items]
        if all(isinstance(t, int) and not isinstance(t, bool) for t in ticks) and \
                ticks == list(range(ticks[0], ticks[0] + len(ticks))):
            return {"first_tick": ticks[0],
                    "work": [_clean(i["work"], "%s.work" % where) for i in items]}
    return [_clean(v, "%s[%d]" % (where, n)) for n, v in enumerate(items)]


def normalise_smoke(artifact):
    """Return the deterministic part of a luminumbra_server_app smoke artifact."""
    kept = _select(artifact, _TOP_KEEP, _TOP_DROP, "artifact")
    if kept.get("schema") != ARTIFACT_SCHEMAS["smoke"]:
        raise CompatError("artifact.schema: expected %s" % ARTIFACT_SCHEMAS["smoke"])
    runs = kept.get("runs")
    if not isinstance(runs, list) or len(runs) != 2:
        raise CompatError("artifact.runs: expected the run and its in-process replay")
    kept["runs"] = [_select(run, _RUN_KEEP, _RUN_DROP, "artifact.runs[%d]" % n)
                    for n, run in enumerate(runs)]
    if kept.get("deterministic") is not True or kept.get("passed") is not True:
        raise CompatError("artifact: the engine did not report a passing deterministic run")
    return _clean(kept, "artifact")


def normalise_continuation(artifact):
    """Return a populated continuation artifact without wall-clock data."""
    kept = _select(artifact, _CONTINUATION_KEEP, frozenset(), "artifact")
    if kept.get("schema") != ARTIFACT_SCHEMAS["continuation"]:
        raise CompatError("artifact.schema: expected %s" % ARTIFACT_SCHEMAS["continuation"])
    kept = _clean(kept, "artifact")
    for problem in continuation_problems(kept):
        raise CompatError("artifact: %s" % problem)
    return kept


def continuation_problems(observed):
    """The engine's own continuation verdict, restated over the normalised data."""
    plain, continued = observed.get("uninterrupted"), observed.get("continued")
    if not isinstance(plain, dict) or not isinstance(continued, dict):
        return ["uninterrupted and continued must be objects"]
    problems = []
    if "restored" not in continued or continued.get("restored") != continued.get("checkpoint"):
        problems.append("continued.restored differs from continued.checkpoint")
    for point in ("initial", "checkpoint", "events", "final"):
        if point not in plain or continued.get(point) != plain.get(point):
            problems.append("continued.%s differs from uninterrupted.%s" % (point, point))
    return problems


def normalise_heavy(artifact):
    """Return a heavy save/load/resimulation artifact without wall-clock or local data.

    No case uses this yet: at the captured engine revision the engine's own heavy
    oracle fails (see docs/engine-compat-fixtures.md). Add a heavy case once it passes.
    """
    kept = _select(artifact, _HEAVY_KEEP, _HEAVY_DROP, "artifact")
    if kept.get("schema") != ARTIFACT_SCHEMAS["heavy"]:
        raise CompatError("artifact.schema: expected %s" % ARTIFACT_SCHEMAS["heavy"])
    for flag in HEAVY_FLAGS:
        if kept.get(flag) is not True:
            raise CompatError("artifact.%s: the engine did not report a match" % flag)
    return _clean(kept, "artifact")


HEAVY_FLAGS = ("roundtrip_match", "resim_match", "settle_contract_ok", "passed")

NORMALISERS = {
    "smoke": normalise_smoke,
    "continuation": normalise_continuation,
    "heavy": normalise_heavy,
}


def normalise(case_id, artifact):
    return NORMALISERS[CASES[case_id]["kind"]](artifact)


def canonical_bytes(obj):
    """Canonical fixture encoding: sorted keys, two-space indent, ASCII, final newline."""
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def case_arguments(case_id):
    """Return the recorded engine arguments for CASE_ID (placeholders unresolved)."""
    return list(CASES[case_id]["args"]) + list(COMMON_ARGS)


def resolve_arguments(case_id, systems_off_path):
    return [systems_off_path if a == SYSTEMS_OFF_PLACEHOLDER else a
            for a in case_arguments(case_id)]


def run_fixture(case_id, engine_revision, observed):
    return {
        "schema": RUN_SCHEMA,
        "case": case_id,
        "pins": CASES[case_id]["pins"],
        "engine": {"repository": ENGINE_REPOSITORY, "revision": engine_revision},
        "producer": PRODUCER,
        "kind": CASES[case_id]["kind"],
        "arguments": case_arguments(case_id),
        "processes_compared": 2,
        "observed": observed,
        "observed_sha256": sha256_hex(canonical_bytes(observed)),
    }


def config_positions(schema_bytes, engine_revision):
    """Build the configuration position fixture from ConfigSchema.json bytes."""
    try:
        doc = json.loads(schema_bytes.decode("utf-8-sig"), parse_float=str, parse_int=str)
    except (UnicodeDecodeError, ValueError) as exc:
        raise CompatError("%s: %s" % (CONFIG_SOURCE, exc)) from None
    if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list) \
            or not isinstance(doc.get("params"), list):
        raise CompatError("%s: expected keys and params arrays" % CONFIG_SOURCE)
    keys, by_enum = [], {}
    for position, key in enumerate(doc["keys"]):
        try:
            section, name, residency = key["section"], key["json_name"], key["residency"]
            by_enum[key["enum"]] = "%s.%s" % (section, name)
        except (KeyError, TypeError):
            raise CompatError("%s: keys[%d] is malformed" % (CONFIG_SOURCE, position)) from None
        if section == "sim":
            owner = "game" if name in GAME_SIM_KEYS else "engine"
        else:
            owner = "unassigned"
        keys.append({"position": position, "key": "%s.%s" % (section, name),
                     "residency": residency, "proposed_owner": owner})
    sim_names = [k["key"][4:] for k in keys if k["key"].startswith("sim.")]
    if sorted(sim_names) != sorted(SIM_KEYS):
        raise CompatError("%s: simulation keys changed: %s" % (CONFIG_SOURCE, ", ".join(sim_names)))
    params = []
    for position, param in enumerate(doc["params"]):
        try:
            default = param["default"]
            default = [str(v) for v in default] if isinstance(default, list) else str(default)
            params.append({"position": position, "key": by_enum[param["owner"]],
                           "name": param["json_name"], "type": param["type"],
                           "default": default})
        except (KeyError, TypeError):
            raise CompatError("%s: params[%d] is malformed" % (CONFIG_SOURCE, position)) from None
    return {
        "schema": CONFIG_SCHEMA,
        "engine": {"repository": ENGINE_REPOSITORY, "revision": engine_revision},
        "source": CONFIG_SOURCE,
        "source_sha256": sha256_hex(schema_bytes),
        "hash_order": [k["key"] for k in keys if k["residency"] == "hashed"],
        "keys": keys,
        "params": params,
    }


def index_document(engine_revision, files):
    """FILES maps fixture file names to their canonical bytes."""
    return {
        "schema": INDEX_SCHEMA,
        "engine": {"repository": ENGINE_REPOSITORY, "revision": engine_revision},
        "fixtures": [{"file": name, "sha256": sha256_hex(files[name])}
                     for name in sorted(files)],
    }


def compare(expected, actual, where="observed"):
    """Return "path: ..." differences between two JSON values, in path order."""
    out = []
    _compare(expected, actual, where, out)
    return out


def _short(value):
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 80 else text[:77] + "..."


def _compare(expected, actual, where, out):
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in actual:
                out.append("%s.%s: missing (expected %s)" % (where, key, _short(expected[key])))
            elif key not in expected:
                out.append("%s.%s: unexpected %s" % (where, key, _short(actual[key])))
            else:
                _compare(expected[key], actual[key], "%s.%s" % (where, key), out)
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            out.append("%s: expected %d items, got %d" % (where, len(expected), len(actual)))
        for n, (a, b) in enumerate(zip(expected, actual)):
            _compare(a, b, "%s[%d]" % (where, n), out)
    elif expected != actual or type(expected) is not type(actual):
        out.append("%s: expected %s, got %s" % (where, _short(expected), _short(actual)))
