"""Game screen and HUD registrations for the engine's shared UI services.

The manifest mirrors the screens the engine client still registers for the game
(RegisterGameScreens) and declares each screen's input-context policy. It is
pending until the engine can load game-owned documents and accept screen,
callback and input-context registrations from a separately built game.
"""

import re

from lumlib.engine_surfaces import (check_mirrors, check_status, check_text,
                                    check_unique_list)
from lumlib.schema import SchemaError, check_keys, check_schema_id

SCREENS_SCHEMA = "luminumbra.game.ui-screens.v1"
SCREENS_PATH = "content/ui/screens.json"

# UiInputService::kMaxContexts bounds live input contexts, so a game cannot
# usefully declare more screens than the service can register.
MAX_SCREENS = 32
MAX_ELEMENTS = 64
MAX_TITLE_BYTES = 80
SCREEN_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
ELEMENT_ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")

LAYERS = ("content", "hud", "menu", "modal", "overlay")
# Engine InputOwner values a game screen may request. Developer and Unfocused
# belong to the engine.
INPUT_OWNERS = ("gameplay", "photo_tools", "rml_ui")
CURSOR_CAPTURED_OWNERS = ("gameplay", "photo_tools")
# Callback families RmlUiManager accepts from its host today.
HOST_SERVICES = (
    "gallery_capture_source",
    "load_world",
    "pause_action",
    "saved_world_list",
    "settings_bridge",
    "world_creation",
    "world_params",
    "world_presets",
)


def _check_input(value, where):
    check_keys(value, {"owner", "cursor", "text_entry"}, set(), where)
    owner, cursor, text_entry = value["owner"], value["cursor"], value["text_entry"]
    if owner not in INPUT_OWNERS:
        raise SchemaError("%s.owner: must be one of %s" % (where, ", ".join(INPUT_OWNERS)))
    if cursor not in ("visible", "captured"):
        raise SchemaError("%s.cursor: must be 'visible' or 'captured'" % where)
    if type(text_entry) is not bool:
        raise SchemaError("%s.text_entry: requires a boolean" % where)
    # UiInputRouter captures the cursor exactly when gameplay or photo tools own input.
    if (cursor == "captured") != (owner in CURSOR_CAPTURED_OWNERS):
        raise SchemaError("%s.cursor: captured exactly when the owner is gameplay or photo_tools" % where)
    if text_entry and owner != "rml_ui":
        raise SchemaError("%s.text_entry: only rml_ui screens may take text entry" % where)


def _check_screen(screen, index):
    where = "screens[%d]" % index
    check_keys(screen, {"id", "document", "title", "layer", "first_focus", "back", "elements",
                        "input", "host_services"}, set(), where)
    screen_id = screen["id"]
    if not isinstance(screen_id, str) or SCREEN_ID_RE.fullmatch(screen_id) is None:
        raise SchemaError("%s.id: requires lowercase snake_case of at most 64 bytes" % where)
    where = "screen '%s'" % screen_id
    if screen["document"] != screen_id + ".rml":
        raise SchemaError("%s.document: must be '%s.rml'" % (where, screen_id))
    check_text(screen["title"], where + ".title", MAX_TITLE_BYTES)
    if screen["layer"] not in LAYERS:
        raise SchemaError("%s.layer: must be one of %s" % (where, ", ".join(LAYERS)))
    focus = screen["first_focus"]
    if focus is not None and (not isinstance(focus, str) or ELEMENT_ID_RE.fullmatch(focus) is None):
        raise SchemaError("%s.first_focus: requires null or an element id" % where)
    back = screen["back"]
    if back is not None and (not isinstance(back, str) or SCREEN_ID_RE.fullmatch(back) is None):
        raise SchemaError("%s.back: requires null or a screen id" % where)
    if back == screen_id:
        raise SchemaError("%s.back: a screen cannot return to itself" % where)
    check_unique_list(screen["elements"], where + ".elements", MAX_ELEMENTS)
    for element in screen["elements"]:
        if ELEMENT_ID_RE.fullmatch(element) is None:
            raise SchemaError("%s.elements: '%s' is not a valid element id" % (where, element))
    _check_input(screen["input"], where + ".input")
    services = screen["host_services"]
    check_unique_list(services, where + ".host_services", len(HOST_SERVICES))
    for service in services:
        if service not in HOST_SERVICES:
            raise SchemaError("%s.host_services: unknown service '%s'" % (where, service))
    if services != sorted(services):
        raise SchemaError("%s.host_services: must be sorted" % where)
    if screen["layer"] == "hud":
        if back is not None or screen["input"]["owner"] != "gameplay":
            raise SchemaError("%s: a hud layer has no back target and leaves input with gameplay" % where)
    return screen_id


def check_screens(obj, ctx=None):
    """Validate a screens manifest; ``ctx`` controls whether pending status is allowed."""
    check_schema_id(obj, SCREENS_SCHEMA, "screens")
    check_keys(obj, {"schema", "status", "blocked_by", "mirrors", "screens"}, set(), "screens")
    check_status(obj, ctx, "screens")
    check_mirrors(obj["mirrors"], "screens.mirrors")
    rows = obj["screens"]
    if not isinstance(rows, list) or not rows or len(rows) > MAX_SCREENS:
        raise SchemaError("screens.screens: requires 1..%d screens" % MAX_SCREENS)
    ids = [_check_screen(row, index) for index, row in enumerate(rows)]
    known = set()
    for screen_id in ids:
        if screen_id in known:
            raise SchemaError("screens: duplicate screen id '%s'" % screen_id)
        known.add(screen_id)
    back = {row["id"]: row["back"] for row in rows}
    for screen_id, target in back.items():
        if target is not None and target not in known:
            raise SchemaError("screen '%s'.back: unknown screen '%s'" % (screen_id, target))
    for start in ids:
        seen, current = set(), start
        while current is not None:
            if current in seen:
                raise SchemaError("screen '%s'.back: back chain forms a cycle" % start)
            seen.add(current)
            current = back[current]
    return obj


def validate_screens(path, obj, ctx):
    try:
        if path != SCREENS_PATH:
            raise SchemaError("must live at " + SCREENS_PATH)
        check_screens(obj, ctx)
    except (SchemaError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


SCHEMAS = {SCREENS_SCHEMA: validate_screens}
