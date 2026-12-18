"""Motion-history fixtures and the gameplay history-reset trigger catalogue.

Two game-owned documents live in content/motion/:

* motion_fixtures.json describes deterministic seven-frame scripts for the
  avatar, wildlife and rigid items. Each fixture names the engine motion
  fixture it extends and lists, per frame, the history resets it expects.
  The validator derives those resets from the scripted state changes and
  requires an exact match, so the expectations cannot drift from the script.
* history_reset_triggers.json maps gameplay events to engine reset reasons
  and names the fixture that exercises each mapping.

The engine contract is docs/motion-history.md with RenderHistory.h and
MotionFixtures.h at the pinned engine revision. The shipping render passes do
not consume that contract yet, so nothing here is qualified on hardware: every
catalogue row stays pending the owner's native capture window with null
native evidence.
"""

import re

from lumlib.engine_inventory import capture_source, load_inventory, parse_author_bytes
from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab

FIXTURES_SCHEMA = "luminumbra.game.motion-fixtures.v1"
TRIGGERS_SCHEMA = "luminumbra.game.history-reset-triggers.v1"
FIXTURES_PATH = "content/motion/motion_fixtures.json"
TRIGGERS_PATH = "content/motion/history_reset_triggers.json"
ITEMS_PATH = "content/items/items.json"

# Pinned from the engine at ENGINE_REVISION: RenderHistory.h HistoryReset order,
# docs/motion-history.md scopes, and MotionFixtures.h kFixtures/kFrameCount/kResetFrame.
ENGINE_REVISION = "c5285042e1b5ee30417a412a2f91ff4a32f1c363"
SET_REASONS = ("first_visibility", "reuse", "mesh_change", "skeleton_change", "teleport")
ALL_REASONS = ("camera_cut", "resize", "render_scale_change", "window_mode_change", "device_reset")
REASONS = SET_REASONS + ALL_REASONS
MOTION_SCENES = ("quads", "run_cycle", "gait", "occluder", "foliage", "water", "particles", "glass")
ENGINE_FIXTURES = MOTION_SCENES + REASONS
FRAME_COUNT = 7
RESET_FRAME = 3

ISSUES = {20: "motion", 21: "transition"}
KINDS = ("avatar", "rigid", "wildlife")
MOTIONS = ("rigid", "skinned")
WINDOW_MODES = ("borderless", "fullscreen", "windowed")
NATIVE_PENDING = "pending-owner-window"
STATE_KEYS = ("subject", "entity", "mesh", "skeleton", "visible", "root_mm", "yaw_mdeg", "pose",
              "camera", "render_size", "output_size", "window_mode", "world", "device_epoch")
REVISION_RE = re.compile(r"[0-9a-f]{40}")
SNAKE_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_FIXTURES = 128
MAX_TRIGGERS = 128
MAX_TEXT = 200
MAX_COORD_MM = 10_000_000
MAX_YAW_MDEG = 720_000


def _fail(where, message):
    raise SchemaError("%s: %s" % (where, message))


def _int(value, low, high, where):
    if type(value) is not int or value < low or value > high:
        _fail(where, "requires an integer in %d..%d" % (low, high))
    return value


def _name(value, where):
    if not is_kebab(value) or len(value) > 64:
        _fail(where, "requires lowercase kebab-case of at most 64 bytes")
    return value


def _enum(value, allowed, where):
    if not isinstance(value, str) or value not in allowed:
        _fail(where, "must be one of " + ", ".join(allowed))
    return value


def _text(value, where):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT or "\n" in value:
        _fail(where, "requires one line of 1..%d characters" % MAX_TEXT)
    return value


def _sorted_ids(rows, where, limit):
    if not isinstance(rows, list) or not rows or len(rows) > limit:
        _fail(where, "requires 1..%d rows" % limit)
    ids = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or "id" not in row:
            _fail("%s[%d]" % (where, index), "requires an object with an id")
        ids.append(_name(row["id"], "%s[%d].id" % (where, index)))
    if len(set(ids)) != len(ids):
        _fail(where, "duplicate id")
    if ids != sorted(ids):
        _fail(where, "must be sorted by id")
    return ids


def _revision(obj, where):
    value = obj["engine_revision"]
    if not isinstance(value, str) or not REVISION_RE.fullmatch(value):
        _fail(where, "engine_revision requires 40 lowercase hex")
    if value != ENGINE_REVISION:
        _fail(where, "engine_revision must match the pinned engine motion contract " + ENGINE_REVISION)


def _reasons(value, where):
    if not isinstance(value, list) or len(value) > len(REASONS):
        _fail(where, "requires a list of engine reset reasons")
    for reason in value:
        _enum(reason, REASONS, where)
    if len(set(value)) != len(value):
        _fail(where, "repeats a reason")
    if value != sorted(value, key=REASONS.index):
        _fail(where, "must follow the engine HistoryReset order")
    return value


# ---------------------------------------------------------------- frame state


def _pair(value, where, low, high):
    if not isinstance(value, list) or len(value) != 2:
        _fail(where, "requires [width, height]")
    return [_int(v, low, high, where) for v in value]


def _check_field(key, value, where):
    if key == "subject":
        check_keys(value, {"kind", "id"}, set(), where)
        _enum(value["kind"], KINDS, where + ".kind")
        if not isinstance(value["id"], str) or not (is_kebab(value["id"]) or SNAKE_RE.fullmatch(value["id"])):
            _fail(where + ".id", "requires a kebab-case or snake_case id")
    elif key in ("entity", "device_epoch"):
        _int(value, 1, 2**31 - 1, where)
    elif key in ("mesh", "camera", "world"):
        _name(value, where)
    elif key == "skeleton":
        if value is not None:
            _name(value, where)
    elif key == "visible":
        if not isinstance(value, bool):
            _fail(where, "requires true or false")
    elif key == "root_mm":
        if not isinstance(value, list) or len(value) != 3:
            _fail(where, "requires [x, y, z] millimetres")
        for v in value:
            _int(v, -MAX_COORD_MM, MAX_COORD_MM, where)
    elif key == "yaw_mdeg":
        _int(value, -MAX_YAW_MDEG, MAX_YAW_MDEG, where)
    elif key == "pose":
        if value is not None:
            check_keys(value, {"clip", "phase_permille"}, set(), where)
            _name(value["clip"], where + ".clip")
            _int(value["phase_permille"], 0, 999, where + ".phase_permille")
    elif key in ("render_size", "output_size"):
        _pair(value, where, 64, 16384)
    elif key == "window_mode":
        _enum(value, WINDOW_MODES, where)


def _check_state(state, motion, ctx_ids, where):
    subject = state["subject"]
    if subject["kind"] == "wildlife" and subject["id"] not in ctx_ids["creatures"]:
        _fail(where + ".subject.id", "wildlife must name a creature in the pinned engine inventory")
    if subject["kind"] == "rigid" and subject["id"] not in ctx_ids["items"]:
        _fail(where + ".subject.id", "rigid subjects must name an item in " + ITEMS_PATH)
    if subject["kind"] == "avatar" and not is_kebab(subject["id"]):
        _fail(where + ".subject.id", "avatar ids require kebab-case")
    skinned = motion == "skinned"
    if skinned != (state["skeleton"] is not None) or skinned != (state["pose"] is not None):
        _fail(where, "skinned motion requires a skeleton and pose; rigid motion forbids both")
    if subject["kind"] == "rigid" and skinned:
        _fail(where, "rigid subjects use rigid motion")
    if any(r > o for r, o in zip(state["render_size"], state["output_size"])):
        _fail(where, "render_size must not exceed output_size")


def derive_resets(previous, current, threshold_mm):
    """Return the engine reset reasons that the change previous -> current requires."""
    found = set()
    if current["visible"] and not previous["visible"]:
        found.add("first_visibility")
    if current["entity"] != previous["entity"]:
        found.add("reuse")
    if current["mesh"] != previous["mesh"]:
        found.add("mesh_change")
    if current["skeleton"] != previous["skeleton"]:
        found.add("skeleton_change")
    moved = sum((a - b) ** 2 for a, b in zip(current["root_mm"], previous["root_mm"]))
    world_changed = current["world"] != previous["world"]
    if moved > threshold_mm ** 2 or world_changed:
        found.add("teleport")
    if current["camera"] != previous["camera"] or world_changed:
        found.add("camera_cut")
    if current["output_size"] != previous["output_size"]:
        found.add("resize")
    elif current["render_size"] != previous["render_size"]:
        found.add("render_scale_change")
    if current["window_mode"] != previous["window_mode"]:
        found.add("window_mode_change")
    if current["device_epoch"] != previous["device_epoch"]:
        found.add("device_reset")
    return [reason for reason in REASONS if reason in found]


def expand_fixture(fixture):
    """Return the seven full frame states: each frame overlays its delta on the previous state."""
    state = dict(fixture["base"])
    frames = []
    for delta in fixture["frames"]:
        state = dict(state)
        state.update(delta)
        frames.append(state)
    return frames


def _check_fixture(fixture, threshold_mm, ids, where):
    check_keys(fixture, {"id", "issue", "motion", "engine_reference", "base", "frames", "resets",
                         "expect_gameplay_hash_change"}, set(), where)
    issue = fixture["issue"]
    if type(issue) is not int or issue not in ISSUES:
        _fail(where + ".issue", "must be 20 (motion) or 21 (transition)")
    motion = _enum(fixture["motion"], MOTIONS, where + ".motion")
    reference = _enum(fixture["engine_reference"], ENGINE_FIXTURES, where + ".engine_reference")
    if fixture["expect_gameplay_hash_change"] is not False:
        _fail(where + ".expect_gameplay_hash_change", "must be false; history never changes gameplay state")
    base = fixture["base"]
    check_keys(base, set(STATE_KEYS), set(), where + ".base")
    for key in STATE_KEYS:
        _check_field(key, base[key], "%s.base.%s" % (where, key))
    _check_state(base, motion, ids, where + ".base")
    frames = fixture["frames"]
    resets = fixture["resets"]
    if not isinstance(frames, list) or len(frames) != FRAME_COUNT:
        _fail(where + ".frames", "requires exactly %d frames" % FRAME_COUNT)
    if not isinstance(resets, list) or len(resets) != FRAME_COUNT:
        _fail(where + ".resets", "requires exactly %d reset lists" % FRAME_COUNT)
    for index, delta in enumerate(frames):
        check_keys(delta, set(), set(STATE_KEYS), "%s.frames[%d]" % (where, index))
        for key, value in delta.items():
            _check_field(key, value, "%s.frames[%d].%s" % (where, index, key))
    previous = base
    moving = False
    for index, state in enumerate(expand_fixture(fixture)):
        frame_where = "%s.frames[%d]" % (where, index)
        _check_state(state, motion, ids, frame_where)
        authored = _reasons(resets[index], "%s.resets[%d]" % (where, index))
        derived = derive_resets(previous, state, threshold_mm)
        if authored != derived:
            _fail(frame_where, "authored resets %s do not match the scripted change %s" % (authored, derived))
        if state["root_mm"] != previous["root_mm"] or state["yaw_mdeg"] != previous["yaw_mdeg"] \
                or state["pose"] != previous["pose"]:
            moving = True
        previous = state
    reset_frames = [index for index, row in enumerate(resets) if row]
    if ISSUES[issue] == "motion":
        if reset_frames:
            _fail(where, "motion fixtures must keep history continuous (no resets)")
        if reference not in MOTION_SCENES:
            _fail(where + ".engine_reference", "motion fixtures extend a non-reset engine scene")
        if not moving:
            _fail(where, "motion fixtures must move the root, yaw or pose")
    else:
        if reset_frames != [RESET_FRAME]:
            _fail(where, "transition fixtures reset at frame %d only" % RESET_FRAME)
        if reference not in resets[RESET_FRAME]:
            _fail(where + ".engine_reference", "must be one of the fixture's reset reasons")
    return [reason for row in resets for reason in row]


def _reference_ids(root):
    inventory = load_inventory(root)
    creatures = {row["name"] for row in inventory["creatures"]}
    items = set()
    try:
        catalogue = parse_author_bytes(capture_source(root, ITEMS_PATH), ITEMS_PATH)
        items = {row["id"] for row in catalogue.get("items", []) if isinstance(row, dict)}
    except (SchemaError, OSError, ValueError):
        items = set()
    return {"creatures": creatures, "items": items}


def check_fixtures(obj, ids):
    """Validate the fixture document and return {fixture id: sorted reset reasons it exercises}."""
    check_schema_id(obj, FIXTURES_SCHEMA, "fixtures")
    check_keys(obj, {"schema", "engine_revision", "frame_count", "teleport_threshold_mm", "fixtures"},
               set(), "fixtures")
    _revision(obj, "fixtures")
    if obj["frame_count"] != FRAME_COUNT or type(obj["frame_count"]) is not int:
        _fail("fixtures.frame_count", "must equal the engine kFrameCount %d" % FRAME_COUNT)
    threshold = _int(obj["teleport_threshold_mm"], 100, 100_000, "fixtures.teleport_threshold_mm")
    _sorted_ids(obj["fixtures"], "fixtures.fixtures", MAX_FIXTURES)
    exercised = {}
    issues = set()
    for index, fixture in enumerate(obj["fixtures"]):
        where = "fixtures.fixtures[%d]" % index
        if isinstance(fixture, dict) and "id" in fixture:
            where = "fixtures." + fixture["id"]
        reasons = _check_fixture(fixture, threshold, ids, where)
        exercised[fixture["id"]] = [r for r in REASONS if r in reasons]
        issues.add(fixture["issue"])
    missing = [r for r in REASONS if not any(r in v for v in exercised.values())]
    if missing:
        _fail("fixtures", "no fixture exercises " + ", ".join(missing))
    kinds = {fixture["base"]["subject"]["kind"] for fixture in obj["fixtures"] if fixture["issue"] == 20}
    if set(KINDS) - kinds:
        _fail("fixtures", "motion fixtures must cover avatar, rigid and wildlife subjects")
    if issues != set(ISSUES):
        _fail("fixtures", "requires motion (20) and transition (21) fixtures")
    return exercised


def check_triggers(obj, exercised, *, allow_pending=True, release=False):
    check_schema_id(obj, TRIGGERS_SCHEMA, "triggers")
    check_keys(obj, {"schema", "engine_revision", "triggers"}, set(), "triggers")
    _revision(obj, "triggers")
    _sorted_ids(obj["triggers"], "triggers.triggers", MAX_TRIGGERS)
    covered = set()
    for row in obj["triggers"]:
        where = "triggers." + row["id"]
        check_keys(row, {"id", "gameplay_trigger", "reasons", "scope", "fixture", "engine_gap",
                         "native_status", "native_evidence"}, set(), where)
        _text(row["gameplay_trigger"], where + ".gameplay_trigger")
        reasons = _reasons(row["reasons"], where + ".reasons")
        if not reasons:
            _fail(where + ".reasons", "requires at least one reason")
        scope = "all" if any(r in ALL_REASONS for r in reasons) else "set"
        if row["scope"] != scope:
            _fail(where + ".scope", "must be '%s' for these reasons" % scope)
        fixture = row["fixture"]
        if fixture not in exercised:
            _fail(where + ".fixture", "must name a fixture in " + FIXTURES_PATH)
        if exercised[fixture] != reasons:
            _fail(where + ".fixture", "fixture exercises %s, not %s" % (exercised[fixture], reasons))
        if row["engine_gap"] is not None:
            _text(row["engine_gap"], where + ".engine_gap")
        if row["native_status"] != NATIVE_PENDING:
            _fail(where + ".native_status", "v1 has no accepted state; must be " + NATIVE_PENDING)
        if row["native_evidence"] is not None:
            _fail(where + ".native_evidence", "must be null until the owner records native captures")
        if release or not allow_pending:
            _fail(where, "is pending the owner's native capture window")
        covered.update(reasons)
    missing = [r for r in REASONS if r not in covered]
    if missing:
        _fail("triggers", "no gameplay trigger maps to " + ", ".join(missing))


def _camel_to_snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def verify_engine_contract(engine_root):
    """Check the pinned reasons, fixture names and frame constants against an engine checkout."""
    import os

    def read(rel):
        with open(os.path.join(engine_root, rel), encoding="utf-8") as handle:
            return handle.read()

    history = read("src/luminumbra_client/rendering/RenderHistory.h")
    match = re.search(r"enum class HistoryReset\s*\{([^}]*)\}", history)
    if match is None:
        _fail("engine", "RenderHistory.h has no HistoryReset enum")
    reasons = tuple(_camel_to_snake(n.strip()) for n in match.group(1).split(",") if n.strip())
    if reasons != REASONS:
        _fail("engine", "HistoryReset order %s differs from the pinned %s" % (reasons, REASONS))
    fixtures_h = read("src/luminumbra_client/rendering/MotionFixtures.h")
    names = tuple(re.findall(r'Fixture\{"([a-z_]+)"', fixtures_h))
    if names != ENGINE_FIXTURES:
        _fail("engine", "MotionFixtures.h fixtures %s differ from the pinned %s" % (names, ENGINE_FIXTURES))
    for constant, expected in (("kFrameCount", FRAME_COUNT), ("kResetFrame", RESET_FRAME)):
        found = re.search(r"%s\s*=\s*(\d+)" % constant, fixtures_h)
        if found is None or int(found.group(1)) != expected:
            _fail("engine", "MotionFixtures.h %s is not %d" % (constant, expected))


def _load(root, path):
    return parse_author_bytes(capture_source(root, path), path)


def _registered(path, obj, ctx, expected, checker):
    try:
        if path != expected:
            raise SchemaError("must live at " + expected)
        if ctx.raw is not None:
            parse_author_bytes(ctx.raw, path)
        checker(obj, ctx)
    except (SchemaError, OSError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


def validate_fixtures(path, obj, ctx):
    return _registered(path, obj, ctx, FIXTURES_PATH,
                       lambda o, c: check_fixtures(o, _reference_ids(c.root)))


def _triggers(obj, ctx):
    try:
        exercised = check_fixtures(_load(ctx.root, FIXTURES_PATH), _reference_ids(ctx.root))
    except SchemaError as exc:
        raise SchemaError("cannot check triggers until %s validates (%s)" % (FIXTURES_PATH, exc)) from None
    check_triggers(obj, exercised, allow_pending=ctx.allow_pending, release=ctx.release)


def validate_triggers(path, obj, ctx):
    return _registered(path, obj, ctx, TRIGGERS_PATH, _triggers)


SCHEMAS = {
    FIXTURES_SCHEMA: validate_fixtures,
    TRIGGERS_SCHEMA: validate_triggers,
}
