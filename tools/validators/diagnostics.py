"""Game commands, developer widgets, inspectors and capture context.

The manifest declares what the game registers with the engine's typed command
registry, developer widget registry and inspector registry, plus the game fields
it contributes to local capture bundles. Limits mirror the engine registries so a
manifest that validates here cannot be refused for size or syntax at
registration. It is pending until the engine accepts these registrations, with
teardown, from a separately built game.
"""

import re
from decimal import Decimal

from lumlib.engine_surfaces import (check_mirrors, check_status, check_text,
                                    check_unique_list)
from lumlib.schema import SchemaError, check_keys, check_schema_id

DIAGNOSTICS_SCHEMA = "luminumbra.game.diagnostics.v1"
DIAGNOSTICS_PATH = "content/diagnostics/diagnostics.json"

# Commands::Registry limits.
MAX_COMMANDS = 256
MAX_ARGUMENTS = 16
MAX_CHOICES = 64
MAX_NAME = 128
MAX_INPUT = 4096
# InspectorRegistry limits; the engine's own panels share the panel limit.
MAX_PANELS = 8
MAX_METRICS = 8
MAX_INSPECTOR_TEXT = 80
MAX_WIDGETS = 64
MAX_CAPTURE_FIELDS = 32

NAME_CHAR_RE = re.compile(r"[A-Za-z0-9._-]+")
DOTTED_ID_RE = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)+")
# Namespaces the game owns. Engine command roots stay reserved.
GAME_NAMESPACES = ("codex", "creature", "farm", "game", "objective", "photo", "preset")
ENGINE_COMMAND_ROOTS = ("bind", "bindings", "console", "help", "log", "perf", "render",
                        "settings", "shader", "time", "unbind", "widget", "widgets")
# Widget ids the engine registered for the game before extraction. Keeping them
# preserves saved visibility and binding preferences.
LEGACY_WIDGET_IDS = ("world.creature_labels",)
ARGUMENT_TYPES = ("bool", "enum", "float", "string")
AUTHORITIES = ("authoritative", "local")
ENTRY_POINTS = ("console", "headless", "panel", "shortcut")
PRESENTATIONS = ("action_only", "console_panel", "passive_overlay")
PRIVACY = ("private_world", "public")


def _valid_command_name(name, namespaced):
    """Commands::Registry ValidName."""
    return (isinstance(name, str) and 0 < len(name) <= MAX_NAME and NAME_CHAR_RE.fullmatch(name) is not None
            and not name.startswith(".") and not name.endswith(".") and ".." not in name
            and (not namespaced or "." in name))


def _number(value):
    return (type(value) is int or isinstance(value, Decimal)) and not isinstance(value, bool)


def _check_argument(argument, where, budget):
    check_keys(argument, {"name", "type"}, {"optional", "choices", "minimum", "maximum"}, where)
    name = argument["name"]
    if not _valid_command_name(name, False):
        raise SchemaError("%s.name: invalid argument name" % where)
    kind = argument["type"]
    if kind not in ARGUMENT_TYPES:
        raise SchemaError("%s.type: must be one of %s" % (where, ", ".join(ARGUMENT_TYPES)))
    optional = argument.get("optional", False)
    if type(optional) is not bool:
        raise SchemaError("%s.optional: requires a boolean" % where)
    budget += len(name.encode("utf-8"))
    has_range = "minimum" in argument or "maximum" in argument
    if kind == "float":
        if "choices" in argument or set(("minimum", "maximum")) - set(argument):
            raise SchemaError("%s: a float argument has minimum and maximum and no choices" % where)
        low, high = argument["minimum"], argument["maximum"]
        if not _number(low) or not _number(high) or low > high:
            raise SchemaError("%s: requires finite minimum <= maximum" % where)
    elif has_range:
        raise SchemaError("%s: only float arguments take minimum and maximum" % where)
    if kind == "enum":
        choices = argument.get("choices")
        check_unique_list(choices, where + ".choices", MAX_CHOICES, allow_empty=False)
        for choice in choices:
            check_text(choice, where + ".choices", MAX_INPUT)
            if " " in choice or '"' in choice:
                raise SchemaError("%s.choices: '%s' cannot be typed as one console argument" % (where, choice))
            budget += len(choice.encode("utf-8"))
    elif "choices" in argument:
        raise SchemaError("%s: only enum arguments take choices" % where)
    return optional, budget


def _check_command(command, index):
    where = "commands[%d]" % index
    check_keys(command, {"name", "description", "authority", "entry_points", "arguments"}, set(), where)
    name = command["name"]
    if not _valid_command_name(name, True):
        raise SchemaError("%s.name: requires a namespaced command name" % where)
    where = "command '%s'" % name
    root = name.split(".", 1)[0]
    if root in ENGINE_COMMAND_ROOTS:
        raise SchemaError("%s.name: '%s' is an engine command root" % (where, root))
    if root not in GAME_NAMESPACES:
        raise SchemaError("%s.name: namespace must be one of %s" % (where, ", ".join(GAME_NAMESPACES)))
    check_text(command["description"], where + ".description", MAX_INPUT)
    if command["authority"] not in AUTHORITIES:
        raise SchemaError("%s.authority: must be 'local' or 'authoritative'" % where)
    entries = command["entry_points"]
    check_unique_list(entries, where + ".entry_points", len(ENTRY_POINTS), allow_empty=False)
    for entry in entries:
        if entry not in ENTRY_POINTS:
            raise SchemaError("%s.entry_points: unknown entry point '%s'" % (where, entry))
    arguments = command["arguments"]
    if not isinstance(arguments, list) or len(arguments) > MAX_ARGUMENTS:
        raise SchemaError("%s.arguments: at most %d arguments" % (where, MAX_ARGUMENTS))
    budget = len(name.encode("utf-8")) + len(command["description"].encode("utf-8"))
    seen_optional, names = False, set()
    for position, argument in enumerate(arguments):
        optional, budget = _check_argument(argument, "%s.arguments[%d]" % (where, position), budget)
        if seen_optional and not optional:
            raise SchemaError("%s.arguments: required arguments cannot follow optional ones" % where)
        seen_optional |= optional
        if argument["name"] in names:
            raise SchemaError("%s.arguments: duplicate argument '%s'" % (where, argument["name"]))
        names.add(argument["name"])
    if budget > MAX_INPUT:
        raise SchemaError("%s: name, description, argument names and choices exceed %d bytes" % (where, MAX_INPUT))
    return name


def _check_game_id(value, where):
    if not isinstance(value, str) or len(value) > MAX_NAME or DOTTED_ID_RE.fullmatch(value) is None:
        raise SchemaError("%s: requires a dotted lowercase id" % where)
    if value.split(".", 1)[0] not in GAME_NAMESPACES and value not in LEGACY_WIDGET_IDS:
        raise SchemaError("%s: '%s' is outside the game namespaces" % (where, value))


def _check_widget(widget, index):
    where = "widgets[%d]" % index
    check_keys(widget, {"id", "title", "category", "description", "presentation", "default_visible"},
               set(), where)
    _check_game_id(widget["id"], where + ".id")
    where = "widget '%s'" % widget["id"]
    for field in ("title", "category", "description"):
        check_text(widget[field], "%s.%s" % (where, field), MAX_INPUT)
    if widget["presentation"] not in PRESENTATIONS:
        raise SchemaError("%s.presentation: must be one of %s" % (where, ", ".join(PRESENTATIONS)))
    if type(widget["default_visible"]) is not bool:
        raise SchemaError("%s.default_visible: requires a boolean" % where)
    if widget["presentation"] == "action_only" and widget["default_visible"]:
        raise SchemaError("%s.default_visible: an action-only widget has no panel to show" % where)
    return widget["id"]


def _check_inspector(panel, index):
    where = "inspectors[%d]" % index
    check_keys(panel, {"id", "title", "metrics"}, set(), where)
    _check_game_id(panel["id"], where + ".id")
    check_text(panel["id"], where + ".id", MAX_INSPECTOR_TEXT)
    where = "inspector '%s'" % panel["id"]
    check_text(panel["title"], where + ".title", MAX_INSPECTOR_TEXT)
    metrics = panel["metrics"]
    if not isinstance(metrics, list) or not metrics or len(metrics) > MAX_METRICS:
        raise SchemaError("%s.metrics: requires 1..%d metrics" % (where, MAX_METRICS))
    seen = set()
    for position, metric in enumerate(metrics):
        at = "%s.metrics[%d]" % (where, position)
        check_keys(metric, {"id", "label", "source", "unit", "max_age_frames"}, set(), at)
        for field in ("id", "label", "source", "unit"):
            check_text(metric[field], "%s.%s" % (at, field), MAX_INSPECTOR_TEXT)
        if metric["id"] in seen:
            raise SchemaError("%s: duplicate metric '%s'" % (where, metric["id"]))
        seen.add(metric["id"])
        age = metric["max_age_frames"]
        if type(age) is not int or age < 0 or age > 2 ** 64 - 1:
            raise SchemaError("%s.max_age_frames: requires an unsigned integer" % at)
    return panel["id"]


def _check_capture_field(field, index):
    where = "capture_context[%d]" % index
    check_keys(field, {"id", "description", "privacy", "default_included"}, set(), where)
    _check_game_id(field["id"], where + ".id")
    where = "capture field '%s'" % field["id"]
    check_text(field["description"], where + ".description", MAX_INPUT)
    if field["privacy"] not in PRIVACY:
        raise SchemaError("%s.privacy: must be 'public' or 'private_world'" % where)
    if type(field["default_included"]) is not bool:
        raise SchemaError("%s.default_included: requires a boolean" % where)
    if field["privacy"] == "private_world" and field["default_included"]:
        raise SchemaError("%s: private-world fields require explicit inclusion" % where)
    return field["id"]


def _unique(ids, where):
    seen = set()
    for item in ids:
        if item in seen:
            raise SchemaError("%s: duplicate id '%s'" % (where, item))
        seen.add(item)


def check_diagnostics(obj, ctx=None):
    """Validate a diagnostics manifest; ``ctx`` controls whether pending status is allowed."""
    check_schema_id(obj, DIAGNOSTICS_SCHEMA, "diagnostics")
    check_keys(obj, {"schema", "status", "blocked_by", "mirrors", "commands", "widgets", "inspectors",
                     "capture_context"}, set(), "diagnostics")
    check_status(obj, ctx, "diagnostics")
    check_mirrors(obj["mirrors"], "diagnostics.mirrors")
    sections = (("commands", MAX_COMMANDS, _check_command), ("widgets", MAX_WIDGETS, _check_widget),
                ("inspectors", MAX_PANELS, _check_inspector),
                ("capture_context", MAX_CAPTURE_FIELDS, _check_capture_field))
    for key, limit, check in sections:
        rows = obj[key]
        if not isinstance(rows, list) or len(rows) > limit:
            raise SchemaError("diagnostics.%s: requires a list of at most %d entries" % (key, limit))
        ids = [check(row, index) for index, row in enumerate(rows)]
        _unique(ids, "diagnostics." + key)
        if ids != sorted(ids):
            raise SchemaError("diagnostics.%s: must be sorted by id" % key)
    return obj


def validate_diagnostics(path, obj, ctx):
    try:
        if path != DIAGNOSTICS_PATH:
            raise SchemaError("must live at " + DIAGNOSTICS_PATH)
        check_diagnostics(obj, ctx)
    except (SchemaError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


SCHEMAS = {DIAGNOSTICS_SCHEMA: validate_diagnostics}
