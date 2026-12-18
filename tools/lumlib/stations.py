"""Far-horizon station manifests for the distant-world scene set.

The engine QA scenario farlod_horizon_smoke reads extra stations from a
luminumbra.farlod_stations.v1 document passed with --station-manifest
(engine src/luminumbra_client/core/scenarios/FarHorizonStations.cpp). One
document binds one world preset and seed. This module maps the game scene set
(content/scenes/distant-world.json) onto that format and mirrors every rule the
engine reader applies, so a manifest that passes here is one the engine reads.

Poses come only from native discovery. A row whose pose is still null is never
emitted: build_manifest refuses the whole preset instead of dropping the row.
"""

import json
import math
import struct
from decimal import Decimal

MANIFEST_SCHEMA = "luminumbra.farlod_stations.v1"
MANIFEST_KEYS = ("schema", "world_preset", "seed", "stations")
STATION_KEYS = ("name", "kind", "pose")
POSE_KEYS = ("x", "y", "z", "yaw", "pitch")
KINDS = ("mouth", "arch", "deep-interior", "coverage", "horizon", "horizon-16km")
# The five fixed smoke views; an extra station may not reuse their names.
FIXED_VIEWS = ("eye_yaw_000", "eye_yaw_090", "eye_yaw_180", "eye_yaw_270", "elevated")
MAX_MANIFEST_BYTES = 65536
MAX_DEPTH = 8
MAX_STATIONS = 64
MAX_NAME_BYTES = 96
MAX_SEED = 2147483615
MAX_COORDINATE = 8388608
FLOAT32_TOLERANCE = 0.05
NAME_CHARACTERS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-_")
SCENE_GROUPS = ("stations", "controls", "coverage")
# Scene-set row id -> engine station kind. Reviewed with the scene set: a new row
# needs an explicit kind here before it can be emitted.
ROW_KINDS = {
    "tunnel-interior": "deep-interior",
    "cave-mouth-2km": "mouth",
    "arch-8km": "arch",
    "horizon-16km": "horizon-16km",
    "empty-tile": "coverage",
    "cave-opening": "mouth",
    "default": "coverage",
    "mountains": "coverage",
    "archipelago": "coverage",
}
# Engine station discovery (tools/gates/far_horizon_manifest.py, queries()) only
# places these kinds on these presets: a mouth on default and cave_dense, an arch
# on cave_dense alone. Every preset gets deep-interior and horizon-16km queries.
DISCOVERY_PRESETS = {
    "mouth": ("cave_dense", "default"),
    "arch": ("cave_dense",),
}


class StationError(ValueError):
    """A manifest, or a scene-set row, the engine station reader would refuse."""


def _is_number(value):
    # Scene sets load floats as Decimal; parsed manifests use float.
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def check_pose_value(value, where):
    """Mirror PoseNumber: finite, |v| <= 2^23 and representable as float32 within 0.05."""
    if not _is_number(value):
        raise StationError("%s: requires a number" % where)
    number = float(value)
    if not math.isfinite(number) or abs(number) > MAX_COORDINATE:
        raise StationError("%s: outside the camera domain" % where)
    rounded = struct.unpack("<f", struct.pack("<f", number))[0]
    if abs(rounded - number) > FLOAT32_TOLERANCE:
        raise StationError("%s: not representable as float32 within %s" % (where, FLOAT32_TOLERANCE))
    return number


def check_pose(pose, kind, where):
    if not isinstance(pose, dict) or sorted(pose) != sorted(POSE_KEYS):
        raise StationError("%s: pose requires exactly %s" % (where, ", ".join(POSE_KEYS)))
    for key in POSE_KEYS:
        check_pose_value(pose[key], "%s: pose.%s" % (where, key))
    if not -180 <= pose["yaw"] < 180:
        raise StationError("%s: pose.yaw must be in [-180, 180)" % where)
    if abs(pose["pitch"]) > 89:
        raise StationError("%s: pose.pitch must be within 89 degrees of level" % where)
    if kind == "horizon-16km" and (pose["yaw"] != 0 or pose["pitch"] != 0):
        raise StationError("%s: a horizon-16km station looks level along +X (yaw 0, pitch 0)" % where)


def check_name(name, where):
    if (not isinstance(name, str) or not name or len(name) > MAX_NAME_BYTES
            or name[0] in "-_" or not set(name) <= NAME_CHARACTERS):
        raise StationError("%s: name must be 1..%d characters from [a-z0-9-_], not starting with - or _"
                           % (where, MAX_NAME_BYTES))
    if name in FIXED_VIEWS:
        raise StationError("%s: name '%s' is a fixed smoke view" % (where, name))


def check_manifest(obj):
    """Validate a parsed manifest with the engine reader's rules; return it unchanged."""
    if not isinstance(obj, dict) or sorted(obj) != sorted(MANIFEST_KEYS):
        raise StationError("manifest: requires exactly %s" % ", ".join(MANIFEST_KEYS))
    if obj["schema"] != MANIFEST_SCHEMA:
        raise StationError("manifest: schema must be %s" % MANIFEST_SCHEMA)
    preset = obj["world_preset"]
    if not isinstance(preset, str) or not preset:
        raise StationError("manifest: world_preset must be a non-empty string")
    seed = obj["seed"]
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= MAX_SEED:
        raise StationError("manifest: seed must be an integer in 0..%d" % MAX_SEED)
    stations = obj["stations"]
    if not isinstance(stations, list) or not 1 <= len(stations) <= MAX_STATIONS:
        raise StationError("manifest: requires 1 to %d stations" % MAX_STATIONS)
    names = set()
    for index, row in enumerate(stations):
        where = "stations[%d]" % index
        if not isinstance(row, dict) or sorted(row) != sorted(STATION_KEYS):
            raise StationError("%s: requires exactly %s" % (where, ", ".join(STATION_KEYS)))
        check_name(row["name"], where)
        if row["name"] in names:
            raise StationError("%s: duplicate name '%s'" % (where, row["name"]))
        names.add(row["name"])
        if row["kind"] not in KINDS:
            raise StationError("%s: kind must be one of %s" % (where, ", ".join(KINDS)))
        check_pose(row["pose"], row["kind"], where)
    return obj


def _depth(value):
    if isinstance(value, dict):
        return 1 + max((_depth(child) for child in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_depth(child) for child in value), default=0)
    return 0


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise StationError("manifest: duplicate field '%s'" % key)
        result[key] = value
    return result


def parse_manifest(raw, preset=None, seed=None):
    """Parse manifest bytes (for example an engine discovery stations.json)."""
    if not raw or len(raw) > MAX_MANIFEST_BYTES:
        raise StationError("manifest: must be 1..%d bytes" % MAX_MANIFEST_BYTES)
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except UnicodeDecodeError as exc:
        raise StationError("manifest: not UTF-8: %s" % exc)
    except json.JSONDecodeError as exc:
        raise StationError("manifest: not valid JSON: %s" % exc)
    if _depth(obj) > MAX_DEPTH:
        raise StationError("manifest: nesting exceeds %d" % MAX_DEPTH)
    check_manifest(obj)
    if preset is not None and obj["world_preset"] != preset:
        raise StationError("manifest: world_preset is '%s', expected '%s'" % (obj["world_preset"], preset))
    if seed is not None and obj["seed"] != seed:
        raise StationError("manifest: seed is %d, expected %d" % (obj["seed"], seed))
    return obj


def scene_rows(scene_set):
    """Yield (group, row) for every scene-set row in file order."""
    for group in SCENE_GROUPS:
        for row in scene_set[group]:
            yield group, row


def worlds(scene_set):
    """The (preset, seed) pairs of the scene set in first-appearance order."""
    seen = []
    for _, row in scene_rows(scene_set):
        key = (row["preset"], row["seed"])
        if key not in seen:
            seen.append(key)
    return seen


def plan(scene_set, preset, seed):
    """Return [(row id, kind, pose or None)] for one world, refusing unmapped rows."""
    result = []
    for group, row in scene_rows(scene_set):
        if (row["preset"], row["seed"]) != (preset, seed):
            continue
        if row["id"] not in ROW_KINDS:
            raise StationError("%s: row '%s' has no engine station kind" % (group, row["id"]))
        kind = ROW_KINDS[row["id"]]
        if kind in DISCOVERY_PRESETS and preset not in DISCOVERY_PRESETS[kind]:
            raise StationError("%s: row '%s' kind '%s' is placed by engine discovery only on %s, not '%s'"
                               % (group, row["id"], kind, ", ".join(DISCOVERY_PRESETS[kind]), preset))
        result.append((row["id"], kind, row["pose"]))
    if not result:
        raise StationError("no scene-set row uses preset '%s' with seed %d" % (preset, seed))
    return result


def _plain(value):
    # Scene sets load floats as Decimal; the manifest carries plain JSON numbers.
    return value if isinstance(value, int) else float(value)


def build_manifest(scene_set, preset, seed):
    """Build the manifest for one world. Refuses while any row's pose is pending."""
    rows = plan(scene_set, preset, seed)
    pending = [row_id for row_id, _, pose in rows if pose is None]
    if pending:
        raise StationError("preset '%s' seed %d: pose pending native discovery for %s"
                           % (preset, seed, ", ".join(pending)))
    stations = [{"name": row_id, "kind": kind,
                 "pose": {key: _plain(pose[key]) for key in POSE_KEYS}}
                for row_id, kind, pose in rows]
    return check_manifest({"schema": MANIFEST_SCHEMA, "world_preset": preset, "seed": seed,
                           "stations": stations})


def manifest_bytes(obj):
    raw = (json.dumps(check_manifest(obj), indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_MANIFEST_BYTES:
        raise StationError("manifest: exceeds %d bytes" % MAX_MANIFEST_BYTES)
    return raw
