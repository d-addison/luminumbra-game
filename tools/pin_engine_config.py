#!/usr/bin/env python3
"""Pin the engine's system-config registry for rule-composition validation.

Reads the engine's ConfigSchema.json (the single authored home of SystemConfig
feature flags and tunable parameters), records its sha256 and the engine
revision it came from, and writes the key/parameter inventory that
validators/rules_composition.py checks against. No engine checkout is assumed:
pass the file, for example from ``git show REV:src/luminumbra_common/core/ConfigSchema.json``.

Usage:
  python3 -I tools/pin_engine_config.py --source CONFIG_SCHEMA_JSON --engine-revision SHA \
    --output tools/lumlib/engine_config_inventory.json
"""

import hashlib
import json
import re
import sys
from pathlib import Path

_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

from lumlib.diagnostics import SingleLineParser  # noqa: E402

INVENTORY_SCHEMA = "luminumbra.game.engine-config-inventory.v1"
SOURCE_PATH = "src/luminumbra_common/core/ConfigSchema.json"
REVISION_RE = re.compile(r"[0-9a-f]{40}")
NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_SOURCE_BYTES = 1048576


class PinError(ValueError):
    pass


def build_inventory(raw, revision):
    """Return the inventory document for captured ConfigSchema.json bytes."""
    if REVISION_RE.fullmatch(revision) is None:
        raise PinError("engine revision must be 40 lowercase hex digits")
    if len(raw) > MAX_SOURCE_BYTES:
        raise PinError("source exceeds %d bytes" % MAX_SOURCE_BYTES)
    try:
        document = json.loads(raw.decode("utf-8"), parse_float=str, parse_constant=_refuse)
    except (UnicodeDecodeError, ValueError) as exc:
        raise PinError("source is not valid JSON: %s" % exc) from None
    if not isinstance(document, dict) or document.get("$schema_version") != 1:
        raise PinError("source must be a ConfigSchema document with $schema_version 1")
    if not isinstance(document.get("keys"), list) or not isinstance(document.get("params", []), list):
        raise PinError("source keys and params must be lists")
    owners, keys = {}, []
    for row in document["keys"]:
        if not isinstance(row, dict):
            raise PinError("unsupported key row %r" % (row,))
        section, name, residency = row.get("section"), row.get("json_name"), row.get("residency")
        if (section not in ("sim", "render") or not isinstance(name, str) or NAME_RE.fullmatch(name) is None
                or not isinstance(row.get("enum"), str)):
            raise PinError("unsupported key row %r" % (row,))
        if residency not in ("hashed", "excluded") or (residency == "hashed") != (section == "sim"):
            raise PinError("key %s.%s: sim keys are hashed and render keys excluded" % (section, name))
        if row.get("enum") in owners or (section, name) in [(k["section"], k["name"]) for k in keys]:
            raise PinError("duplicate key %s.%s" % (section, name))
        owners[row.get("enum")] = (section, name)
        keys.append({"section": section, "name": name, "residency": residency})
    params = []
    for row in document.get("params", []):
        if not isinstance(row, dict):
            raise PinError("unsupported param row %r" % (row,))
        owner, name, kind = row.get("owner"), row.get("json_name"), row.get("type")
        if not isinstance(owner, str) or owner not in owners or not isinstance(name, str) or NAME_RE.fullmatch(name) is None:
            raise PinError("unsupported param row %r" % (row,))
        if kind not in ("scalar", "vec3"):
            raise PinError("param %s: unsupported type %r" % (name, kind))
        section, key = owners[owner]
        if any(p["section"] == section and p["key"] == key and p["name"] == name for p in params):
            raise PinError("duplicate param %s.%s.%s" % (section, key, name))
        params.append({"section": section, "key": key, "name": name, "type": kind})
    if not keys:
        raise PinError("source declares no keys")
    return {
        "schema": INVENTORY_SCHEMA,
        "engine_revision": revision,
        "source": SOURCE_PATH,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "keys": keys,
        "params": params,
    }


def _refuse(name):
    raise ValueError("non-finite number %s" % name)


def main(argv=None):
    parser = SingleLineParser(prog="pin_engine_config.py")
    parser.add_argument("--source", required=True)
    parser.add_argument("--engine-revision", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        raw = Path(args.source).read_bytes()
        inventory = build_inventory(raw, args.engine_revision)
    except (OSError, PinError) as exc:
        print("pin_engine_config.py: %s" % exc, file=sys.stderr)
        return 1
    Path(args.output).write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
