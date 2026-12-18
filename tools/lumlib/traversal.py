"""Reader and writer for the luminumbra.traversal.v1 and v2 text formats.

The engine parser is whitespace-token based. This module is stricter: it
accepts only the canonical layout (one record per line, LF newlines, no
blank lines, a single final LF) and only plain decimal number tokens.

v1 is a speed-driven camera polyline. v2 (the engine scripted workload
grammar) adds a workload kind, keyed camera ticks, scripted actions and an
optional commit_and_bake checkpoint; the rules here mirror the engine reader.
"""

import math
import re
from dataclasses import dataclass
from typing import Optional

HEADER = "luminumbra.traversal.v1"
HEADER_V2 = "luminumbra.traversal.v2"
MAX_BYTES = 1048576
MIN_POINTS = 2
MAX_POINTS = 1024
REQUIRED_TICK_RATE = 30
# The workload.v1 source schema always emits revision 6 (the legacy preset set).
REQUIRED_PRESET_REVISION = 6
# The engine reader accepts preset revisions 6 through 9; new worlds use 9.
MIN_PRESET_REVISION = 6
MAX_PRESET_REVISION = 9
CURRENT_PRESET_REVISION = 9
MAX_EXPECTED_TICKS = 18000
MAX_SEED = 4294967295
MAX_COORDINATE = 32000.0
MAX_PITCH = 90.0
TICK_TOLERANCE = 1e-9
LENGTH_TOLERANCE = 1e-9

# v2 scripted workloads.
SCRIPTED_KINDS = ("cave", "edit", "region_crossing", "save_load", "menu_entry")
EDIT_ACTIONS = ("dig", "fill")
SAVE_LOAD_ACTIONS = ("save", "reload")
MENU_ENTRY_ACTIONS = ("menu_open", "settings_open", "settings_close", "menu_close", "main_menu", "enter_world")
ACTION_NAMES = EDIT_ACTIONS + SAVE_LOAD_ACTIONS + MENU_ENTRY_ACTIONS
MAX_ACTIONS = 64
MAX_EDIT_RADIUS = 16.0
CHECKPOINT = "commit_and_bake"

_NUM_RE = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?")
_INT_RE = re.compile(r"-?[0-9]+")
_IDENTITY_RE = re.compile(r"[0-9a-f]{16}")
_CONTENT_RE = re.compile(r"[0-9]{1,20}")
_PRESET_RE = re.compile(r"[a-z0-9_-]+")
_TICK_RE = re.compile(r"0|[1-9][0-9]*")

# Header keys after the format line, in the required order.
_HEADER_KEYS = (
    "duration_seconds",
    "tick_rate",
    "speed_mps",
    "seed",
    "preset",
    "preset_revision",
    "preset_identity",
    "content_identity",
    "expected_ticks",
    "cold_cache",
    "points",
)


class TraversalError(ValueError):
    """Raised when traversal text or a Traversal value is invalid."""


@dataclass(frozen=True)
class Traversal:
    duration: str
    tick_rate: int
    speed: str
    seed: int
    preset: str
    preset_revision: int
    preset_identity: str
    content_identity: str
    expected_ticks: int
    points: tuple


@dataclass(frozen=True)
class ScriptedTraversal:
    """A luminumbra.traversal.v2 script.

    points are (tick, x, y, z, yaw, pitch) with an int tick and number tokens;
    actions are (tick, name, x, y, z, radius) with an int tick, a name and number
    tokens; commit_and_bake is None or the checkpoint tick.
    """

    workload: str
    duration: str
    tick_rate: int
    speed: str
    seed: int
    preset: str
    preset_revision: int
    preset_identity: str
    content_identity: str
    expected_ticks: int
    points: tuple
    actions: tuple
    commit_and_bake: Optional[int]


def _is_num(token) -> bool:
    return isinstance(token, str) and _NUM_RE.fullmatch(token) is not None


def _as_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise TraversalError("non-finite number token '%s'" % token)
    return value


def _distance(a, b) -> float:
    total = 0.0
    for axis in range(3):
        delta = float(a[axis]) - float(b[axis])
        total += delta * delta
    return math.sqrt(total)


def path_length(t: Traversal) -> float:
    """Return the total Euclidean length of the position polyline."""
    total = 0.0
    for previous, current in zip(t.points, t.points[1:]):
        total += _distance(previous[:3], current[:3])
    return total


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_header(t) -> float:
    """Check the shared header fields of a v1 or v2 value; return duration_seconds."""
    if t.tick_rate != REQUIRED_TICK_RATE:
        raise TraversalError("tick_rate must be %d" % REQUIRED_TICK_RATE)
    if not _is_int(t.preset_revision) or not MIN_PRESET_REVISION <= t.preset_revision <= MAX_PRESET_REVISION:
        raise TraversalError("preset_revision must be in [%d, %d]" % (MIN_PRESET_REVISION, MAX_PRESET_REVISION))
    if not isinstance(t.preset_identity, str) or _IDENTITY_RE.fullmatch(t.preset_identity) is None:
        raise TraversalError("preset_identity must be 16 lowercase hex digits")
    if not isinstance(t.content_identity, str) or _CONTENT_RE.fullmatch(t.content_identity) is None:
        raise TraversalError("content_identity must be 1 to 20 decimal digits")
    if not isinstance(t.seed, int) or isinstance(t.seed, bool) or not 0 <= t.seed <= MAX_SEED:
        raise TraversalError("seed must be an integer in [0, 4294967295]")
    if not isinstance(t.expected_ticks, int) or isinstance(t.expected_ticks, bool):
        raise TraversalError("expected_ticks must be an integer")
    if not 1 <= t.expected_ticks <= MAX_EXPECTED_TICKS:
        raise TraversalError("expected_ticks must be in [1, 18000]")
    if not isinstance(t.preset, str) or _PRESET_RE.fullmatch(t.preset) is None:
        raise TraversalError("preset must be non-empty and use only [a-z0-9_-]")
    if not _is_num(t.duration):
        raise TraversalError("duration_seconds must be a plain decimal number")
    if not _is_num(t.speed):
        raise TraversalError("speed_mps must be a plain decimal number")
    duration = _as_float(t.duration)
    speed = _as_float(t.speed)
    if duration <= 0.0:
        raise TraversalError("duration_seconds must be greater than 0")
    if speed <= 0.0:
        raise TraversalError("speed_mps must be greater than 0")
    if abs(duration * t.tick_rate - t.expected_ticks) > TICK_TOLERANCE:
        raise TraversalError("expected_ticks does not match duration_seconds * tick_rate")
    if not isinstance(t.points, tuple):
        raise TraversalError("points must be a tuple")
    if not MIN_POINTS <= len(t.points) <= MAX_POINTS:
        raise TraversalError("points count must be in [2, 1024]")
    return duration


def _check_pose(index: int, pose) -> None:
    """Check the five number tokens x y z yaw pitch of point INDEX."""
    if not all(_is_num(token) for token in pose):
        raise TraversalError("point %d has a non-plain number token" % index)
    values = [_as_float(token) for token in pose]
    if any(abs(value) > MAX_COORDINATE for value in values[:3]):
        raise TraversalError("point %d coordinate exceeds 32000" % index)
    if abs(values[4]) >= MAX_PITCH:
        raise TraversalError("point %d pitch must satisfy abs(pitch) < 90" % index)


def validate(t: Traversal) -> None:
    """Raise TraversalError unless ``t`` satisfies every engine and policy rule."""
    duration = _validate_header(t)
    for index, point in enumerate(t.points):
        if not isinstance(point, tuple) or len(point) != 5:
            raise TraversalError("point %d must have 5 fields" % index)
        _check_pose(index, point)

    for index, (previous, current) in enumerate(zip(t.points, t.points[1:])):
        if _distance(previous[:3], current[:3]) <= 0.0:
            raise TraversalError("segment %d has zero length" % (index + 1))

    if path_length(t) + LENGTH_TOLERANCE < duration * _as_float(t.speed):
        raise TraversalError("path length is shorter than duration_seconds * speed_mps")


def _split_lines(text) -> list:
    """Apply the canonical layout rules and return the lines without the final LF."""
    if not isinstance(text, str):
        raise TraversalError("text must be a str")
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError:
        raise TraversalError("text is not valid UTF-8") from None
    if len(encoded) > MAX_BYTES:
        raise TraversalError("file exceeds 1 MiB")
    if text.startswith("\ufeff"):
        raise TraversalError("byte order mark is not allowed")
    if "\r" in text:
        raise TraversalError("CR is not allowed; use LF newlines")
    if not text.endswith("\n"):
        raise TraversalError("missing final LF")
    lines = text[:-1].split("\n")
    if any(line == "" for line in lines):
        raise TraversalError("blank lines are not allowed")
    return lines


def _read_header(lines: list, start: int) -> dict:
    """Read the header keys beginning at line index START; return the raw values."""
    if len(lines) < start + len(_HEADER_KEYS):
        raise TraversalError("missing header fields")
    values = {}
    for offset, key in enumerate(_HEADER_KEYS):
        parts = lines[start + offset].split(" ")
        if len(parts) != 2 or parts[0] != key:
            raise TraversalError("line %d must be '%s <value>'" % (start + offset + 1, key))
        values[key] = parts[1]

    if values["cold_cache"] != "true":
        raise TraversalError("cold_cache must be true")
    for key in ("tick_rate", "seed", "preset_revision", "expected_ticks", "points"):
        if _INT_RE.fullmatch(values[key]) is None:
            raise TraversalError("%s must be an integer token" % key)
    if not _is_num(values["duration_seconds"]):
        raise TraversalError("duration_seconds must be a plain decimal number")
    if not _is_num(values["speed_mps"]):
        raise TraversalError("speed_mps must be a plain decimal number")
    return values


def _header_fields(values: dict) -> dict:
    return {
        "duration": values["duration_seconds"],
        "tick_rate": int(values["tick_rate"]),
        "speed": values["speed_mps"],
        "seed": int(values["seed"]),
        "preset": values["preset"],
        "preset_revision": int(values["preset_revision"]),
        "preset_identity": values["preset_identity"],
        "content_identity": values["content_identity"],
        "expected_ticks": int(values["expected_ticks"]),
    }


def parse(text: str) -> Traversal:
    """Parse canonical luminumbra.traversal.v1 text and validate the result."""
    lines = _split_lines(text)
    if len(lines) < 1 + len(_HEADER_KEYS):
        raise TraversalError("missing header fields")
    if lines[0] != HEADER:
        raise TraversalError("first line must be '%s'" % HEADER)
    values = _read_header(lines, 1)

    point_count = int(values["points"])
    point_lines = lines[1 + len(_HEADER_KEYS):]
    if len(point_lines) != point_count:
        raise TraversalError("points count does not match the number of point lines")
    points = []
    for line in point_lines:
        parts = line.split(" ")
        if len(parts) != 6 or parts[0] != "point":
            raise TraversalError("expected 'point X Y Z yaw pitch' line")
        for token in parts[1:]:
            if not _is_num(token):
                raise TraversalError("point has a non-plain number token")
        points.append(tuple(parts[1:]))

    traversal = Traversal(points=tuple(points), **_header_fields(values))
    validate(traversal)
    return traversal


def _tick_token(token: str, what: str) -> int:
    if _TICK_RE.fullmatch(token) is None:
        raise TraversalError("%s tick must be a non-negative integer token" % what)
    return int(token)


def parse_scripted(text: str) -> ScriptedTraversal:
    """Parse canonical luminumbra.traversal.v2 text and validate the result."""
    lines = _split_lines(text)
    if lines[0] != HEADER_V2:
        raise TraversalError("first line must be '%s'" % HEADER_V2)
    if len(lines) < 2:
        raise TraversalError("missing workload line")
    parts = lines[1].split(" ")
    if len(parts) != 2 or parts[0] != "workload":
        raise TraversalError("line 2 must be 'workload <kind>'")
    workload = parts[1]
    values = _read_header(lines, 2)
    cursor = 2 + len(_HEADER_KEYS)

    point_count = int(values["points"])
    if not MIN_POINTS <= point_count <= MAX_POINTS:
        raise TraversalError("points count must be in [2, 1024]")
    if len(lines) < cursor + point_count:
        raise TraversalError("points count does not match the number of point lines")
    points = []
    for line in lines[cursor:cursor + point_count]:
        parts = line.split(" ")
        if len(parts) != 7 or parts[0] != "point":
            raise TraversalError("expected 'point TICK X Y Z yaw pitch' line")
        tick = _tick_token(parts[1], "point")
        for token in parts[2:]:
            if not _is_num(token):
                raise TraversalError("point has a non-plain number token")
        points.append((tick,) + tuple(parts[2:]))
    cursor += point_count

    if cursor >= len(lines):
        raise TraversalError("missing 'actions N' line")
    parts = lines[cursor].split(" ")
    if len(parts) != 2 or parts[0] != "actions" or _TICK_RE.fullmatch(parts[1]) is None:
        raise TraversalError("expected 'actions N' line")
    action_count = int(parts[1])
    if action_count > MAX_ACTIONS:
        raise TraversalError("actions count must be in [0, 64]")
    cursor += 1
    if len(lines) < cursor + action_count:
        raise TraversalError("actions count does not match the number of action lines")
    actions = []
    for line in lines[cursor:cursor + action_count]:
        parts = line.split(" ")
        if len(parts) != 7 or parts[0] != "action":
            raise TraversalError("expected 'action TICK NAME X Y Z radius' line")
        tick = _tick_token(parts[1], "action")
        for token in parts[3:]:
            if not _is_num(token):
                raise TraversalError("action has a non-plain number token")
        actions.append((tick, parts[2]) + tuple(parts[3:]))
    cursor += action_count

    checkpoint = None
    rest = lines[cursor:]
    if len(rest) > 1:
        raise TraversalError("unexpected lines after the checkpoint")
    if rest:
        parts = rest[0].split(" ")
        if len(parts) != 2 or parts[0] != CHECKPOINT:
            raise TraversalError("trailing line must be '%s TICK'" % CHECKPOINT)
        checkpoint = _tick_token(parts[1], CHECKPOINT)

    script = ScriptedTraversal(
        workload=workload,
        points=tuple(points),
        actions=tuple(actions),
        commit_and_bake=checkpoint,
        **_header_fields(values),
    )
    validate_scripted(script)
    return script


def parse_any(text: str):
    """Parse v1 or v2 text, choosing the reader from the first line."""
    if isinstance(text, str) and text.startswith(HEADER_V2 + "\n"):
        return parse_scripted(text)
    return parse(text)


def _action_names_match(workload: str, actions: tuple) -> bool:
    names = tuple(action[1] for action in actions)
    if workload == "cave":
        return bool(names) and actions[0][0] == 0 and all(name == "dig" for name in names)
    if workload == "edit":
        return bool(names) and all(name in EDIT_ACTIONS for name in names)
    if workload == "region_crossing":
        return not names
    if workload == "save_load":
        return names == SAVE_LOAD_ACTIONS
    return names == MENU_ENTRY_ACTIONS


def validate_scripted(t: ScriptedTraversal) -> None:
    """Raise TraversalError unless the v2 script satisfies every engine reader rule."""
    if t.workload not in SCRIPTED_KINDS:
        raise TraversalError("workload must be one of %s" % ", ".join(SCRIPTED_KINDS))
    _validate_header(t)

    previous_tick = -1
    for index, point in enumerate(t.points):
        if not isinstance(point, tuple) or len(point) != 6:
            raise TraversalError("point %d must have 6 fields" % index)
        tick = point[0]
        if not _is_int(tick) or not 0 <= tick <= t.expected_ticks:
            raise TraversalError("point %d tick must be in [0, expected_ticks]" % index)
        if index == 0 and tick != 0:
            raise TraversalError("the first camera key must be at tick 0")
        if index > 0 and tick <= previous_tick:
            raise TraversalError("point %d tick must be greater than the previous key" % index)
        previous_tick = tick
        _check_pose(index, point[1:])
    if previous_tick != t.expected_ticks:
        raise TraversalError("the last camera key must be at expected_ticks")

    if not isinstance(t.actions, tuple) or len(t.actions) > MAX_ACTIONS:
        raise TraversalError("actions must be a tuple of at most 64 entries")
    last_tick = 0
    for index, action in enumerate(t.actions):
        if not isinstance(action, tuple) or len(action) != 6:
            raise TraversalError("action %d must have 6 fields" % index)
        tick, name = action[0], action[1]
        if not _is_int(tick) or not 0 <= tick < t.expected_ticks:
            raise TraversalError("action %d tick must be in [0, expected_ticks)" % index)
        if tick < last_tick:
            raise TraversalError("action %d tick must not decrease" % index)
        if index > 0 and tick != 0 and tick <= last_tick:
            raise TraversalError("action %d tick must be distinct from the previous action" % index)
        last_tick = tick
        if name not in ACTION_NAMES:
            raise TraversalError("action %d name '%s' is unknown" % (index, name))
        if not all(_is_num(token) for token in action[2:]):
            raise TraversalError("action %d has a non-plain number token" % index)
        position = [_as_float(token) for token in action[2:5]]
        radius = _as_float(action[5])
        if any(abs(value) > MAX_COORDINATE for value in position):
            raise TraversalError("action %d coordinate exceeds 32000" % index)
        if name in EDIT_ACTIONS:
            if not 0.0 < radius <= MAX_EDIT_RADIUS:
                raise TraversalError("action %d radius must be in (0, 16]" % index)
        elif radius != 0.0 or any(value != 0.0 for value in position):
            raise TraversalError("action %d '%s' needs a zero position and radius" % (index, name))
        if tick == 0 and (t.workload != "cave" or name != "dig"):
            raise TraversalError("only cave preparation digs run at tick 0")
    if not _action_names_match(t.workload, t.actions):
        raise TraversalError("actions do not match workload '%s'" % t.workload)

    checkpoint = t.commit_and_bake
    if checkpoint is not None:
        if t.workload not in ("cave", "edit"):
            raise TraversalError("%s is only allowed for cave and edit workloads" % CHECKPOINT)
        if not _is_int(checkpoint):
            raise TraversalError("%s must be an integer tick" % CHECKPOINT)
        if last_tick <= 0 or not last_tick < checkpoint <= t.expected_ticks:
            raise TraversalError("%s must follow the last action tick and be at most expected_ticks" % CHECKPOINT)
    elif t.workload == "cave" and last_tick != 0:
        raise TraversalError("a cave script with a measured dig needs %s" % CHECKPOINT)


def _header_lines(t) -> list:
    return [
        "duration_seconds %s" % t.duration,
        "tick_rate %d" % t.tick_rate,
        "speed_mps %s" % t.speed,
        "seed %d" % t.seed,
        "preset %s" % t.preset,
        "preset_revision %d" % t.preset_revision,
        "preset_identity %s" % t.preset_identity,
        "content_identity %s" % t.content_identity,
        "expected_ticks %d" % t.expected_ticks,
        "cold_cache true",
        "points %d" % len(t.points),
    ]


def _finish(lines: list) -> str:
    text = "\n".join(lines) + "\n"
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise TraversalError("traversal exceeds 1 MiB")
    return text


def emit(t: Traversal) -> str:
    """Return the canonical v1 traversal text for a validated Traversal."""
    validate(t)
    lines = [HEADER] + _header_lines(t)
    for point in t.points:
        lines.append("point %s" % " ".join(point))
    return _finish(lines)


def emit_scripted(t: ScriptedTraversal) -> str:
    """Return the canonical v2 traversal text for a validated ScriptedTraversal."""
    validate_scripted(t)
    lines = [HEADER_V2, "workload %s" % t.workload] + _header_lines(t)
    for point in t.points:
        lines.append("point %d %s" % (point[0], " ".join(point[1:])))
    lines.append("actions %d" % len(t.actions))
    for action in t.actions:
        lines.append("action %d %s %s" % (action[0], action[1], " ".join(action[2:])))
    if t.commit_and_bake is not None:
        lines.append("%s %d" % (CHECKPOINT, t.commit_and_bake))
    return _finish(lines)
