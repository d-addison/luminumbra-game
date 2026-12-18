"""Game rule and content composition.

The manifest is the game package's selection of engine simulation and render
systems plus the content modules the package ships. Each system entry names an
engine SystemConfig key from the pinned inventory (tools/lumlib/
engine_config_inventory.json) and says whether the game enables it. ``params``
lists only overrides of the engine's shipping value, so an empty ``params``
means the engine default. Every pinned key must be listed so that the selection
is explicit and a new engine key shows up as a validation problem when the pin
is refreshed.

The engine reads one systems.json and has no game-package configuration layer,
no script or component contract and no general package admission, so the
manifest is pending until those seams exist.
"""

import re
from decimal import Decimal

from lumlib.engine_inventory import capture_source, parse_author_bytes
from lumlib.engine_surfaces import check_mirrors, check_status, check_text
from lumlib.schema import SchemaError, check_keys, check_schema_id

COMPOSITION_SCHEMA = "luminumbra.game.rules-composition.v1"
COMPOSITION_PATH = "content/rules/composition.json"
CONFIG_INVENTORY_SCHEMA = "luminumbra.game.engine-config-inventory.v1"
CONFIG_INVENTORY_PATH = "tools/lumlib/engine_config_inventory.json"
CONFIG_SOURCE = "src/luminumbra_common/core/ConfigSchema.json"

SECTIONS = {"sim": "hashed", "render": "excluded"}
PARAM_TYPES = ("scalar", "vec3")
# ModManifest tiers, in the engine's order.
TIERS = ("client_cosmetic", "sim_data", "sim_script", "sim_native", "client_native")
RESIDENCIES = ("render", "sim")
# Engine params that are integer codes rather than continuous values.
INTEGER_CODES = {("render", "far_world_ladder", "cave_field"): (0, 1)}
MAX_PACKAGE_ID = 128
MAX_CONTENT_MODULES = 64
MAX_PATH = 160

NAME_RE = re.compile(r"[a-z0-9_]+")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
REVISION_RE = re.compile(r"[0-9a-f]{40}")
PACKAGE_SEGMENT_RE = re.compile(r"[a-z0-9_]+")
# Strict SemVer 2.0.0 (ModManifest ParseVersion): no leading zeros, no "v".
_NUMERIC = r"(0|[1-9][0-9]*)"
_PRERELEASE_ID = r"(0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER_RE = re.compile(r"%s\.%s\.%s(-%s(\.%s)*)?(\+[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?"
                       % (_NUMERIC, _NUMERIC, _NUMERIC, _PRERELEASE_ID, _PRERELEASE_ID))
CONTENT_PATH_RE = re.compile(r"content(/[a-z0-9_][a-z0-9_.-]*)+\.json")


def _number(value):
    return (type(value) is int or isinstance(value, Decimal)) and not isinstance(value, bool)


def validate_config_inventory(obj):
    """Check the pinned engine SystemConfig inventory and index it by section and key."""
    check_schema_id(obj, CONFIG_INVENTORY_SCHEMA, "config inventory")
    check_keys(obj, {"schema", "engine_revision", "source", "source_sha256", "keys", "params"}, set(),
               "config inventory")
    if not isinstance(obj["engine_revision"], str) or REVISION_RE.fullmatch(obj["engine_revision"]) is None:
        raise SchemaError("config inventory: invalid engine revision")
    if obj["source"] != CONFIG_SOURCE:
        raise SchemaError("config inventory: unexpected source path")
    if not isinstance(obj["source_sha256"], str) or SHA256_RE.fullmatch(obj["source_sha256"]) is None:
        raise SchemaError("config inventory: invalid source SHA-256")
    rows = obj["keys"]
    if not isinstance(rows, list) or not rows:
        raise SchemaError("config inventory: keys must be a nonempty list")
    index = {section: {} for section in SECTIONS}
    for row in rows:
        check_keys(row, {"section", "name", "residency"}, set(), "config inventory key")
        section, name = row["section"], row["name"]
        if section not in SECTIONS or not isinstance(name, str) or NAME_RE.fullmatch(name) is None:
            raise SchemaError("config inventory: invalid key %r" % (name,))
        if row["residency"] != SECTIONS[section]:
            raise SchemaError("config inventory: %s.%s must be %s" % (section, name, SECTIONS[section]))
        if name in index[section]:
            raise SchemaError("config inventory: duplicate key %s.%s" % (section, name))
        index[section][name] = {}
    params = obj["params"]
    if not isinstance(params, list):
        raise SchemaError("config inventory: params must be a list")
    for row in params:
        check_keys(row, {"section", "key", "name", "type"}, set(), "config inventory param")
        section, key, name = row["section"], row["key"], row["name"]
        if section not in SECTIONS or key not in index[section]:
            raise SchemaError("config inventory: param on unknown key %r" % (key,))
        if not isinstance(name, str) or NAME_RE.fullmatch(name) is None or row["type"] not in PARAM_TYPES:
            raise SchemaError("config inventory: invalid param on %s.%s" % (section, key))
        if name in index[section][key]:
            raise SchemaError("config inventory: duplicate param %s.%s.%s" % (section, key, name))
        index[section][key][name] = row["type"]
    return index


def load_config_inventory(root):
    raw = capture_source(root, CONFIG_INVENTORY_PATH)
    obj = parse_author_bytes(raw, CONFIG_INVENTORY_PATH)
    return obj, validate_config_inventory(obj)


def _check_package(package, systems):
    check_keys(package, {"id", "version", "tier"}, set(), "package")
    package_id = package["id"]
    # ModManifest ValidId: at least two dotted lowercase segments, at most 128 bytes.
    if (not isinstance(package_id, str) or not package_id or len(package_id) > MAX_PACKAGE_ID
            or "." not in package_id
            or any(PACKAGE_SEGMENT_RE.fullmatch(part) is None for part in package_id.split("."))):
        raise SchemaError("package.id: requires dotted lowercase segments of [a-z0-9_]")
    version = package["version"]
    if not isinstance(version, str) or SEMVER_RE.fullmatch(version) is None:
        raise SchemaError("package.version: requires a strict SemVer version")
    tier = package["tier"]
    if tier not in TIERS:
        raise SchemaError("package.tier: must be one of %s" % ", ".join(TIERS))
    if tier == "client_cosmetic" and any(
            entry["enabled"] is False or entry.get("params") for entry in systems["sim"].values()):
        raise SchemaError("package.tier: a client_cosmetic package cannot change sim systems")


def _check_param(section, key, name, kind, value):
    where = "systems.%s.%s.params.%s" % (section, key, name)
    if kind == "vec3":
        if not isinstance(value, list) or len(value) != 3 or not all(_number(item) for item in value):
            raise SchemaError("%s: requires a list of three numbers" % where)
        return
    if not _number(value):
        raise SchemaError("%s: requires a number" % where)
    code = INTEGER_CODES.get((section, key, name))
    if code is not None and (type(value) is not int or not code[0] <= value <= code[1]):
        raise SchemaError("%s: requires an integer code from %d to %d" % (where, code[0], code[1]))


def _check_systems(systems, index):
    check_keys(systems, set(SECTIONS), set(), "systems")
    for section in SECTIONS:
        entries = systems[section]
        if not isinstance(entries, dict):
            raise SchemaError("systems.%s: requires an object" % section)
        known = index[section]
        unknown = sorted(set(entries) - set(known))
        if unknown:
            raise SchemaError("systems.%s: unknown engine key '%s'" % (section, unknown[0]))
        missing = [name for name in known if name not in entries]
        if missing:
            raise SchemaError("systems.%s: engine key '%s' must be listed" % (section, missing[0]))
        for key, entry in entries.items():
            where = "systems.%s.%s" % (section, key)
            check_keys(entry, {"enabled"}, {"params"}, where)
            if type(entry["enabled"]) is not bool:
                raise SchemaError("%s.enabled: requires a boolean" % where)
            params = entry.get("params", {})
            if not isinstance(params, dict):
                raise SchemaError("%s.params: requires an object" % where)
            if params and not entry["enabled"]:
                raise SchemaError("%s.params: a disabled system uses compiled defaults; remove params" % where)
            for name, value in params.items():
                kind = known[key].get(name)
                if kind is None:
                    raise SchemaError("%s.params: unknown engine param '%s'" % (where, name))
                _check_param(section, key, name, kind, value)


def _check_modules(modules, root):
    if not isinstance(modules, list):
        raise SchemaError("content_modules: requires a list")
    if len(modules) > MAX_CONTENT_MODULES:
        raise SchemaError("content_modules: at most %d entries" % MAX_CONTENT_MODULES)
    paths = []
    for module in modules:
        check_keys(module, {"path", "schema", "residency"}, set(), "content_modules entry")
        path = module["path"]
        check_text(path, "content_modules.path", MAX_PATH)
        if CONTENT_PATH_RE.fullmatch(path) is None or "/../" in path or "/./" in path:
            raise SchemaError("content_modules.path: requires a content/ relative .json path")
        if path == COMPOSITION_PATH:
            raise SchemaError("content_modules.path: the composition cannot list itself")
        check_text(module["schema"], "content_modules '%s'.schema" % path, 128)
        if module["residency"] not in RESIDENCIES:
            raise SchemaError("content_modules '%s'.residency: must be sim or render" % path)
        paths.append(path)
    if paths != sorted(set(paths)):
        raise SchemaError("content_modules: paths must be unique and sorted")
    if root is None:
        return
    for module in modules:
        document = parse_author_bytes(capture_source(root, module["path"]), module["path"])
        if not isinstance(document, dict) or document.get("schema") != module["schema"]:
            raise SchemaError("content_modules '%s': file schema does not match '%s'"
                              % (module["path"], module["schema"]))


def check_composition(obj, inventory, index, *, root=None, ctx=None):
    """Validate a composition against a pinned inventory; ``root`` enables content module file checks."""
    check_schema_id(obj, COMPOSITION_SCHEMA, "composition")
    check_keys(obj, {"schema", "status", "blocked_by", "mirrors", "package", "systems", "content_modules"},
               set(), "composition")
    check_status(obj, ctx, "composition")
    check_mirrors(obj["mirrors"], "composition.mirrors")
    if obj["mirrors"]["engine_revision"] != inventory["engine_revision"]:
        raise SchemaError("composition.mirrors.engine_revision: must match the pinned config inventory")
    if CONFIG_SOURCE not in obj["mirrors"]["sources"]:
        raise SchemaError("composition.mirrors.sources: must include " + CONFIG_SOURCE)
    _check_systems(obj["systems"], index)
    _check_package(obj["package"], obj["systems"])
    _check_modules(obj["content_modules"], root)
    return obj


def validate_composition(path, obj, ctx):
    try:
        if path != COMPOSITION_PATH:
            raise SchemaError("must live at " + COMPOSITION_PATH)
        if ctx.raw is not None:
            parse_author_bytes(ctx.raw, path)
        inventory, index = load_config_inventory(ctx.root)
        check_composition(obj, inventory, index, root=ctx.root, ctx=ctx)
    except (SchemaError, OSError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


SCHEMAS = {COMPOSITION_SCHEMA: validate_composition}
