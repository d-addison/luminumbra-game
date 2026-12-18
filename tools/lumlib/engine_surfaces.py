"""Shared checks for game manifests that target engine registration surfaces.

Screen, diagnostics and rule-composition manifests describe what the game will
register through engine services. Until the engine exposes those services to a
separately built game, each manifest is marked ``pending-engine-seam`` and names
the engine issues that block it. Pending manifests pass only with
``--allow-pending``; ``--release`` and the default mode refuse them.
"""

import re

from lumlib.schema import SchemaError, check_keys

STATUS_PENDING = "pending-engine-seam"
STATUS_REGISTERED = "registered"
ENGINE_ISSUE_RE = re.compile(r"d-addison/luminumbra#[1-9][0-9]{0,6}")
REVISION_RE = re.compile(r"[0-9a-f]{40}")
SOURCE_PATH_RE = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")
MAX_BLOCKERS = 16
MAX_SOURCES = 16


def check_text(value, where, limit, *, allow_empty=False):
    """Require a single-line string of at most ``limit`` UTF-8 bytes without control characters."""
    if not isinstance(value, str):
        raise SchemaError("%s: requires a string" % where)
    if not value and not allow_empty:
        raise SchemaError("%s: requires a nonempty string" % where)
    if len(value.encode("utf-8")) > limit:
        raise SchemaError("%s: exceeds %d bytes" % (where, limit))
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise SchemaError("%s: control characters are not allowed" % where)


def check_unique_list(value, where, limit, *, allow_empty=True):
    """Require a list of at most ``limit`` distinct scalar entries."""
    if not isinstance(value, list):
        raise SchemaError("%s: requires a list" % where)
    if not value and not allow_empty:
        raise SchemaError("%s: requires a nonempty list" % where)
    if len(value) > limit:
        raise SchemaError("%s: at most %d entries" % (where, limit))
    seen = set()
    for item in value:
        if not isinstance(item, str):
            raise SchemaError("%s: entries must be strings" % where)
        if item in seen:
            raise SchemaError("%s: duplicate entry '%s'" % (where, item))
        seen.add(item)


def check_status(obj, ctx, where):
    """Validate ``status`` and ``blocked_by``; pending needs --allow-pending and named blockers."""
    status = obj["status"]
    if status not in (STATUS_PENDING, STATUS_REGISTERED):
        raise SchemaError("%s.status: must be '%s' or '%s'" % (where, STATUS_PENDING, STATUS_REGISTERED))
    blockers = obj["blocked_by"]
    check_unique_list(blockers, where + ".blocked_by", MAX_BLOCKERS)
    for blocker in blockers:
        if ENGINE_ISSUE_RE.fullmatch(blocker) is None:
            raise SchemaError("%s.blocked_by: entries must look like d-addison/luminumbra#N" % where)
    if status == STATUS_PENDING:
        if not blockers:
            raise SchemaError("%s.blocked_by: a pending manifest must name its engine blockers" % where)
        if ctx is not None and not ctx.allow_pending:
            raise SchemaError("%s.status: %s is not allowed in this mode" % (where, STATUS_PENDING))
    elif blockers:
        raise SchemaError("%s.blocked_by: must be empty once registered" % where)


def check_mirrors(value, where):
    """``mirrors`` records the engine revision and sources this manifest was checked against."""
    check_keys(value, {"engine_revision", "sources"}, set(), where)
    revision = value["engine_revision"]
    if not isinstance(revision, str) or REVISION_RE.fullmatch(revision) is None:
        raise SchemaError("%s.engine_revision: requires 40 lowercase hex digits" % where)
    sources = value["sources"]
    check_unique_list(sources, where + ".sources", MAX_SOURCES, allow_empty=False)
    for source in sources:
        if (SOURCE_PATH_RE.fullmatch(source) is None or
                any(part in (".", "..") for part in source.split("/"))):
            raise SchemaError("%s.sources: requires engine-relative posix paths" % where)
