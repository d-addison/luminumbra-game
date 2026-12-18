"""Validators for the v0.9.0 lighting and effects data in content/rendering/.

- content/rendering/lighting-tiers.json (luminumbra.game.lighting-tiers.v1): the
  game lighting features, the provisional Low, High and Ultra-RT tiers and the
  lighting scenes they are judged in (game issue 27).
- content/rendering/aether-effects.json (luminumbra.game.aether-effects.v1): the
  proposed aether motes, currents and crystals, their field mapping, budgets and
  accessibility rules (game issue 28).

Engine facts are copied from engine devel at ENGINE_REF: ParticlePass limits
(kMaxEmitters 256, kMaxInstances 65536, kMaxStreakAspect 16, kCurvePoints 5),
the ambient particle share per visible biome (docs/plans/world-content-layers.md),
the lighting-pass emissive tap that only lights emissive materials, and the
runtime scenario names. Tier ids follow engine issue 2462 and stay provisional
until that issue lands.

Rules: the raster baseline is always available and every required feature has a
raster path on every tier; ray tracing is only used on an RT tier that falls back
to a raster tier and tells the player; aether concentration is shown by density
or emissive gain, never by whitening every surface; effects are presentation
only, never feed a hash, stay inside the engine particle limits and a game share,
and never flash faster than three times a second; nothing is approved or
accepted without the owner's decisions and evidence; no timing bar appears
anywhere (engine v0.8.0 owns every number).
"""

import os
import re
from decimal import Decimal

from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab

ENGINE_REF = "c5285042e1b5ee30417a412a2f91ff4a32f1c363"
TIERS_SCHEMA = "luminumbra.game.lighting-tiers.v1"
EFFECTS_SCHEMA = "luminumbra.game.aether-effects.v1"
TIERS_PATH = "content/rendering/lighting-tiers.json"
EFFECTS_PATH = "content/rendering/aether-effects.json"
WORKLOAD_DIR = "content/workloads/"

TIER_IDS = ("low", "high", "ultra-rt")
TIER_ISSUE = "d-addison/luminumbra#2462"
FEATURE_STATES = ("available", "pending-engine")
FEATURE_MODES = ("off", "raster", "rt")
CAPABILITIES = ("acceleration-structures", "ray-pipelines", "ray-queries")
LIGHTING_ASPECTS = ("animated-wildlife", "edited-terrain", "emissive", "foliage", "interior", "streamed-terrain")
REQUIRED_LIGHTING_ASPECTS = ("animated-wildlife", "edited-terrain", "foliage", "streamed-terrain")
LIGHTING_CAPTURES = ("baseline-image", "enhanced-image", "temporal")
LIGHTING_EVIDENCE = (
    "capture_sha256", "driver", "engine_revision", "game_revision", "hardware", "light_set_sha256",
    "measurements_sha256", "settings", "temporal_sha256",
)

PARTICLE_LIMITS = {"curve_points": 5, "max_emitters": 256, "max_instances": 65536, "max_streak_aspect": 16}
AMBIENT_INSTANCES_PER_BIOME = 4096
MAX_PULSE_HZ = 3
APPROVALS = ("accessibility", "art", "budgets", "field-mapping")
EFFECT_STATUSES = ("proposed", "approved", "accepted")
ADAPTER_STATES = ("available", "legacy-engine-named", "pending-engine")
TARGET_ADAPTER = "field-to-render"
EFFECT_KINDS = ("material-emissive", "particles")
ENERGY_MAPPINGS = {"material-emissive": ("emissive-gain",), "particles": ("density",)}
FLOW_MAPPINGS = {"material-emissive": (None,), "particles": ("drift", "streak")}
POLARITY_MAPPINGS = (None, "hue")
FIELD_STATES = ("high", "low", "off")
EFFECT_CAPTURES = ("after-image", "before-image", "hash-on-off", "temporal")
EFFECT_EVIDENCE = (
    "after_sha256", "before_sha256", "driver", "engine_revision", "field_sha256", "game_revision",
    "hardware", "hash_report_sha256", "settings",
)
SCENE_STATUSES = ("pending-engine", "pending-native-capture", "accepted")
SOURCE_KINDS = ("engine-scenario", "game-workload")
ENGINE_SCENARIOS = frozenset((
    "auto_world_smoke", "cloud_shadow_smoke", "creature_slice_smoke", "farlod_horizon_smoke",
    "foliage_visual_smoke", "lod_boundary_oscillation_smoke", "lod_ground_smoke",
    "lod_seam_arrival_smoke", "material_visual_smoke", "networked_session_smoke",
    "particle_emitter_determinism_smoke", "persistence_roundtrip_smoke", "player_view_smoke",
    "precipitation_smoke", "skinned_mesh_visual_smoke", "skybox_visual_smoke", "storm_reload_smoke",
    "temporal_audit", "timeofday_sweep_smoke", "water_visual_smoke", "weather_visual_smoke",
    "window_mode_stress_smoke", "world_visual_sweep",
))
# Whitening guard: a colour's weakest channel stays well below its strongest, and
# the effect colour leans blue-violet (blue is the strongest channel).
MIN_COLOUR_SPREAD = Decimal("0.3")

_BLOCKER_RE = re.compile(r"d-addison/luminumbra(-game)?#[1-9][0-9]*")
_SHA1_RE = re.compile(r"[0-9a-f]{40}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_TIMING_KEY_RE = re.compile(r"(^|_)(ms|fps|latency|frame_time|frametime|seconds)($|_)")
_ENGINE_SOURCE_RE = re.compile(r"(data|res|src)/[A-Za-z0-9_./-]+")


# --- shared helpers --------------------------------------------------------------------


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


def boolean(value, where):
    if type(value) is not bool:
        raise SchemaError("%s: requires true or false" % where)
    return value


def number(value, where, low, high):
    if type(value) not in (int, Decimal) or not low <= value <= high:
        raise SchemaError("%s: requires a number from %s to %s" % (where, low, high))
    return value


def count(value, where):
    if type(value) is not int or value < 0:
        raise SchemaError("%s: requires a non-negative integer" % where)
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


def check_engine_contract(contract, where, extra_required=(), extra_optional=()):
    check_keys(contract, {"engine_ref", "sources"} | set(extra_required), set(extra_optional), where)
    if contract["engine_ref"] != ENGINE_REF:
        raise SchemaError("%s.engine_ref: must be the engine revision the validator mirrors (%s)" % (where, ENGINE_REF))
    sorted_unique(contract["sources"], where + ".sources", allow_empty=False)
    for source in contract["sources"]:
        if not _ENGINE_SOURCE_RE.fullmatch(source) or ".." in source.split("/"):
            raise SchemaError("%s.sources: '%s' is not an engine repository path" % (where, source))
    return set(contract["sources"])


def check_scene_source(source, root, where):
    check_keys(source, {"kind", "ref"}, set(), where)
    if source["kind"] not in SOURCE_KINDS:
        raise SchemaError("%s.kind: must be one of %s" % (where, list(SOURCE_KINDS)))
    ref = text(source["ref"], where + ".ref")
    if source["kind"] == "engine-scenario":
        if ref not in ENGINE_SCENARIOS:
            raise SchemaError("%s.ref: '%s' is not an engine runtime scenario" % (where, ref))
        return
    parts = ref.split("/")
    if not ref.startswith(WORKLOAD_DIR) or not ref.endswith(".json") or ".." in parts or "" in parts:
        raise SchemaError("%s.ref: must be a JSON file under %s" % (where, WORKLOAD_DIR))
    if not os.path.isfile(os.path.join(root, *parts)):
        raise SchemaError("%s.ref: %s does not exist" % (where, ref))


def check_scene_status(row, where):
    if row["status"] not in SCENE_STATUSES:
        raise SchemaError("%s.status: must be one of %s" % (where, list(SCENE_STATUSES)))
    blockers(row["blockers"], where + ".blockers")
    if row["status"] == "pending-engine" and not row["blockers"]:
        raise SchemaError("%s: a pending-engine row must name at least one blocker" % where)
    if row["status"] != "pending-engine" and row["blockers"]:
        raise SchemaError("%s: only a pending-engine row may name blockers" % where)


# --- lighting tiers --------------------------------------------------------------------


def _check_feature(row, sources, where):
    check_keys(row, {"id", "required", "raster", "rt"}, set(), where)
    kebab(row["id"], where + ".id")
    boolean(row["required"], where + ".required")
    raster = row["raster"]
    check_keys(raster, {"state", "engine_source", "blockers"}, set(), where + ".raster")
    if raster["state"] not in FEATURE_STATES:
        raise SchemaError("%s.raster.state: must be one of %s" % (where, list(FEATURE_STATES)))
    blockers(raster["blockers"], where + ".raster.blockers")
    if raster["state"] == "available":
        if raster["blockers"]:
            raise SchemaError("%s.raster: an available raster path names no blockers" % where)
        if raster["engine_source"] not in sources:
            raise SchemaError("%s.raster.engine_source: must be one of engine_contract.sources" % where)
    else:
        if not raster["blockers"]:
            raise SchemaError("%s.raster: a pending raster path must name its blockers" % where)
        if raster["engine_source"] is not None:
            raise SchemaError("%s.raster.engine_source: a pending raster path has no engine source" % where)
    if row["rt"] is not None:
        check_keys(row["rt"], {"state", "blockers"}, set(), where + ".rt")
        if row["rt"]["state"] not in FEATURE_STATES:
            raise SchemaError("%s.rt.state: must be one of %s" % (where, list(FEATURE_STATES)))
        blockers(row["rt"]["blockers"], where + ".rt.blockers")
        if (row["rt"]["state"] == "pending-engine") != bool(row["rt"]["blockers"]):
            raise SchemaError("%s.rt: a pending RT path names blockers and an available one does not" % where)
    return row


def check_tiers(obj, root):
    check_schema_id(obj, TIERS_SCHEMA, "lighting")
    refuse_timing_keys(obj, "lighting")
    check_keys(obj, {"schema", "engine_contract", "status", "blockers", "features", "tiers",
                     "colour_reference_tier", "scenes"}, set(), "lighting")
    sources = check_engine_contract(obj["engine_contract"], "engine_contract", ("tier_issue",))
    if obj["engine_contract"]["tier_issue"] != TIER_ISSUE:
        raise SchemaError("engine_contract.tier_issue: tier ids follow %s" % TIER_ISSUE)
    check_scene_status(obj, "lighting")
    if obj["status"] == "accepted":
        raise SchemaError("lighting.status: the catalogue is accepted through its scenes, not as a whole")

    if not isinstance(obj["features"], list) or not obj["features"]:
        raise SchemaError("features: requires a nonempty list")
    features = {}
    for index, row in enumerate(obj["features"]):
        feature = _check_feature(row, sources, "features[%d]" % index)
        features[feature["id"]] = feature
    ids = [row["id"] for row in obj["features"]]
    if ids != sorted(set(ids)):
        raise SchemaError("features: ids must be sorted and unique")
    pending_feature = any(
        f["raster"]["state"] != "available" or (f["rt"] is not None and f["rt"]["state"] != "available")
        for f in features.values())
    if pending_feature and obj["status"] != "pending-engine":
        raise SchemaError("lighting.status: a feature is still pending engine work, so the catalogue is pending-engine")

    tiers = obj["tiers"]
    if not isinstance(tiers, list) or [t.get("id") if isinstance(t, dict) else None for t in tiers] != list(TIER_IDS):
        raise SchemaError("tiers: must be exactly %s in order (engine issue 2462)" % list(TIER_IDS))
    by_id = {}
    for index, tier in enumerate(tiers):
        where = "tiers[%d]" % index
        check_keys(tier, {"id", "floor", "rt", "floor_hardware", "required_capabilities", "fallback_tier",
                          "notify_on_fallback", "features"}, set(), where)
        boolean(tier["floor"], where + ".floor")
        boolean(tier["rt"], where + ".rt")
        sorted_unique(tier["floor_hardware"], where + ".floor_hardware")
        sorted_unique(tier["required_capabilities"], where + ".required_capabilities", CAPABILITIES)
        if tier["notify_on_fallback"] is not True:
            raise SchemaError("%s.notify_on_fallback: a tier is never silently refused" % where)
        if tier["floor"] != bool(tier["floor_hardware"]):
            raise SchemaError("%s: only the floor tier names floor hardware, and it must" % where)
        if tier["rt"] != bool(tier["required_capabilities"]):
            raise SchemaError("%s: an RT tier names the capabilities it needs and a raster tier names none" % where)
        modes = tier["features"]
        if not isinstance(modes, dict) or set(modes) != set(features):
            raise SchemaError("%s.features: must give a mode for every feature" % where)
        for feature_id, mode in sorted(modes.items()):
            fwhere = "%s.features.%s" % (where, feature_id)
            if mode not in FEATURE_MODES:
                raise SchemaError("%s: must be one of %s" % (fwhere, list(FEATURE_MODES)))
            feature = features[feature_id]
            if mode == "off" and feature["required"]:
                raise SchemaError("%s: a required feature is never off" % fwhere)
            if mode == "rt":
                if not tier["rt"]:
                    raise SchemaError("%s: ray tracing is only used on an RT tier" % fwhere)
                if feature["rt"] is None:
                    raise SchemaError("%s: the feature has no RT path" % fwhere)
        by_id[tier["id"]] = tier
    floors = [t["id"] for t in tiers if t["floor"]]
    if floors != ["low"]:
        raise SchemaError("tiers: low is the one floor tier")
    for tier in tiers:
        where = "tiers.%s" % tier["id"]
        fallback = tier["fallback_tier"]
        if tier["floor"]:
            if fallback is not None:
                raise SchemaError("%s.fallback_tier: the floor tier has nothing to fall back to" % where)
            continue
        if fallback not in by_id or TIER_IDS.index(fallback) >= TIER_IDS.index(tier["id"]):
            raise SchemaError("%s.fallback_tier: must name a lower tier" % where)
        if tier["rt"] and by_id[fallback]["rt"]:
            raise SchemaError("%s.fallback_tier: an RT tier falls back to a raster tier" % where)
    if obj["colour_reference_tier"] != "low":
        raise SchemaError("colour_reference_tier: material colour is judged against the raster floor tier (low)")

    scenes = obj["scenes"]
    if not isinstance(scenes, list) or not scenes:
        raise SchemaError("scenes: requires a nonempty list")
    covered = set()
    seen = []
    for index, row in enumerate(scenes):
        where = "scenes[%d]" % index
        check_keys(row, {"id", "aspects", "source", "tiers", "captures", "status", "blockers", "evidence"},
                   set(), where)
        seen.append(kebab(row["id"], where + ".id"))
        covered.update(sorted_unique(row["aspects"], where + ".aspects", LIGHTING_ASPECTS, False))
        check_scene_source(row["source"], root, where + ".source")
        sorted_unique(row["tiers"], where + ".tiers", TIER_IDS, False)
        if "low" not in row["tiers"]:
            raise SchemaError("%s.tiers: every scene keeps the raster baseline (low)" % where)
        if sorted_unique(row["captures"], where + ".captures") != sorted(LIGHTING_CAPTURES):
            raise SchemaError("%s.captures: must be %s" % (where, sorted(LIGHTING_CAPTURES)))
        check_scene_status(row, where)
        check_evidence(row["evidence"], row["status"], LIGHTING_EVIDENCE, where)
        if row["status"] == "accepted" and obj["status"] == "pending-engine":
            raise SchemaError("%s: a scene cannot be accepted while the catalogue is pending-engine" % where)
    if seen != sorted(set(seen)):
        raise SchemaError("scenes: ids must be sorted and unique")
    missing = sorted(set(REQUIRED_LIGHTING_ASPECTS) - covered)
    if missing:
        raise SchemaError("scenes: no scene exercises %s" % ", ".join(missing))
    return obj


# --- aether effects --------------------------------------------------------------------


def _check_colour(colour, where):
    if not isinstance(colour, list) or len(colour) != 3:
        raise SchemaError("%s: requires three channels" % where)
    for index, channel in enumerate(colour):
        number(channel, "%s[%d]" % (where, index), 0, 1)
    if max(colour) - min(colour) < MIN_COLOUR_SPREAD:
        raise SchemaError("%s: too close to white; concentration is shown by density, not whitening" % where)
    if colour[2] != max(colour):
        raise SchemaError("%s: the aether treatment leans blue-violet (blue is the strongest channel)" % where)


def _check_curve(curve, where):
    if not isinstance(curve, list) or len(curve) != PARTICLE_LIMITS["curve_points"]:
        raise SchemaError("%s: requires %d points (engine curve size)" % (where, PARTICLE_LIMITS["curve_points"]))
    for index, point in enumerate(curve):
        number(point, "%s[%d]" % (where, index), 0, 1)
    if curve[0] != 0:
        raise SchemaError("%s: no concentration shows no effect (first point 0)" % where)
    if any(b < a for a, b in zip(curve, curve[1:])):
        raise SchemaError("%s: must not decrease as concentration rises" % where)


def _check_effect(row, adapters, where):
    kind = row.get("kind") if isinstance(row, dict) else None
    common = {"id", "kind", "adapter", "interim_adapter", "mapping", "response_curve", "colour_rgb",
              "pulse_hz", "budget", "reduced_motion"}
    if kind == "particles":
        check_keys(row, common | {"blend", "max_streak_aspect", "alpha_max"}, set(), where)
    elif kind == "material-emissive":
        check_keys(row, common | {"surface_scope", "materials", "max_emissive_gain"}, set(), where)
    else:
        raise SchemaError("%s.kind: must be one of %s" % (where, list(EFFECT_KINDS)))
    kebab(row["id"], where + ".id")
    if row["adapter"] != TARGET_ADAPTER:
        raise SchemaError("%s.adapter: effects target the generic %s interface so the engine stays "
                          "independent of aether" % (where, TARGET_ADAPTER))
    interim = row["interim_adapter"]
    if interim is not None and (interim not in adapters or interim == TARGET_ADAPTER
                                or adapters[interim]["state"] == "pending-engine"):
        raise SchemaError("%s.interim_adapter: must be null or an existing engine path" % where)

    mapping = row["mapping"]
    check_keys(mapping, {"energy", "flow", "polarity"}, set(), where + ".mapping")
    if mapping["energy"] not in ENERGY_MAPPINGS[kind]:
        raise SchemaError("%s.mapping.energy: concentration maps to %s for %s"
                          % (where, list(ENERGY_MAPPINGS[kind]), kind))
    if mapping["flow"] not in FLOW_MAPPINGS[kind]:
        raise SchemaError("%s.mapping.flow: must be one of %s" % (where, list(FLOW_MAPPINGS[kind])))
    if mapping["polarity"] not in POLARITY_MAPPINGS:
        raise SchemaError("%s.mapping.polarity: must be one of %s" % (where, list(POLARITY_MAPPINGS)))
    _check_curve(row["response_curve"], where + ".response_curve")
    _check_colour(row["colour_rgb"], where + ".colour_rgb")
    number(row["pulse_hz"], where + ".pulse_hz", 0, MAX_PULSE_HZ)

    budget = row["budget"]
    check_keys(budget, {"emitters", "instances"}, set(), where + ".budget")
    count(budget["emitters"], where + ".budget.emitters")
    count(budget["instances"], where + ".budget.instances")
    if kind == "particles":
        if budget["emitters"] < 1 or budget["instances"] < 1:
            raise SchemaError("%s.budget: a particle effect needs emitters and instances" % where)
        if row["blend"] not in ("additive", "alpha"):
            raise SchemaError("%s.blend: must be additive or alpha" % where)
        number(row["max_streak_aspect"], where + ".max_streak_aspect", 1, PARTICLE_LIMITS["max_streak_aspect"])
        if mapping["flow"] == "streak" and row["max_streak_aspect"] <= 1:
            raise SchemaError("%s.max_streak_aspect: a streak needs an aspect above 1" % where)
        if mapping["flow"] != "streak" and row["max_streak_aspect"] != 1:
            raise SchemaError("%s.max_streak_aspect: only a streak effect elongates" % where)
        number(row["alpha_max"], where + ".alpha_max", 0, Decimal("0.5"))
    else:
        if budget != {"emitters": 0, "instances": 0}:
            raise SchemaError("%s.budget: a material effect spends no particles" % where)
        if row["surface_scope"] != "emissive-materials-only":
            raise SchemaError("%s.surface_scope: only emissive materials respond; lighting every surface "
                              "washes the world out" % where)
        sorted_unique(row["materials"], where + ".materials", allow_empty=False)
        number(row["max_emissive_gain"], where + ".max_emissive_gain", 0, 1)

    reduced = row["reduced_motion"]
    check_keys(reduced, {"motion_scale", "pulse_hz", "streak_aspect"}, set(), where + ".reduced_motion")
    number(reduced["motion_scale"], where + ".reduced_motion.motion_scale", 0, Decimal("0.25"))
    if reduced["pulse_hz"] != 0:
        raise SchemaError("%s.reduced_motion.pulse_hz: reduced motion stops pulsing" % where)
    if reduced["streak_aspect"] != 1:
        raise SchemaError("%s.reduced_motion.streak_aspect: reduced motion draws no streaks" % where)
    return row


def check_effects(obj, root):
    check_schema_id(obj, EFFECTS_SCHEMA, "effects")
    refuse_timing_keys(obj, "effects")
    check_keys(obj, {"schema", "status", "approvals", "blockers", "engine_contract", "game_share", "field",
                     "adapters", "effects", "accessibility", "authority", "costs", "scenes"}, set(), "effects")
    if obj["status"] not in EFFECT_STATUSES:
        raise SchemaError("effects.status: must be one of %s" % list(EFFECT_STATUSES))
    approvals = obj["approvals"]
    check_keys(approvals, set(APPROVALS), set(), "approvals")
    for key in APPROVALS:
        value = approvals[key]
        if value is None:
            if obj["status"] != "proposed":
                raise SchemaError("approvals.%s: an approved design names every owner decision" % key)
            continue
        check_keys(value, {"decision", "issue"}, set(), "approvals." + key)
        text(value["decision"], "approvals.%s.decision" % key)
        blockers([value["issue"]], "approvals.%s.issue" % key)
    blockers(obj["blockers"], "effects.blockers")

    contract = obj["engine_contract"]
    check_engine_contract(contract, "engine_contract", ("particle_limits", "ambient_instances_per_biome"))
    if contract["particle_limits"] != PARTICLE_LIMITS:
        raise SchemaError("engine_contract.particle_limits: must match the engine ParticlePass limits %s"
                          % PARTICLE_LIMITS)
    if contract["ambient_instances_per_biome"] != AMBIENT_INSTANCES_PER_BIOME:
        raise SchemaError("engine_contract.ambient_instances_per_biome: must match the engine plan (%d)"
                          % AMBIENT_INSTANCES_PER_BIOME)
    share = obj["game_share"]
    check_keys(share, {"emitters", "instances"}, set(), "game_share")
    if not 1 <= count(share["emitters"], "game_share.emitters") <= PARTICLE_LIMITS["max_emitters"] // 2:
        raise SchemaError("game_share.emitters: must leave at least half the engine emitters for weather and spray")
    if not 1 <= count(share["instances"], "game_share.instances") <= AMBIENT_INSTANCES_PER_BIOME:
        raise SchemaError("game_share.instances: must fit the ambient share per visible biome")

    field = obj["field"]
    check_keys(field, {"channels", "derived"}, set(), "field")
    channels = {}
    for index, channel in enumerate(field["channels"] if isinstance(field["channels"], list) else [None]):
        where = "field.channels[%d]" % index
        check_keys(channel, {"id", "range", "meaning"}, set(), where)
        text(channel["meaning"], where + ".meaning")
        channels[kebab(channel["id"], where + ".id")] = channel["range"]
    if len(field["channels"]) != 2 or channels != {"energy": [0, 1], "polarity": [-1, 1]}:
        raise SchemaError("field.channels: must be energy [0, 1] and polarity [-1, 1] (the engine dual tap)")
    derived = field["derived"]
    if not isinstance(derived, list) or len(derived) != 1:
        raise SchemaError("field.derived: requires the flow channel")
    check_keys(derived[0], {"id", "from", "meaning"}, set(), "field.derived[0]")
    text(derived[0]["meaning"], "field.derived[0].meaning")
    if derived[0]["id"] != "flow" or derived[0]["from"] != "energy":
        raise SchemaError("field.derived[0]: flow is derived from the energy gradient")

    adapters = {}
    for index, row in enumerate(obj["adapters"] if isinstance(obj["adapters"], list) else [None]):
        where = "adapters[%d]" % index
        check_keys(row, {"id", "state", "engine_api", "blockers"}, set(), where)
        if row["state"] not in ADAPTER_STATES:
            raise SchemaError("%s.state: must be one of %s" % (where, list(ADAPTER_STATES)))
        blockers(row["blockers"], where + ".blockers")
        if (row["state"] == "available") == bool(row["blockers"]):
            raise SchemaError("%s: only an available adapter names no blockers" % where)
        if (row["state"] == "pending-engine") != (row["engine_api"] is None):
            raise SchemaError("%s.engine_api: a pending adapter has no engine API and the others do" % where)
        if row["engine_api"] is not None:
            text(row["engine_api"], where + ".engine_api")
            if row["state"] == "available" and "aether" in row["engine_api"].lower():
                raise SchemaError("%s: an engine API named for aether is legacy-engine-named, not available" % where)
        adapters[kebab(row["id"], where + ".id")] = row
    ids = [row["id"] for row in obj["adapters"]]
    if ids != sorted(set(ids)):
        raise SchemaError("adapters: ids must be sorted and unique")
    if TARGET_ADAPTER not in adapters:
        raise SchemaError("adapters: must list the generic %s interface" % TARGET_ADAPTER)
    target_pending = adapters[TARGET_ADAPTER]["state"] != "available"
    if target_pending:
        for blocker in adapters[TARGET_ADAPTER]["blockers"]:
            if blocker not in obj["blockers"]:
                raise SchemaError("effects.blockers: missing %s (the %s interface is pending)" % (blocker, TARGET_ADAPTER))

    effects = obj["effects"]
    if not isinstance(effects, list) or not effects:
        raise SchemaError("effects: requires a nonempty list")
    emitters = instances = 0
    for index, row in enumerate(effects):
        effect = _check_effect(row, adapters, "effects[%d]" % index)
        emitters += effect["budget"]["emitters"]
        instances += effect["budget"]["instances"]
    ids = [row["id"] for row in effects]
    if ids != sorted(set(ids)):
        raise SchemaError("effects: ids must be sorted and unique")
    if emitters > share["emitters"]:
        raise SchemaError("effects: %d emitters exceed the game share of %d" % (emitters, share["emitters"]))
    if instances > share["instances"]:
        raise SchemaError("effects: %d instances exceed the game share of %d" % (instances, share["instances"]))

    accessibility = obj["accessibility"]
    check_keys(accessibility, {"max_pulse_hz", "intensity_setting", "reduced_motion_setting",
                               "non_emissive_colour"}, set(), "accessibility")
    number(accessibility["max_pulse_hz"], "accessibility.max_pulse_hz", 0, MAX_PULSE_HZ)
    for row in effects:
        if row["pulse_hz"] > accessibility["max_pulse_hz"]:
            raise SchemaError("effects.%s.pulse_hz: above accessibility.max_pulse_hz" % row["id"])
    if accessibility["intensity_setting"] is not True or accessibility["reduced_motion_setting"] is not True:
        raise SchemaError("accessibility: the player can always lower intensity and reduce motion")
    if accessibility["non_emissive_colour"] != "unchanged":
        raise SchemaError("accessibility.non_emissive_colour: natural material colour is preserved")
    if obj["authority"] != {"presentation_only": True, "feeds_hash": False}:
        raise SchemaError("authority: effects are presentation only and never feed a hash")
    if obj["costs"] is not None:
        check_keys(obj["costs"], {"measurements_sha256", "engine_revision"}, set(), "costs")
        revision(obj["costs"]["engine_revision"], "costs.engine_revision")
        if not isinstance(obj["costs"]["measurements_sha256"], str) or not _SHA256_RE.fullmatch(
                obj["costs"]["measurements_sha256"]):
            raise SchemaError("costs.measurements_sha256: requires 64 lowercase hex")

    scenes = obj["scenes"]
    if not isinstance(scenes, list) or not scenes:
        raise SchemaError("scenes: requires a nonempty list")
    seen = []
    for index, row in enumerate(scenes):
        where = "scenes[%d]" % index
        check_keys(row, {"id", "source", "field_states", "captures", "status", "blockers", "evidence"}, set(), where)
        seen.append(kebab(row["id"], where + ".id"))
        check_scene_source(row["source"], root, where + ".source")
        states = sorted_unique(row["field_states"], where + ".field_states", FIELD_STATES)
        if "off" not in states or len(states) < 2:
            raise SchemaError("%s.field_states: compares the field off against at least one level" % where)
        if sorted_unique(row["captures"], where + ".captures") != sorted(EFFECT_CAPTURES):
            raise SchemaError("%s.captures: must be %s" % (where, sorted(EFFECT_CAPTURES)))
        check_scene_status(row, where)
        check_evidence(row["evidence"], row["status"], EFFECT_EVIDENCE, where)
        if row["status"] == "accepted" and (obj["status"] == "proposed" or target_pending):
            raise SchemaError("%s: a scene is accepted only after approval and the %s interface" % (where, TARGET_ADAPTER))
    if seen != sorted(set(seen)):
        raise SchemaError("scenes: ids must be sorted and unique")

    if obj["status"] == "accepted":
        if target_pending or obj["costs"] is None or any(s["status"] != "accepted" for s in scenes):
            raise SchemaError("effects.status: accepted needs the %s interface, measured costs and every scene "
                              "accepted" % TARGET_ADAPTER)
    if not target_pending and obj["status"] == "accepted" and obj["blockers"]:
        raise SchemaError("effects.blockers: an accepted design names no blockers")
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
    TIERS_SCHEMA: _runner(TIERS_PATH, check_tiers),
    EFFECTS_SCHEMA: _runner(EFFECTS_PATH, check_effects),
}
