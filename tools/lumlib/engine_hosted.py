"""Inventory of authored content that still lives in the engine repository.

The record at docs/evidence/engine-hosted-content.json lists every file under
the engine's data/ and worlds/ trees at one pinned engine commit, grouped into
families. Each family names its owner, its state, the engine sources that read
it, any game copy, and what blocks the move.

check_document() validates the record on its own. scan() walks an exported
engine tree, assigns every file to exactly one family and recomputes the file
count, byte total and digest of each family. The digest is the SHA-256 of the
lines "<sha256> <bytes> <path>\\n" for the family's files, sorted by path.
"""

import fnmatch
import hashlib
import os
import re

from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab

SCHEMA_ID = "luminumbra.game.engine-hosted-content.v1"
RECORD_PATH = "docs/evidence/engine-hosted-content.json"
ROOTS = ("data/", "worlds/")
OWNERS = ("engine", "game", "split")
STATES = ("engine-owned", "in-engine", "mirrored", "pack-override")
MAX_RECORD_BYTES = 256 * 1024
MAX_FAMILIES = 64
MAX_PATTERNS = 32
MAX_TEXT = 600
MAX_SCAN_FILES = 20000

HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
_SEGMENT = re.compile(r"[A-Za-z0-9_.*-]+")
_PLAIN_SEGMENT = re.compile(r"[A-Za-z0-9_.-]+")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")

ROOT_KEYS = {"schema", "engine_repository", "engine_commit", "roots", "families"}
FAMILY_KEYS = {
    "name",
    "owner",
    "state",
    "paths",
    "readers",
    "game_source",
    "files",
    "bytes",
    "digest",
    "blocker",
    "next_step",
}


def _plain_path(value, where, *, allow_dir=False):
    if not isinstance(value, str) or not value or len(value) > 200:
        raise SchemaError("%s: requires a non-empty relative path" % where)
    body = value[:-1] if allow_dir and value.endswith("/") else value
    parts = body.split("/")
    for part in parts:
        if part in ("", ".", "..") or not _PLAIN_SEGMENT.fullmatch(part):
            raise SchemaError("%s: path '%s' is not a portable relative path" % (where, value))


def _pattern(value, where):
    """A pattern is a directory prefix ending in '/', or a path whose segments may use '*'."""
    if not isinstance(value, str) or not value or len(value) > 200:
        raise SchemaError("%s: requires a non-empty pattern" % where)
    if not value.startswith(ROOTS):
        raise SchemaError("%s: pattern '%s' is outside %s" % (where, value, " ".join(ROOTS)))
    body = value[:-1] if value.endswith("/") else value
    for part in body.split("/"):
        if part in ("", ".", "..") or not _SEGMENT.fullmatch(part):
            raise SchemaError("%s: pattern '%s' is not portable" % (where, value))
    if value.endswith("/") and "*" in value:
        raise SchemaError("%s: directory pattern '%s' may not use '*'" % (where, value))


def matches(pattern, path):
    """Return True when an engine path matches a family pattern."""
    if pattern.endswith("/"):
        return path.startswith(pattern)
    want = pattern.split("/")
    have = path.split("/")
    if len(want) != len(have):
        return False
    return all(fnmatch.fnmatchcase(h, w) for w, h in zip(want, have))


def _text(value, where, *, allow_empty):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise SchemaError("%s: requires a string of at most %d characters" % (where, MAX_TEXT))
    if not allow_empty and not value.strip():
        raise SchemaError("%s: must not be empty" % where)
    if value != value.strip() or "\n" in value:
        raise SchemaError("%s: must be one trimmed line" % where)


def _sorted_unique(values, where):
    if values != sorted(values) or len(set(values)) != len(values):
        raise SchemaError("%s: must be sorted and unique" % where)


def check_family(row, where, root=None):
    check_keys(row, FAMILY_KEYS, set(), where)
    name = row["name"]
    if not is_kebab(name):
        raise SchemaError("%s: name must be kebab-case" % where)
    where = "%s '%s'" % (where, name)
    if row["owner"] not in OWNERS:
        raise SchemaError("%s: owner must be one of %s" % (where, ", ".join(OWNERS)))
    state = row["state"]
    if state not in STATES:
        raise SchemaError("%s: state must be one of %s" % (where, ", ".join(STATES)))
    paths = row["paths"]
    if not isinstance(paths, list) or not 1 <= len(paths) <= MAX_PATTERNS:
        raise SchemaError("%s: paths requires 1..%d patterns" % (where, MAX_PATTERNS))
    for value in paths:
        _pattern(value, where + " paths")
    _sorted_unique(paths, where + " paths")
    readers = row["readers"]
    if not isinstance(readers, list) or not 1 <= len(readers) <= MAX_PATTERNS:
        raise SchemaError("%s: readers requires 1..%d engine paths" % (where, MAX_PATTERNS))
    for value in readers:
        _plain_path(value, where + " readers")
    _sorted_unique(readers, where + " readers")
    source = row["game_source"]
    if source is not None:
        _plain_path(source, where + " game_source", allow_dir=True)
        if root is not None:
            full = os.path.join(root, *source.rstrip("/").split("/"))
            exists = os.path.isdir(full) if source.endswith("/") else os.path.isfile(full)
            if not exists:
                raise SchemaError("%s: game_source '%s' does not exist" % (where, source))
    for key in ("files", "bytes"):
        if type(row[key]) is not int or row[key] < 0:
            raise SchemaError("%s: %s requires a non-negative integer" % (where, key))
    if row["files"] < 1:
        raise SchemaError("%s: files must be at least 1" % where)
    if not isinstance(row["digest"], str) or not HEX64.fullmatch(row["digest"]):
        raise SchemaError("%s: digest requires 64 lowercase hex digits" % where)
    _text(row["blocker"], where + " blocker", allow_empty=state in ("engine-owned", "pack-override"))
    _text(row["next_step"], where + " next_step", allow_empty=state == "engine-owned")
    if state == "engine-owned":
        if row["owner"] != "engine" or source is not None:
            raise SchemaError("%s: engine-owned requires owner engine and no game_source" % where)
    elif state == "mirrored":
        if row["owner"] != "game" or source is None or source.endswith("/"):
            raise SchemaError("%s: mirrored requires owner game and a game_source file" % where)
        if len(paths) != 1 or paths[0].endswith("/") or "*" in paths[0]:
            raise SchemaError("%s: mirrored requires exactly one engine file path" % where)
    elif state == "pack-override":
        if source is None:
            raise SchemaError("%s: pack-override requires a game_source" % where)
    elif row["owner"] == "engine":
        raise SchemaError("%s: in-engine content must be owned by game or split" % where)


def check_document(obj, root=None):
    """Validate the record; with root, also require each game_source to exist."""
    check_schema_id(obj, SCHEMA_ID, "engine-hosted-content")
    check_keys(obj, ROOT_KEYS, set(), "engine-hosted-content")
    repo = obj["engine_repository"]
    if not isinstance(repo, str) or not _REPO.fullmatch(repo):
        raise SchemaError("engine-hosted-content: engine_repository must be owner/name")
    commit = obj["engine_commit"]
    if not isinstance(commit, str) or not HEX40.fullmatch(commit):
        raise SchemaError("engine-hosted-content: engine_commit requires 40 lowercase hex digits")
    if obj["roots"] != list(ROOTS):
        raise SchemaError("engine-hosted-content: roots must be %s" % list(ROOTS))
    families = obj["families"]
    if not isinstance(families, list) or not 1 <= len(families) <= MAX_FAMILIES:
        raise SchemaError("engine-hosted-content: families requires 1..%d entries" % MAX_FAMILIES)
    for index, row in enumerate(families):
        check_family(row, "family %d" % index, root)
    names = [row["name"] for row in families]
    _sorted_unique(names, "engine-hosted-content: family names")
    patterns = [p for row in families for p in row["paths"]]
    if len(set(patterns)) != len(patterns):
        raise SchemaError("engine-hosted-content: a pattern appears in two families")


def _walk(engine_root):
    out = []
    for top in ROOTS:
        base = os.path.join(engine_root, top.rstrip("/"))
        if not os.path.isdir(base):
            raise SchemaError("engine tree has no %s directory" % top)
        for current, dirs, files in os.walk(base, followlinks=False):
            dirs.sort()
            for name in dirs:
                if os.path.islink(os.path.join(current, name)):
                    raise SchemaError("engine tree has a symlinked directory: %s" % name)
            for name in sorted(files):
                full = os.path.join(current, name)
                rel = os.path.relpath(full, engine_root).replace(os.sep, "/")
                if os.path.islink(full) or not os.path.isfile(full):
                    raise SchemaError("engine tree has a non-regular file: %s" % rel)
                out.append((rel, full))
                if len(out) > MAX_SCAN_FILES:
                    raise SchemaError("engine tree has more than %d files" % MAX_SCAN_FILES)
    return sorted(out)


def _sha256_file(full):
    digest = hashlib.sha256()
    size = 0
    with open(full, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def scan(engine_root, families):
    """Return ({name: (files, bytes, digest)}, {name: {path: sha256}}, problems)."""
    problems = []
    members = {row["name"]: [] for row in families}
    hit = {(row["name"], p): False for row in families for p in row["paths"]}
    for rel, full in _walk(engine_root):
        owners = []
        for row in families:
            for pattern in row["paths"]:
                if matches(pattern, rel):
                    owners.append(row["name"])
                    hit[(row["name"], pattern)] = True
        owners = sorted(set(owners))
        if not owners:
            problems.append("%s: not covered by any family" % rel)
            continue
        if len(owners) > 1:
            problems.append("%s: matched by more than one family: %s" % (rel, ", ".join(owners)))
            continue
        sha, size = _sha256_file(full)
        members[owners[0]].append((rel, sha, size))
    for (name, pattern), seen in sorted(hit.items()):
        if not seen:
            problems.append("family '%s': pattern '%s' matches no engine file" % (name, pattern))
    totals = {}
    hashes = {}
    for name, rows in members.items():
        digest = hashlib.sha256()
        for rel, sha, size in rows:
            digest.update(("%s %d %s\n" % (sha, size, rel)).encode("utf-8"))
        totals[name] = (len(rows), sum(size for _, _, size in rows), digest.hexdigest())
        hashes[name] = {rel: sha for rel, sha, _ in rows}
    return totals, hashes, problems
