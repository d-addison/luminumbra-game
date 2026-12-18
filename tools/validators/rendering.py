"""Validators for the v0.7.0 rendering-foundation data in content/rendering/.

Three documents, each at a fixed path:

- content/rendering/graphics-settings.json (luminumbra.game.graphics-settings.v1):
  game presets over the engine base presets, hardware tiers and explained
  option states (game issue 24).
- content/rendering/scene-acceptance.json (luminumbra.game.render-scene-acceptance.v1):
  material, weather, water and long-view acceptance scenes (game issue 23).
- content/rendering/parity-matrix.json (luminumbra.game.render-parity-matrix.v1):
  composed scene and UI parity across backends and platforms (game issue 22).

The engine vocabularies below are copied from engine devel at ENGINE_REF:
GraphicsPresets.cpp (base presets and ApplyGraphicsOverrides ranges),
GraphicsPresetClassifier.cpp (GPU allowlist), RuntimeScenarioConfig.h
(scenario names), CaptureVerdict.cpp (verdict checks), tools/visual_critique.py
and tools/frame_defects.py (critique flags), data/common/physical_materials.json,
tools/blender/kit_finish.json (finish classes) and data/ui/*.rml.

Shared rules: no document may carry a timing bar (frame-time, fps or latency
numbers belong to engine v0.8.0); a row that is not accepted carries null
evidence; a pending-engine row names at least one blocker; nothing is accepted
without complete evidence identities.
"""

import os
import re
from decimal import Decimal

from lumlib.engine_inventory import MAX_DOCUMENT_BYTES, read_captured
from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab, load_json_bytes

ENGINE_REF = "c5285042e1b5ee30417a412a2f91ff4a32f1c363"

SETTINGS_SCHEMA = "luminumbra.game.graphics-settings.v1"
SCENES_SCHEMA = "luminumbra.game.render-scene-acceptance.v1"
PARITY_SCHEMA = "luminumbra.game.render-parity-matrix.v1"
SETTINGS_PATH = "content/rendering/graphics-settings.json"
SCENES_PATH = "content/rendering/scene-acceptance.json"
PARITY_PATH = "content/rendering/parity-matrix.json"
DISTANT_SCENES_PATH = "content/scenes/distant-world.json"

BASE_PRESETS = ("low", "medium", "high", "ultra")
# Overridable values of each engine base preset (GraphicsPresets.cpp, preset revision 4).
BASE_VALUES = {
    "low": {"render_scale": Decimal("0.67"), "grass_density": Decimal("0.4"), "grass_fade_start_m": 24,
            "grass_fade_end_m": 48, "far_terrain_radius_m": 1500, "shadow_resolution": 1024,
            "volumetric_quality": 0, "grass_enabled": True, "terrain_near_refinement": False, "ui_blur": "off"},
    "medium": {"render_scale": Decimal("0.80"), "grass_density": Decimal("0.8"), "grass_fade_start_m": 32,
               "grass_fade_end_m": 64, "far_terrain_radius_m": 2250, "shadow_resolution": 1536,
               "volumetric_quality": 0, "grass_enabled": True, "terrain_near_refinement": False, "ui_blur": "half"},
    "high": {"render_scale": 1, "grass_density": Decimal("1.2"), "grass_fade_start_m": 40,
             "grass_fade_end_m": 80, "far_terrain_radius_m": 3000, "shadow_resolution": 2048,
             "volumetric_quality": 1, "grass_enabled": True, "terrain_near_refinement": True, "ui_blur": "full"},
    "ultra": {"render_scale": 1, "grass_density": Decimal("1.6"), "grass_fade_start_m": 48,
              "grass_fade_end_m": 92, "far_terrain_radius_m": 3000, "shadow_resolution": 2048,
              "volumetric_quality": 1, "grass_enabled": True, "terrain_near_refinement": True, "ui_blur": "full"},
}
NUMERIC_RANGES = {
    "render_scale": (Decimal("0.5"), Decimal("1.0")),
    "grass_density": (Decimal("0.1"), Decimal("2.0")),
    "grass_fade_start_m": (Decimal("0"), Decimal("160")),
    "grass_fade_end_m": (Decimal("1"), Decimal("160")),
    "far_terrain_radius_m": (Decimal("768"), Decimal("3000")),
}
NUMERIC_CHOICES = {"shadow_resolution": (1024, 1536, 2048), "volumetric_quality": (0, 1)}
BOOL_OVERRIDES = ("grass_enabled", "terrain_near_refinement")
STRING_CHOICES = {"ui_blur": ("off", "half", "full")}
OVERRIDE_KEYS = (frozenset(NUMERIC_RANGES) | frozenset(NUMERIC_CHOICES) | frozenset(BOOL_OVERRIDES)
                 | frozenset(STRING_CHOICES))
CLASSIFIER_GPUS = {
    "GTX 1060": "low", "RX 580": "low",
    "GTX 1660 SUPER": "medium", "RTX 2060": "medium", "RX 5600 XT": "medium",
    "RTX 3060 TI": "high", "RTX 3070": "high", "RX 6700 XT": "high",
    "RTX 5070 TI": "ultra",
}
OPTION_STATES = ("available", "restart-required", "unavailable", "fallback")
SECTIONS = ("user.graphics", "user.video")

ENGINE_SCENARIOS = frozenset((
    "auto_world_smoke", "cloud_shadow_smoke", "creature_slice_smoke", "farlod_horizon_smoke",
    "foliage_visual_smoke", "lod_boundary_oscillation_smoke", "lod_ground_smoke",
    "lod_seam_arrival_smoke", "material_visual_smoke", "networked_session_smoke",
    "particle_emitter_determinism_smoke", "persistence_roundtrip_smoke", "player_view_smoke",
    "precipitation_smoke", "skinned_mesh_visual_smoke", "skybox_visual_smoke", "storm_reload_smoke",
    "temporal_audit", "timeofday_sweep_smoke", "water_visual_smoke", "weather_visual_smoke",
    "window_mode_stress_smoke", "world_visual_sweep",
))
SWEEP_SCENARIO = "world_visual_sweep"
SWEEP_LABELS = {
    "time": ("dawn", "noon", "dusk", "night"),
    "season": ("summer", "winter"),
    "weather": ("clear", "storm"),
    "view": ("down35", "up25", "yaw000", "yaw120", "yaw240", "horizon_vista", "water_shore"),
}
VERDICT_CHECKS = frozenset((
    "frame_health", "twilight_cliff", "clear_moon_night_underexposed", "predawn_glow",
    "night_horizon_bright_band", "night_horizon_row_step", "weather_churn", "run_complete",
))
CRITIQUE_FLAGS = frozenset((
    "PLANT_OVERSATURATED", "DEAD_BLACK_FRAME", "FLAT_DARK_NO_DETAIL", "WASHED_OUT",
    "GREEN_SKY_SPECKLE", "NIGHT_STORM_TOO_BLACK", "CLOUDS_FLAT_NO_STRUCTURE", "AURORA_AT_DUSK",
    "FOLIAGE_SPARSE", "SKY_VERTICAL_SEAM", "DUSK_DOME_NO_BLUE", "CHUNK_LUMA_STEP", "CHUNK_GRASS_STEP",
    "EDGE_BLACK_WEDGE", "BRIGHT_SPECKS", "SNOW_RAIN_STREAKS", "DUSK_FOG_WEDGE", "CANOPY_SHADOW_ORANGE",
    "WATER_TRIANGLE_CHECKER", "FLAT_WHITE_PLATE", "GRASS_SPECULAR_BLOTCH", "WATER_BED_GAP",
    "LOW_TEXTURE_DETAIL", "AURORA_PANEL_STEPS", "AURORA_STRAIGHT_EDGE", "HORIZON_BRIGHT_BAND",
    "HORIZON_ROW_STEP", "MOON_DISC_MISSING", "NIGHT_HORIZON_BAND", "SHRUB_DISC",
    "SKY_DECK_FLAT_NATIVE", "SKY_DECK_STREAKS_NATIVE", "STORM_FOG_TINT",
))
PHYSICAL_MATERIALS = frozenset((
    "alloy", "bone", "cloth", "copper", "fibre", "fired_clay", "glass", "gourd_shell", "leather",
    "resin", "rope", "rusted_steel", "soil", "steel", "stone", "thatch", "wax", "wood_charred",
    "wood_dry", "wood_wet",
))
# Interim finish classes on devel. New classes from the engine material lanes are added
# here when they land; until then a scene that needs them is pending-engine with a blocker.
FINISH_CLASSES = frozenset(("matte_dielectric", "painted_worn_metal", "glass"))
SCENE_CATEGORIES = ("material", "weather", "water", "long-view")
SCENE_STATUSES = ("pending-engine", "pending-native-capture", "accepted")
BACKENDS = ("gl", "vulkan")
PLATFORMS = ("linux-native", "linux-proton", "windows-native")
UI_TOOLKITS = ("rmlui", "imgui")
UI_DOCUMENTS = frozenset((
    "codex.rml", "gallery.rml", "hud.rml", "main_menu.rml", "pause.rml", "photo_mode.rml",
    "settings.rml", "window.rml", "world_creation.rml", "world_selection.rml",
))
REQUIRED_EVIDENCE = (
    "backend", "capture_sha256", "content_sha256", "driver", "engine_revision", "game_revision",
    "hardware", "platform", "settings",
)

_BLOCKER_RE = re.compile(r"d-addison/luminumbra(-game)?#[1-9][0-9]*")
_SHA1_RE = re.compile(r"[0-9a-f]{40}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_OPTION_ID_RE = re.compile(r"[a-z0-9]+([_-][a-z0-9]+)*")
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
    """Require a sorted list of unique strings, optionally drawn from ALLOWED."""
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


def engine_ref(value, where):
    if not isinstance(value, str) or not _SHA1_RE.fullmatch(value):
        raise SchemaError("%s: requires a 40-character lowercase revision" % where)


def unique_ids(rows, where):
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise SchemaError("%s: duplicate id" % where)
    return ids


def check_evidence(evidence, status, where):
    """A row is accepted only with complete evidence; any other row has null evidence."""
    if status != "accepted":
        if evidence is not None:
            raise SchemaError("%s.evidence: must be null until the row is accepted" % where)
        return
    check_keys(evidence, set(REQUIRED_EVIDENCE), set(), where + ".evidence")
    for key in REQUIRED_EVIDENCE:
        value = evidence[key]
        if key.endswith("_sha256"):
            if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
                raise SchemaError("%s.evidence.%s: requires 64 lowercase hex" % (where, key))
        elif key.endswith("_revision"):
            engine_ref(value, "%s.evidence.%s" % (where, key))
        else:
            text(value, "%s.evidence.%s" % (where, key))


def check_status_blockers(row, where):
    """A pending-engine row names its blockers; no other row names any."""
    blockers(row["blockers"], where + ".blockers")
    if row["status"] == "pending-engine" and not row["blockers"]:
        raise SchemaError("%s: a pending-engine row must name at least one blocker" % where)
    if row["status"] != "pending-engine" and row["blockers"]:
        raise SchemaError("%s: only a pending-engine row may name blockers" % where)


def load_sibling(root, rel):
    """Load another content document for a cross-file reference."""
    full = os.path.join(root, *rel.split("/"))
    try:
        raw = read_captured(full)
    except (OSError, SchemaError) as exc:
        raise SchemaError("cannot read %s: %s" % (rel, exc)) from None
    return load_json_bytes(raw, rel, max_bytes=MAX_DOCUMENT_BYTES)


def nonempty_list(value, where):
    if not isinstance(value, list) or not value:
        raise SchemaError("%s: requires a nonempty list" % where)
    return value


# --- graphics settings ---------------------------------------------------------------


def _override_value(key, value, where):
    if key in NUMERIC_RANGES:
        if type(value) not in (int, Decimal):
            raise SchemaError("%s: requires a number" % where)
        low, high = NUMERIC_RANGES[key]
        if not low <= Decimal(value) <= high:
            raise SchemaError("%s: outside the engine range %s..%s" % (where, low, high))
    elif key in NUMERIC_CHOICES:
        if type(value) not in (int, Decimal) or Decimal(value) not in [Decimal(c) for c in NUMERIC_CHOICES[key]]:
            raise SchemaError("%s: must be one of %s" % (where, list(NUMERIC_CHOICES[key])))
    elif key in BOOL_OVERRIDES:
        if not isinstance(value, bool):
            raise SchemaError("%s: requires a boolean" % where)
    elif key in STRING_CHOICES:
        if value not in STRING_CHOICES[key]:
            raise SchemaError("%s: must be one of %s" % (where, list(STRING_CHOICES[key])))
    else:
        raise SchemaError("%s: not an engine-overridable graphics key" % where)


def resolve_preset(preset):
    """Return the effective overridable values of a game preset (engine base plus overrides)."""
    values = dict(BASE_VALUES[preset["engine_base_preset"]])
    values.update(preset["overrides"])
    return values


def _check_presets(presets):
    nonempty_list(presets, "presets")
    for preset in presets:
        check_keys(preset, {"id", "label", "engine_base_preset", "intent", "overrides", "status"}, set(), "preset")
        where = "preset %s" % preset["id"]
        kebab(preset["id"], where + ".id")
        text(preset["label"], where + ".label")
        text(preset["intent"], where + ".intent")
        base = preset["engine_base_preset"]
        if base not in BASE_PRESETS:
            raise SchemaError("%s.engine_base_preset: must be one of %s" % (where, list(BASE_PRESETS)))
        if preset["status"] != "proposed":
            raise SchemaError("%s.status: presets stay proposed until the settings matrix is accepted" % where)
        if not isinstance(preset["overrides"], dict):
            raise SchemaError("%s.overrides: requires an object" % where)
        for key, value in preset["overrides"].items():
            _override_value(key, value, "%s.overrides.%s" % (where, key))
            if BASE_VALUES[base][key] == value:
                raise SchemaError("%s.overrides.%s: repeats the base preset value" % (where, key))
        values = resolve_preset(preset)
        if Decimal(values["grass_fade_start_m"]) >= Decimal(values["grass_fade_end_m"]):
            raise SchemaError("%s: grass fade start must be below fade end (the engine refuses it)" % where)
    ids = unique_ids(presets, "presets")
    for base in BASE_PRESETS:
        if base not in ids:
            raise SchemaError("presets: every engine base preset needs a game preset with its id (missing '%s')" % base)
        match = next(p for p in presets if p["id"] == base)
        if match["engine_base_preset"] != base or match["overrides"]:
            raise SchemaError("preset %s: must be the unmodified engine base preset" % base)
    return {preset["id"]: preset for preset in presets}


def _check_tiers(tiers, presets):
    nonempty_list(tiers, "hardware_tiers")
    seen_gpus = set()
    last_rank = -1
    for tier in tiers:
        check_keys(tier, {"id", "engine_recommended_preset", "default_game_preset", "reference_gpus",
                          "lighting_tier", "note"}, set(), "hardware tier")
        where = "hardware tier %s" % tier["id"]
        kebab(tier["id"], where + ".id")
        text(tier["note"], where + ".note")
        recommended = tier["engine_recommended_preset"]
        if recommended not in BASE_PRESETS:
            raise SchemaError("%s.engine_recommended_preset: must be an engine base preset" % where)
        rank = BASE_PRESETS.index(recommended)
        if rank <= last_rank:
            raise SchemaError("%s: tiers must be ordered by strictly rising engine preset" % where)
        last_rank = rank
        default = presets.get(tier["default_game_preset"])
        if default is None:
            raise SchemaError("%s.default_game_preset: unknown game preset" % where)
        if BASE_PRESETS.index(default["engine_base_preset"]) > rank:
            raise SchemaError("%s.default_game_preset: must not exceed the engine recommendation" % where)
        for gpu in nonempty_list(tier["reference_gpus"], where + ".reference_gpus"):
            if CLASSIFIER_GPUS.get(gpu) != recommended:
                raise SchemaError("%s.reference_gpus: '%s' is not on the engine allowlist for %s" % (where, gpu, recommended))
            seen_gpus.add(gpu)
        if tier["lighting_tier"] is not None:
            raise SchemaError("%s.lighting_tier: engine lighting tier ids are not defined yet; keep null" % where)
    unique_ids(tiers, "hardware_tiers")
    if seen_gpus != set(CLASSIFIER_GPUS):
        missing = sorted(set(CLASSIFIER_GPUS) - seen_gpus)
        raise SchemaError("hardware_tiers: engine allowlist GPUs missing from every tier: %s" % ", ".join(missing))


def _check_options(options):
    nonempty_list(options, "options")
    for option in options:
        check_keys(option, {"id", "section", "state", "explanation"}, {"blockers"}, "option")
        where = "option %s" % option["id"]
        if not isinstance(option["id"], str) or not _OPTION_ID_RE.fullmatch(option["id"]):
            raise SchemaError("%s.id: requires a lowercase id" % where)
        text(option["explanation"], where + ".explanation")
        state = option["state"]
        if state not in OPTION_STATES:
            raise SchemaError("%s.state: must be one of %s" % (where, list(OPTION_STATES)))
        if state == "unavailable":
            if option["section"] is not None:
                raise SchemaError("%s.section: an unavailable option is never persisted" % where)
        elif option["section"] not in SECTIONS:
            raise SchemaError("%s.section: must be one of %s" % (where, list(SECTIONS)))
        if state in ("unavailable", "fallback"):
            if not option.get("blockers"):
                raise SchemaError("%s: an %s option must name its blockers" % (where, state))
            blockers(option["blockers"], where + ".blockers")
        elif "blockers" in option:
            raise SchemaError("%s: an %s option must not name blockers" % (where, state))
        if option["id"] in OVERRIDE_KEYS and (state != "available" or option["section"] != "user.graphics"):
            raise SchemaError("%s: engine-overridable keys are available graphics settings" % where)
    unique_ids(options, "options")


def check_graphics_settings(obj):
    check_schema_id(obj, SETTINGS_SCHEMA, "graphics-settings")
    refuse_timing_keys(obj, "graphics-settings")
    check_keys(obj, {"schema", "description", "engine_contract", "status", "blockers", "presets",
                     "hardware_tiers", "options", "evidence"}, set(), "graphics-settings")
    text(obj["description"], "graphics-settings.description")
    contract = obj["engine_contract"]
    check_keys(contract, {"engine_ref", "presets_source", "classifier_source", "preset_revision",
                          "classifier_rules_revision", "persisted_sections"}, set(), "engine_contract")
    engine_ref(contract["engine_ref"], "engine_contract.engine_ref")
    if type(contract["preset_revision"]) is not int or contract["preset_revision"] != 4:
        raise SchemaError("engine_contract.preset_revision: this table mirrors engine preset revision 4")
    if type(contract["classifier_rules_revision"]) is not int or contract["classifier_rules_revision"] != 1:
        raise SchemaError("engine_contract.classifier_rules_revision: this table mirrors classifier rules revision 1")
    text(contract["presets_source"], "engine_contract.presets_source")
    text(contract["classifier_source"], "engine_contract.classifier_source")
    sorted_unique(contract["persisted_sections"], "engine_contract.persisted_sections", SECTIONS, False)
    if obj["status"] not in ("pending-engine", "accepted"):
        raise SchemaError("graphics-settings.status: must be pending-engine or accepted")
    check_status_blockers(obj, "graphics-settings")
    check_evidence(obj["evidence"], obj["status"], "graphics-settings")
    presets = _check_presets(obj["presets"])
    _check_tiers(obj["hardware_tiers"], presets)
    _check_options(obj["options"])
    return obj


# --- scene acceptance ----------------------------------------------------------------


def _distant_station_ids(root):
    doc = load_sibling(root, DISTANT_SCENES_PATH)
    return {row["id"] for row in doc.get("stations", []) if isinstance(row, dict) and "id" in row}


def _check_scene(scene, stations, presets):
    check_keys(scene, {"id", "category", "intent", "engine_scenario", "physical_materials", "finish_classes",
                       "graphics_presets", "verdict_checks", "forbidden_flags", "status", "blockers", "evidence"},
               {"labels", "distant_stations"}, "scene")
    where = "scene %s" % scene["id"]
    kebab(scene["id"], where + ".id")
    text(scene["intent"], where + ".intent")
    if scene["category"] not in SCENE_CATEGORIES:
        raise SchemaError("%s.category: must be one of %s" % (where, list(SCENE_CATEGORIES)))
    if scene["engine_scenario"] not in ENGINE_SCENARIOS:
        raise SchemaError("%s.engine_scenario: not an engine runtime scenario" % where)
    if scene["engine_scenario"] == SWEEP_SCENARIO:
        labels = scene.get("labels")
        check_keys(labels, set(SWEEP_LABELS), set(), where + ".labels")
        for axis, allowed in SWEEP_LABELS.items():
            if labels[axis] not in allowed:
                raise SchemaError("%s.labels.%s: '%s' is not a world_visual_sweep label" % (where, axis, labels[axis]))
    elif "labels" in scene:
        raise SchemaError("%s.labels: only world_visual_sweep scenes take sweep labels" % where)
    sorted_unique(scene["physical_materials"], where + ".physical_materials", PHYSICAL_MATERIALS)
    sorted_unique(scene["finish_classes"], where + ".finish_classes", FINISH_CLASSES)
    if scene["category"] == "material" and not scene["physical_materials"]:
        raise SchemaError("%s.physical_materials: a material scene names its materials" % where)
    sorted_unique(scene["verdict_checks"], where + ".verdict_checks", VERDICT_CHECKS, False)
    for required in ("frame_health", "run_complete"):
        if required not in scene["verdict_checks"]:
            raise SchemaError("%s.verdict_checks: must include %s" % (where, required))
    sorted_unique(scene["forbidden_flags"], where + ".forbidden_flags", CRITIQUE_FLAGS, False)
    sorted_unique(scene["graphics_presets"], where + ".graphics_presets", presets, False)
    if "distant_stations" in scene:
        if scene["category"] != "long-view":
            raise SchemaError("%s.distant_stations: only long-view scenes reference distant stations" % where)
        sorted_unique(scene["distant_stations"], where + ".distant_stations", stations, False)
    if scene["status"] not in SCENE_STATUSES:
        raise SchemaError("%s.status: must be one of %s" % (where, list(SCENE_STATUSES)))
    check_status_blockers(scene, where)
    check_evidence(scene["evidence"], scene["status"], where)


def check_scene_acceptance(obj, root=None):
    """Validate the scene catalogue; with ROOT, also resolve presets and distant stations."""
    check_schema_id(obj, SCENES_SCHEMA, "scene-acceptance")
    refuse_timing_keys(obj, "scene-acceptance")
    check_keys(obj, {"schema", "description", "engine_ref", "distant_scene_set", "scenes"}, set(), "scene-acceptance")
    text(obj["description"], "scene-acceptance.description")
    engine_ref(obj["engine_ref"], "scene-acceptance.engine_ref")
    if obj["distant_scene_set"] != DISTANT_SCENES_PATH:
        raise SchemaError("scene-acceptance.distant_scene_set: must be " + DISTANT_SCENES_PATH)
    stations = presets = None
    if root is not None:
        stations = _distant_station_ids(root)
        presets = {row["id"] for row in load_sibling(root, SETTINGS_PATH)["presets"]}
    scenes = nonempty_list(obj["scenes"], "scenes")
    for scene in scenes:
        _check_scene(scene, stations, presets)
    unique_ids(scenes, "scenes")
    categories = {scene["category"] for scene in scenes}
    for category in SCENE_CATEGORIES:
        if category not in categories:
            raise SchemaError("scenes: no %s scene" % category)
    return obj


# --- parity matrix -------------------------------------------------------------------


def _check_backends(backends):
    if not isinstance(backends, list):
        raise SchemaError("backends: requires a list")
    for backend in backends:
        check_keys(backend, {"id", "status", "blockers", "note"}, set(), "backend")
        where = "backend %s" % backend["id"]
        if backend["id"] not in BACKENDS:
            raise SchemaError("%s: must be an engine RHI backend name %s" % (where, list(BACKENDS)))
        if backend["status"] not in ("shipping", "pending-engine"):
            raise SchemaError("%s.status: must be shipping or pending-engine" % where)
        text(backend["note"], where + ".note")
        check_status_blockers(backend, where)
    if [b["id"] for b in backends] != list(BACKENDS):
        raise SchemaError("backends: must list %s in that order" % list(BACKENDS))
    if backends[0]["status"] != "shipping":
        raise SchemaError("backend gl: is the shipping parity reference")
    return {b["id"] for b in backends if b["status"] == "shipping"}


def _check_targets(obj, scene_ids):
    for composition in obj["compositions"]:
        check_keys(composition, {"id", "engine_scenarios", "scenes"}, set(), "composition")
        where = "composition %s" % composition["id"]
        kebab(composition["id"], where + ".id")
        sorted_unique(composition["engine_scenarios"], where + ".engine_scenarios", ENGINE_SCENARIOS, False)
        sorted_unique(composition["scenes"], where + ".scenes", scene_ids)
    for flow in obj["ui_flows"]:
        check_keys(flow, {"id", "toolkit", "documents"}, set(), "ui flow")
        where = "ui flow %s" % flow["id"]
        kebab(flow["id"], where + ".id")
        if flow["toolkit"] not in UI_TOOLKITS:
            raise SchemaError("%s.toolkit: must be one of %s" % (where, list(UI_TOOLKITS)))
        if flow["toolkit"] == "rmlui":
            sorted_unique(flow["documents"], where + ".documents", UI_DOCUMENTS, False)
        elif flow["documents"]:
            raise SchemaError("%s.documents: only RmlUi flows name documents" % where)
    for case in obj["lifecycle_cases"]:
        check_keys(case, {"id", "engine_scenarios", "blockers"}, set(), "lifecycle case")
        where = "lifecycle case %s" % case["id"]
        kebab(case["id"], where + ".id")
        sorted_unique(case["engine_scenarios"], where + ".engine_scenarios", ENGINE_SCENARIOS)
        blockers(case["blockers"], where + ".blockers")
    ids = (unique_ids(nonempty_list(obj["compositions"], "compositions"), "compositions")
           + unique_ids(nonempty_list(obj["ui_flows"], "ui_flows"), "ui_flows")
           + unique_ids(nonempty_list(obj["lifecycle_cases"], "lifecycle_cases"), "lifecycle_cases"))
    if len(ids) != len(set(ids)):
        raise SchemaError("parity-matrix: composition, UI flow and lifecycle ids must not collide")
    return set(ids)


def check_parity_matrix(obj, root=None):
    """Validate the parity matrix; with ROOT, also resolve scene references."""
    check_schema_id(obj, PARITY_SCHEMA, "parity-matrix")
    refuse_timing_keys(obj, "parity-matrix")
    check_keys(obj, {"schema", "description", "engine_ref", "scene_catalogue", "status", "blockers", "backends",
                     "platforms", "compositions", "ui_flows", "lifecycle_cases", "required_evidence", "cells"},
               set(), "parity-matrix")
    text(obj["description"], "parity-matrix.description")
    engine_ref(obj["engine_ref"], "parity-matrix.engine_ref")
    if obj["scene_catalogue"] != SCENES_PATH:
        raise SchemaError("parity-matrix.scene_catalogue: must be " + SCENES_PATH)
    if obj["status"] not in ("pending-engine", "accepted"):
        raise SchemaError("parity-matrix.status: must be pending-engine or accepted")
    check_status_blockers(obj, "parity-matrix")
    scene_ids = None
    if root is not None:
        scene_ids = {row["id"] for row in load_sibling(root, SCENES_PATH)["scenes"]}
    shipping = _check_backends(obj["backends"])
    sorted_unique(obj["platforms"], "platforms", PLATFORMS, False)
    targets = _check_targets(obj, scene_ids)
    if obj["required_evidence"] != list(REQUIRED_EVIDENCE):
        raise SchemaError("required_evidence: must be exactly %s" % list(REQUIRED_EVIDENCE))
    if not isinstance(obj["cells"], list):
        raise SchemaError("cells: requires a list")
    keys = set()
    for cell in obj["cells"]:
        check_keys(cell, {"backend", "platform", "target", "status", "evidence"}, set(), "cell")
        where = "cell %s/%s/%s" % (cell["backend"], cell["platform"], cell["target"])
        if cell["backend"] not in shipping:
            raise SchemaError("%s: backend is not shipping; no parity evidence can exist" % where)
        if cell["platform"] not in obj["platforms"] or cell["target"] not in targets:
            raise SchemaError("%s: unknown platform or target" % where)
        if cell["status"] != "accepted":
            raise SchemaError("%s.status: a recorded cell is accepted; leave pending cells out" % where)
        check_evidence(cell["evidence"], "accepted", where)
        if cell["evidence"]["backend"] != cell["backend"] or cell["evidence"]["platform"] != cell["platform"]:
            raise SchemaError("%s.evidence: backend and platform must match the cell" % where)
        key = (cell["backend"], cell["platform"], cell["target"])
        if key in keys:
            raise SchemaError("%s: duplicate cell" % where)
        keys.add(key)
    if obj["status"] == "accepted":
        wanted = {(b, p, t) for b in BACKENDS for p in obj["platforms"] for t in targets}
        if keys != wanted:
            raise SchemaError("parity-matrix: accepted requires every backend, platform and target cell")
    return obj


def _runner(expected_path, checker, needs_root):
    def validate(path, obj, ctx):
        try:
            if path != expected_path:
                raise SchemaError("must live at " + expected_path)
            if needs_root:
                checker(obj, ctx.root)
            else:
                checker(obj)
        except (SchemaError, ValueError, KeyError, TypeError, RecursionError) as exc:
            return ["%s: %s" % (path, exc)]
        return []
    return validate


SCHEMAS = {
    SETTINGS_SCHEMA: _runner(SETTINGS_PATH, check_graphics_settings, False),
    SCENES_SCHEMA: _runner(SCENES_PATH, check_scene_acceptance, True),
    PARITY_SCHEMA: _runner(PARITY_PATH, check_parity_matrix, True),
}
