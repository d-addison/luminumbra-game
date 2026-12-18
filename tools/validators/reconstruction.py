"""Validators for the v0.8.0 reconstruction and latency data in content/rendering/.

- content/rendering/reconstruction-latency.json (luminumbra.game.reconstruction-options.v1):
  the reconstruction, resolution, latency and frame-generation option catalogue
  (game issue 25).
- content/rendering/visual-input-workloads.json (luminumbra.game.visual-input-workloads.v1):
  representative visual and input workloads and the option sets they run
  (game issue 26).

Engine facts are copied from engine devel at ENGINE_REF: render scale 0.5..1.0
(GraphicsPresets.cpp ApplyGraphicsOverrides, SceneRenderScale.h), TAAU always on
(GraphicsValues.taau, data/common/systems.json render.taau), frame caps and vsync
(core/FramePacing.h kFrameCaps) and the runtime scenario names
(RuntimeScenarioConfig.h). No upscaler, dynamic resolution, latency SDK or frame
generation exists in engine code at that revision.

Rules: an unavailable option is off, names its blockers and falls back to an
option that exists; an option is never available while a prerequisite is
unavailable; a workload that requests an unavailable option is pending-engine
with that option's blockers; no timing bar appears anywhere (engine v0.8.0 owns
the measurement method and every number).
"""

import os
import re
from decimal import Decimal

from lumlib.engine_inventory import MAX_DOCUMENT_BYTES, read_captured
from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab, load_json_bytes

ENGINE_REF = "c5285042e1b5ee30417a412a2f91ff4a32f1c363"
OPTIONS_SCHEMA = "luminumbra.game.reconstruction-options.v1"
WORKLOADS_SCHEMA = "luminumbra.game.visual-input-workloads.v1"
OPTIONS_PATH = "content/rendering/reconstruction-latency.json"
WORKLOADS_PATH = "content/rendering/visual-input-workloads.json"
WORKLOAD_DIR = "content/workloads/"

GROUPS = ("resolution", "reconstruction", "latency", "frame-generation")
STATES = ("available", "engine-fixed", "unavailable")
HARDWARE_WHENS = ("option-unsupported", "requirement-unsupported", "backend-unavailable")
HARDWARE_ACTIONS = ("use-fallback", "use-native-baseline")
MEASUREMENT_OWNER = "engine-v0.8.0"
MEASUREMENTS = ("base-render-rate", "displayed-rate", "input-response", "resource-budget")
REQUIRED_MEASUREMENTS = ("base-render-rate", "displayed-rate", "input-response")
REQUIRED_INVARIANTS = ("generated-frames-flagged", "simulation-hash-unchanged", "tick-count-unchanged")
ASPECTS = ("animation", "camera-cuts", "foliage", "occlusion", "streaming", "transparency", "ui", "water")
SOURCE_KINDS = ("game-workload", "engine-scenario")
NATIVE_SET = "native"
ENGINE_SCENARIOS = frozenset((
    "auto_world_smoke", "cloud_shadow_smoke", "creature_slice_smoke", "farlod_horizon_smoke",
    "foliage_visual_smoke", "lod_boundary_oscillation_smoke", "lod_ground_smoke",
    "lod_seam_arrival_smoke", "material_visual_smoke", "networked_session_smoke",
    "particle_emitter_determinism_smoke", "persistence_roundtrip_smoke", "player_view_smoke",
    "precipitation_smoke", "skinned_mesh_visual_smoke", "skybox_visual_smoke", "storm_reload_smoke",
    "temporal_audit", "timeofday_sweep_smoke", "water_visual_smoke", "weather_visual_smoke",
    "window_mode_stress_smoke", "world_visual_sweep",
))
WORKLOAD_EVIDENCE = (
    "capture_sha256", "driver", "engine_revision", "game_revision", "hardware", "measurements_sha256",
    "sdk", "settings",
)
OPTIONS_EVIDENCE = (
    "capture_sha256", "driver", "engine_revision", "game_revision", "hardware", "settings",
)

_BLOCKER_RE = re.compile(r"d-addison/luminumbra(-game)?#[1-9][0-9]*")
_SHA1_RE = re.compile(r"[0-9a-f]{40}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
# Key names that would carry a timing bar. Timing evidence belongs to engine v0.8.0.
_TIMING_KEY_RE = re.compile(r"(^|_)(ms|fps|latency|frame_time|frametime|seconds)($|_)")


def refuse_timing_keys(obj, where):
    """Refuse any object key that names a timing bar, at any depth."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if _TIMING_KEY_RE.search(key):
                raise SchemaError("%s.%s: timing bars belong to engine v0.8.0, not game data" % (where, key))
            refuse_timing_keys(value, "%s.%s" % (where, key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            refuse_timing_keys(value, "%s[%d]" % (where, index))


def text(value, where):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise SchemaError("%s: requires a nonempty string" % where)
    return value


def kebab(value, where):
    if not is_kebab(value):
        raise SchemaError("%s: requires a lowercase kebab-case id" % where)
    return value


def sorted_unique(values, where, allowed=None, allow_empty=True):
    if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
        raise SchemaError("%s: requires a list of strings" % where)
    if not allow_empty and not values:
        raise SchemaError("%s: must not be empty" % where)
    if values != sorted(set(values)):
        raise SchemaError("%s: must be sorted and unique" % where)
    if allowed is not None:
        for item in values:
            if item not in allowed:
                raise SchemaError("%s: unknown value '%s'" % (where, item))
    return values


def blockers(values, where):
    sorted_unique(values, where)
    for item in values:
        if not _BLOCKER_RE.fullmatch(item):
            raise SchemaError("%s: blocker '%s' must be an issue reference owner/repo#N" % (where, item))
    return values


def revision(value, where):
    if not isinstance(value, str) or not _SHA1_RE.fullmatch(value):
        raise SchemaError("%s: requires a 40-character lowercase revision" % where)


def check_status(row, where, statuses):
    if row["status"] not in statuses:
        raise SchemaError("%s.status: must be one of %s" % (where, list(statuses)))
    blockers(row["blockers"], where + ".blockers")
    if row["status"] == "pending-engine" and not row["blockers"]:
        raise SchemaError("%s: a pending-engine row must name at least one blocker" % where)
    if row["status"] != "pending-engine" and row["blockers"]:
        raise SchemaError("%s: only a pending-engine row may name blockers" % where)


def check_evidence(evidence, status, fields, where):
    if status != "accepted":
        if evidence is not None:
            raise SchemaError("%s.evidence: must be null until the row is accepted" % where)
        return
    check_keys(evidence, set(fields), set(), where + ".evidence")
    for key in fields:
        if key.endswith("_sha256"):
            if not isinstance(evidence[key], str) or not _SHA256_RE.fullmatch(evidence[key]):
                raise SchemaError("%s.evidence.%s: requires 64 lowercase hex" % (where, key))
        elif key.endswith("_revision"):
            revision(evidence[key], "%s.evidence.%s" % (where, key))
        else:
            text(evidence[key], "%s.evidence.%s" % (where, key))


def _is_number(value):
    return type(value) in (int, Decimal)


def _is_choice(value):
    return type(value) in (bool, int)


# --- option catalogue ----------------------------------------------------------------


def _check_values(values, where):
    if not isinstance(values, dict):
        raise SchemaError("%s: requires an object" % where)
    if set(values) == {"min", "max"}:
        if not (_is_number(values["min"]) and _is_number(values["max"])) or not values["min"] < values["max"]:
            raise SchemaError("%s: requires numbers with min below max" % where)
    elif set(values) == {"choices"}:
        choices = values["choices"]
        if not isinstance(choices, list) or not choices or not all(_is_choice(c) for c in choices):
            raise SchemaError("%s.choices: requires a nonempty list of booleans or integers" % where)
        if len({(type(c), c) for c in choices}) != len(choices):
            raise SchemaError("%s.choices: duplicate choice" % where)
    else:
        raise SchemaError("%s: requires either min and max, or choices" % where)


def value_allowed(option, value):
    """Return True when VALUE is selectable for OPTION today."""
    values = option["values"]
    if "choices" in values:
        return _is_choice(value) and any(type(c) is type(value) and c == value for c in values["choices"])
    return _is_number(value) and values["min"] <= value <= values["max"]


def check_options(obj):
    """Validate the option catalogue and return its options by id."""
    check_schema_id(obj, OPTIONS_SCHEMA, "reconstruction-options")
    refuse_timing_keys(obj, "reconstruction-options")
    check_keys(obj, {"schema", "description", "engine_ref", "status", "blockers", "native_baseline", "options",
                     "hardware_change", "evidence"}, set(), "reconstruction-options")
    text(obj["description"], "reconstruction-options.description")
    revision(obj["engine_ref"], "reconstruction-options.engine_ref")
    check_status(obj, "reconstruction-options", ("pending-engine", "accepted"))
    check_evidence(obj["evidence"], obj["status"], OPTIONS_EVIDENCE, "reconstruction-options")

    rows = obj["options"]
    if not isinstance(rows, list) or not rows:
        raise SchemaError("options: requires a nonempty list")
    options = {}
    for option in rows:
        check_keys(option, {"id", "group", "state", "engine_source", "values", "requires", "fallback", "explanation"},
                   {"blockers"}, "option")
        where = "option %s" % option["id"]
        kebab(option["id"], where + ".id")
        if option["id"] in options:
            raise SchemaError("%s: duplicate id" % where)
        options[option["id"]] = option
        if option["group"] not in GROUPS:
            raise SchemaError("%s.group: must be one of %s" % (where, list(GROUPS)))
        if option["state"] not in STATES:
            raise SchemaError("%s.state: must be one of %s" % (where, list(STATES)))
        text(option["explanation"], where + ".explanation")
        _check_values(option["values"], where + ".values")
        if option["state"] == "unavailable":
            if option["engine_source"] is not None:
                raise SchemaError("%s.engine_source: an unavailable option has no engine source" % where)
            if option["values"] != {"choices": [False]}:
                raise SchemaError("%s.values: an unavailable option can only be off" % where)
            if not option.get("blockers"):
                raise SchemaError("%s: an unavailable option must name its blockers" % where)
            blockers(option["blockers"], where + ".blockers")
        else:
            text(option["engine_source"], where + ".engine_source")
            if "blockers" in option:
                raise SchemaError("%s: only an unavailable option names blockers" % where)
            if option["fallback"] is not None:
                raise SchemaError("%s.fallback: only an unavailable option has a fallback" % where)
        if not isinstance(option["requires"], list):
            raise SchemaError("%s.requires: requires a list of any-of groups" % where)
        for group in option["requires"]:
            sorted_unique(group, where + ".requires", None, False)

    for option in rows:
        where = "option %s" % option["id"]
        for group in option["requires"]:
            for required in group:
                if required not in options or required == option["id"]:
                    raise SchemaError("%s.requires: '%s' is not another option" % (where, required))
            if option["state"] != "unavailable" and not any(options[r]["state"] != "unavailable" for r in group):
                raise SchemaError("%s: would appear active while every prerequisite in %s is unavailable" % (where, group))
        if option["state"] == "unavailable":
            fallback = options.get(option["fallback"])
            if fallback is None or fallback["state"] == "unavailable":
                raise SchemaError("%s.fallback: must name an option that is not unavailable" % where)
        if option["group"] == "frame-generation":
            groups = [{options[r]["group"] for r in group} for group in option["requires"]]
            for needed in ("reconstruction", "latency"):
                if {needed} not in groups:
                    raise SchemaError("%s.requires: frame generation needs a %s any-of group" % (where, needed))
    _check_cycles(options)

    baseline = obj["native_baseline"]
    if not isinstance(baseline, dict) or not baseline:
        raise SchemaError("native_baseline: requires an object")
    for key, value in baseline.items():
        option = options.get(key)
        if option is None or option["state"] == "unavailable":
            raise SchemaError("native_baseline.%s: must be an option that is not unavailable" % key)
        if not value_allowed(option, value):
            raise SchemaError("native_baseline.%s: value is not selectable" % key)
    if "render-scale" not in baseline or baseline["render-scale"] != 1:
        raise SchemaError("native_baseline.render-scale: native rendering is full scale (1.0)")

    whens = []
    for rule in obj["hardware_change"]:
        check_keys(rule, {"when", "action", "notify"}, set(), "hardware_change rule")
        if rule["when"] not in HARDWARE_WHENS or rule["action"] not in HARDWARE_ACTIONS:
            raise SchemaError("hardware_change: unknown when or action")
        if rule["notify"] is not True:
            raise SchemaError("hardware_change.%s: the player is always told" % rule["when"])
        whens.append(rule["when"])
    if sorted(whens) != sorted(HARDWARE_WHENS):
        raise SchemaError("hardware_change: needs exactly one rule for each of %s" % list(HARDWARE_WHENS))
    return options


def _check_cycles(options):
    state = {}

    def visit(name, trail):
        if state.get(name) == "done":
            return
        if state.get(name) == "open":
            raise SchemaError("options: requirement cycle through %s" % " -> ".join(trail + [name]))
        state[name] = "open"
        for group in options[name]["requires"]:
            for required in group:
                visit(required, trail + [name])
        state[name] = "done"

    for name in sorted(options):
        visit(name, [])


# --- workloads -----------------------------------------------------------------------


def _load_options(root):
    full = os.path.join(root, *OPTIONS_PATH.split("/"))
    try:
        raw = read_captured(full)
    except (OSError, SchemaError) as exc:
        raise SchemaError("cannot read %s: %s" % (OPTIONS_PATH, exc)) from None
    return check_options(load_json_bytes(raw, OPTIONS_PATH, max_bytes=MAX_DOCUMENT_BYTES))


def _check_option_set(row, options):
    check_keys(row, {"id", "options"}, set(), "option set")
    where = "option set %s" % row["id"]
    kebab(row["id"], where + ".id")
    requested = row["options"]
    if not isinstance(requested, dict) or not requested:
        raise SchemaError("%s.options: requires a nonempty object" % where)
    unavailable = set()
    for key, value in requested.items():
        option = options.get(key)
        if option is None:
            raise SchemaError("%s.options.%s: not in %s" % (where, key, OPTIONS_PATH))
        if option["state"] == "engine-fixed":
            raise SchemaError("%s.options.%s: engine-fixed options are not requested" % (where, key))
        if option["state"] == "unavailable":
            if value is not True:
                raise SchemaError("%s.options.%s: an unavailable option is only listed to request it" % (where, key))
            unavailable.add(key)
        elif not value_allowed(option, value):
            raise SchemaError("%s.options.%s: value is not selectable" % (where, key))
    for key in requested:
        for group in options[key]["requires"]:
            if not any(options[r]["state"] == "engine-fixed" or requested.get(r) is True for r in group):
                raise SchemaError("%s.options.%s: requires one of %s in the same set" % (where, key, group))
    needed = set()
    for key in unavailable:
        needed.update(options[key]["blockers"])
    return needed


def check_workloads(obj, root):
    check_schema_id(obj, WORKLOADS_SCHEMA, "visual-input-workloads")
    refuse_timing_keys(obj, "visual-input-workloads")
    check_keys(obj, {"schema", "description", "engine_ref", "options_catalogue", "measurement_owner", "status",
                     "blockers", "measurements", "invariants", "option_sets", "workloads"}, set(),
               "visual-input-workloads")
    text(obj["description"], "visual-input-workloads.description")
    revision(obj["engine_ref"], "visual-input-workloads.engine_ref")
    if obj["options_catalogue"] != OPTIONS_PATH:
        raise SchemaError("visual-input-workloads.options_catalogue: must be " + OPTIONS_PATH)
    if obj["measurement_owner"] != MEASUREMENT_OWNER:
        raise SchemaError("visual-input-workloads.measurement_owner: timing methods and bars belong to " + MEASUREMENT_OWNER)
    if obj["status"] != "pending-engine":
        raise SchemaError("visual-input-workloads.status: stays pending-engine; acceptance is per workload")
    check_status(obj, "visual-input-workloads", ("pending-engine",))
    sorted_unique(obj["measurements"], "measurements", MEASUREMENTS, False)
    for needed in REQUIRED_MEASUREMENTS:
        if needed not in obj["measurements"]:
            raise SchemaError("measurements: must measure %s independently" % needed)
    sorted_unique(obj["invariants"], "invariants", None, False)
    for needed in REQUIRED_INVARIANTS:
        if needed not in obj["invariants"]:
            raise SchemaError("invariants: must include %s" % needed)

    options = _load_options(root)
    sets = {}
    for row in obj["option_sets"]:
        if isinstance(row, dict) and row.get("id") in sets:
            raise SchemaError("option set %s: duplicate id" % row["id"])
        needed = _check_option_set(row, options)
        sets[row["id"]] = needed
    native = next((row for row in obj["option_sets"] if row["id"] == NATIVE_SET), None)
    if native is None or sets[NATIVE_SET] or native["options"].get("render-scale") != 1:
        raise SchemaError("option set native: must exist, use only available options and render at scale 1.0")

    covered = set()
    seen = set()
    workloads = obj["workloads"]
    if not isinstance(workloads, list) or not workloads:
        raise SchemaError("workloads: requires a nonempty list")
    for workload in workloads:
        check_keys(workload, {"id", "aspects", "source", "inputs", "option_sets", "status", "blockers", "evidence"},
                   set(), "workload")
        where = "workload %s" % workload["id"]
        kebab(workload["id"], where + ".id")
        if workload["id"] in seen:
            raise SchemaError("%s: duplicate id" % where)
        seen.add(workload["id"])
        covered.update(sorted_unique(workload["aspects"], where + ".aspects", ASPECTS, False))
        text(workload["inputs"], where + ".inputs")
        source = workload["source"]
        check_keys(source, {"kind", "ref"}, set(), where + ".source")
        if source["kind"] == "game-workload":
            ref = source["ref"]
            if (not isinstance(ref, str) or not ref.startswith(WORKLOAD_DIR) or not ref.endswith(".json")
                    or ".." in ref.split("/")):
                raise SchemaError("%s.source.ref: must be a JSON file under %s" % (where, WORKLOAD_DIR))
            if not os.path.isfile(os.path.join(root, *ref.split("/"))):
                raise SchemaError("%s.source.ref: %s does not exist" % (where, ref))
        elif source["kind"] == "engine-scenario":
            if source["ref"] not in ENGINE_SCENARIOS:
                raise SchemaError("%s.source.ref: not an engine runtime scenario" % where)
        else:
            raise SchemaError("%s.source.kind: must be one of %s" % (where, list(SOURCE_KINDS)))
        sorted_unique(workload["option_sets"], where + ".option_sets", sets, False)
        check_status(workload, where, ("pending-engine", "pending-native-capture", "accepted"))
        needed = set()
        for name in workload["option_sets"]:
            needed.update(sets[name])
        if needed:
            if workload["status"] != "pending-engine":
                raise SchemaError("%s: requests unavailable options, so it is pending-engine" % where)
            missing = sorted(needed - set(workload["blockers"]))
            if missing:
                raise SchemaError("%s.blockers: missing %s" % (where, ", ".join(missing)))
        elif NATIVE_SET not in workload["option_sets"]:
            raise SchemaError("%s.option_sets: every runnable workload measures the native set" % where)
        check_evidence(workload["evidence"], workload["status"], WORKLOAD_EVIDENCE, where)
    missing = sorted(set(ASPECTS) - covered)
    if missing:
        raise SchemaError("workloads: no workload exercises %s" % ", ".join(missing))
    return obj


def _runner(expected_path, checker):
    def validate(path, obj, ctx):
        try:
            if path != expected_path:
                raise SchemaError("must live at " + expected_path)
            checker(obj, ctx.root)
        except (SchemaError, ValueError, KeyError, TypeError, RecursionError) as exc:
            return ["%s: %s" % (path, exc)]
        return []
    return validate


SCHEMAS = {
    OPTIONS_SCHEMA: _runner(OPTIONS_PATH, lambda obj, root: check_options(obj)),
    WORKLOADS_SCHEMA: _runner(WORKLOADS_PATH, check_workloads),
}
