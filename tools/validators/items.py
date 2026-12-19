"""H2 catalogue authoring and pinned kit part render reference validation."""

from lumlib.engine_inventory import MAX_DOCUMENT_BYTES, parse_author_bytes
from lumlib.item_identity import resolved_items
from lumlib.parts_library import (
    PARTS_LIBRARY_DIR,
    PinnedKitParts,
    load_optional_parts_library,
    load_parts_library,
    parse_kit_part_reference,
)
from lumlib.schema import SchemaError, check_keys, check_schema_id

ITEMS_SCHEMA = "luminumbra.game.items.v1"
ITEMS_PATH = "content/items/items.json"
MAX_ITEMS_BYTES = MAX_DOCUMENT_BYTES
MAX_ITEM_DEFINITIONS = 4096
U32_MAX = 4294967295


def _u32(value, where):
    if type(value) is not int or not 0 <= value <= U32_MAX:
        raise SchemaError("%s: requires integer in 0..%d" % (where, U32_MAX))


def check_items(obj, pinned_kits=None):
    """Validate a candidate without mutating or deriving fields into its runtime document."""
    if pinned_kits is None:
        pinned = PinnedKitParts()
    elif isinstance(pinned_kits, PinnedKitParts):
        pinned = pinned_kits
    else:
        raise SchemaError("pinned_kits: expected a PinnedKitParts instance")
    check_schema_id(obj, ITEMS_SCHEMA, "items")
    check_keys(obj, {"schema", "items"}, set(), "items")
    rows = obj["items"]
    if not isinstance(rows, list) or len(rows) > MAX_ITEM_DEFINITIONS:
        raise SchemaError("items: requires a list of at most %d definitions" % MAX_ITEM_DEFINITIONS)
    names = []
    renders = []
    for row in rows:
        check_keys(row, {"id", "despawn_after", "payload"}, {"render"}, "item")
        names.append(row["id"])
        for field in ("despawn_after", "payload"):
            _u32(row[field], "item." + field)
        if row["id"] == "farming-seed" and row["payload"] != 0:
            raise SchemaError("farming-seed.payload: must be zero (one generic seed)")
        if "render" in row:
            render = row["render"]
            check_keys(render, {"model_id", "material_id"}, set(), "item.render")
            model_id = render["model_id"]
            if not isinstance(model_id, str) or not model_id or "\0" in model_id:
                raise SchemaError(
                    "item.render.model_id: malformed render model_id, expected <kit key>:<part id>"
                )
            _u32(render["material_id"], "item.render.material_id")
            ref = parse_kit_part_reference(model_id)
            if ref is None:
                raise SchemaError(
                    "item.render.model_id: malformed render model_id '%s', "
                    "expected <kit key>:<part id>" % model_id
                )
            renders.append((row["id"], model_id, ref))
    resolved_items(names)
    if names != sorted(names):
        raise SchemaError("items: must be sorted by ID")
    for item_name, model_id, (kit_key, part_id) in renders:
        if pinned.pin(kit_key) is None:
            raise SchemaError(
                "item.render.model_id: unpinned kit '%s' for '%s' ('%s')"
                % (kit_key, item_name, model_id)
            )
        if not pinned.contains(kit_key, part_id):
            raise SchemaError(
                "item.render.model_id: unknown part '%s' of pinned kit '%s' for '%s' ('%s')"
                % (part_id, kit_key, item_name, model_id)
            )
    return obj


def parse_items(raw, inventory=None, *, pinned_kits=None):
    """Parse captured author bytes; H1's inventory parameter is unused for this family."""
    return check_items(parse_author_bytes(raw, "items"), pinned_kits=pinned_kits)


def validate_items(path, obj, ctx):
    try:
        if path != ITEMS_PATH:
            raise SchemaError("must live at " + ITEMS_PATH)
        if ctx.raw is not None:
            parse_author_bytes(ctx.raw, path)
        pinned_kits = load_optional_parts_library(ctx.root)
        check_items(obj, pinned_kits=pinned_kits)
    except (SchemaError, OSError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


SCHEMAS = {ITEMS_SCHEMA: validate_items}
