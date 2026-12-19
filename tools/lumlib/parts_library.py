r"""Pinned parts-library kit manifests and <kit key>:<part id> render reference parsing.

Matches the engine ItemCatalogue / PinnedKitParts admission rules:
- Kit key: [a-z][a-z0-9_-]*-v[0-9]+(\.[0-9]+)*, at most 64 ASCII bytes.
- Part ID: [a-z][a-z0-9_]{0,63}, 1..64 ASCII bytes.
- Manifest pin: 64 lowercase hexadecimal SHA-256 characters matching the exact
  reviewed bytes of parts-library/manifests/<key>.json and its recorded size.
"""

import hashlib
import re
import stat
from pathlib import Path

from lumlib.engine_inventory import read_captured
from lumlib.schema import SchemaError, load_json_bytes

PARTS_LIBRARY_DIR = "parts-library"
MAX_LIBRARY_BYTES = 4 * 1024 * 1024
MAX_KIT_KEY_BYTES = 64
MAX_PART_ID_BYTES = 64

_KIT_KEY_RE = re.compile(r"[a-z][a-z0-9_-]*-v[0-9]+(?:\.[0-9]+)*", re.ASCII)
_PART_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,63}", re.ASCII)
_PIN_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)


def is_kit_key(value):
    """Return True when value matches the versioned parts-library bundle key grammar."""
    return (
        isinstance(value, str)
        and len(value) <= MAX_KIT_KEY_BYTES
        and _KIT_KEY_RE.fullmatch(value) is not None
    )


def is_part_id(value):
    """Return True when value matches the asset kit part ID grammar."""
    return isinstance(value, str) and _PART_ID_RE.fullmatch(value) is not None


def is_manifest_pin(value):
    """Return True when value is a 64-character lowercase hexadecimal SHA-256 digest."""
    return isinstance(value, str) and _PIN_RE.fullmatch(value) is not None


def parse_kit_part_reference(model_id):
    """Split a render model_id into (kit_key, part_id), or return None if malformed."""
    if not isinstance(model_id, str) or ":" not in model_id:
        return None
    kit_key, part_id = model_id.split(":", 1)
    if not is_kit_key(kit_key) or not is_part_id(part_id):
        return None
    return kit_key, part_id


class PinnedKitParts:
    """Kit parts admissible as item render references, keyed by reviewed manifest pin."""

    def __init__(self):
        self._kits = {}

    def add(self, key, pin, parts):
        """Record one kit's part IDs under its manifest pin; transactional on failure."""
        if not is_kit_key(key) or not is_manifest_pin(pin) or key in self._kits:
            raise SchemaError(
                "pinned kit parts: invalid or repeated kit key or manifest pin: %r" % (key,)
            )
        if isinstance(parts, (str, bytes)):
            raise SchemaError(
                "pinned kit parts: parts for %s must be a collection of part IDs" % key
            )
        try:
            iterator = iter(parts)
        except TypeError:
            raise SchemaError(
                "pinned kit parts: parts for %s must be a collection of part IDs" % key
            ) from None
        validated = set()
        for part in iterator:
            if not is_part_id(part):
                raise SchemaError("pinned kit parts: invalid part id in %s: %r" % (key, part))
            validated.add(part)
        self._kits[key] = (pin, frozenset(validated))
        return self

    def pin(self, key):
        """Return the manifest SHA-256 pin for key, or None when key is not pinned."""
        entry = self._kits.get(key)
        return None if entry is None else entry[0]

    def contains(self, key, part):
        """Return True when key is pinned and lists part."""
        entry = self._kits.get(key)
        return entry is not None and part in entry[1]

    def __len__(self):
        return len(self._kits)

    def __bool__(self):
        return bool(self._kits)

    @classmethod
    def load_parts_library(cls, library):
        return load_parts_library(library)


def _check_non_symlink_dir(path, label):
    try:
        status = path.lstat()
    except FileNotFoundError:
        raise SchemaError("pinned kit parts: missing %s" % label) from None
    except OSError as exc:
        raise SchemaError("pinned kit parts: cannot stat %s: %s" % (label, exc)) from None
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
        raise SchemaError("pinned kit parts: %s must be a non-symlink directory" % label)


def load_parts_library(library):
    """Load pins.json and verified manifests/<key>.json from a parts-library directory."""
    library = Path(library)
    _check_non_symlink_dir(library, str(library))
    pins_path = library / "pins.json"
    raw_pins = read_captured(pins_path, max_bytes=MAX_LIBRARY_BYTES)
    pins = load_json_bytes(raw_pins, str(pins_path), max_bytes=MAX_LIBRARY_BYTES)
    if not isinstance(pins, dict):
        raise SchemaError("pinned kit parts: expected a pins object")
    candidate = PinnedKitParts()
    if not pins:
        return candidate
    manifests_dir = library / "manifests"
    _check_non_symlink_dir(manifests_dir, "manifests")
    for key, pin in pins.items():
        if not is_kit_key(key):
            raise SchemaError("pinned kit parts: invalid kit key %r" % (key,))
        if not isinstance(pin, dict):
            raise SchemaError("pinned kit parts: invalid pin entry for %s" % key)
        members = pin.get("members")
        if not isinstance(members, dict) or not isinstance(members.get("manifest.json"), dict):
            raise SchemaError("pinned kit parts: missing manifest.json pin for %s" % key)
        identity = members["manifest.json"]
        size = identity.get("size")
        sha256 = identity.get("sha256")
        if not is_manifest_pin(sha256):
            raise SchemaError("pinned kit parts: invalid manifest sha256 for %s" % key)
        manifest_path = manifests_dir / (key + ".json")
        raw_manifest = read_captured(manifest_path, max_bytes=MAX_LIBRARY_BYTES)
        if (
            type(size) is not int
            or size != len(raw_manifest)
            or hashlib.sha256(raw_manifest).hexdigest() != sha256
        ):
            raise SchemaError(
                "pinned kit parts: reviewed manifest does not match its pin: %s" % key
            )
        manifest = load_json_bytes(raw_manifest, str(manifest_path), max_bytes=MAX_LIBRARY_BYTES)
        if not isinstance(manifest, dict) or not isinstance(manifest.get("parts"), list):
            raise SchemaError("pinned kit parts: invalid manifest parts list in %s" % key)
        parts = set()
        for part in manifest["parts"]:
            if not isinstance(part, dict) or not isinstance(part.get("id"), str):
                raise SchemaError("pinned kit parts: invalid part entry in %s" % key)
            part_id = part["id"]
            if part_id in parts:
                raise SchemaError("pinned kit parts: repeated part id '%s' in %s" % (part_id, key))
            parts.add(part_id)
        candidate.add(key, sha256, parts)
    return candidate


def load_optional_parts_library(root):
    """Load ROOT/parts-library when present; clean absence means no kits are pinned."""
    library = Path(root) / PARTS_LIBRARY_DIR
    try:
        status = library.lstat()
    except FileNotFoundError:
        return PinnedKitParts()
    except OSError as exc:
        raise SchemaError("%s: cannot stat directory: %s" % (PARTS_LIBRARY_DIR, exc)) from None
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
        raise SchemaError("%s: symlink or non-directory refused" % PARTS_LIBRARY_DIR)
    return load_parts_library(library)
