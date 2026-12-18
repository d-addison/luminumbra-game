#!/usr/bin/env python3
"""Check the engine-hosted content inventory against an exported engine tree.

Usage:
    check_engine_hosted_content.py [--root GAME_ROOT]
    check_engine_hosted_content.py --engine ENGINE_DIR [--update]

Without --engine, only the record at docs/evidence/engine-hosted-content.json
is validated. With --engine, ENGINE_DIR must hold the engine files at the
record's engine_commit (a git archive export or a clean checkout). Every file
under data/ and worlds/ must belong to exactly one family, each family's file
count, byte total and digest must match, every listed reader must exist, and a
mirrored family's game copy must be byte-identical to the engine file.
--update rewrites the counts and digests from the engine tree instead of
comparing them; the other checks still apply.

Exit status: 0 when clean, 1 when problems are found, 2 on usage or read errors.
"""

import argparse
import hashlib
import json
import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib.diagnostics import printable  # noqa: E402
from lumlib.engine_hosted import (  # noqa: E402
    MAX_RECORD_BYTES,
    RECORD_PATH,
    check_document,
    scan,
)
from lumlib.schema import SchemaError, load_json_bytes  # noqa: E402

DEFAULT_ROOT = os.path.dirname(_TOOLS_DIR)


def _load(root):
    path = os.path.join(root, *RECORD_PATH.split("/"))
    with open(path, "rb") as handle:
        data = handle.read(MAX_RECORD_BYTES + 1)
    return path, load_json_bytes(data, RECORD_PATH, max_bytes=MAX_RECORD_BYTES, final_lf=True)


def _sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def check(root, engine=None, update=False):
    """Return (problems, updated_record_or_None)."""
    path, obj = _load(root)
    check_document(obj, root)
    if engine is None:
        return [], None
    families = obj["families"]
    totals, hashes, problems = scan(engine, families)
    for row in families:
        name = row["name"]
        files, size, digest = totals[name]
        if update:
            row["files"], row["bytes"], row["digest"] = files, size, digest
        elif (row["files"], row["bytes"], row["digest"]) != (files, size, digest):
            problems.append(
                "family '%s': engine has files=%d bytes=%d digest=%s, record has files=%d bytes=%d digest=%s"
                % (name, files, size, digest, row["files"], row["bytes"], row["digest"])
            )
        for reader in row["readers"]:
            if not os.path.isfile(os.path.join(engine, *reader.split("/"))):
                problems.append("family '%s': reader '%s' is missing from the engine tree" % (name, reader))
        if row["state"] == "mirrored":
            engine_sha = hashes[name].get(row["paths"][0])
            game_sha = _sha256(os.path.join(root, *row["game_source"].split("/")))
            if engine_sha != game_sha:
                problems.append(
                    "family '%s': game copy %s differs from engine file %s"
                    % (name, row["game_source"], row["paths"][0])
                )
    if update and not problems:
        check_document(obj, root)
        return [], obj
    return problems, None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=DEFAULT_ROOT, help="game repository root")
    parser.add_argument("--engine", help="engine tree exported at the record's engine_commit")
    parser.add_argument("--update", action="store_true", help="rewrite counts and digests")
    args = parser.parse_args(argv)
    if args.update and not args.engine:
        parser.error("--update requires --engine")
    root = os.path.abspath(args.root)
    engine = os.path.abspath(args.engine) if args.engine else None
    if engine is not None and not os.path.isdir(engine):
        print("error: engine tree not found: %s" % printable(args.engine), file=sys.stderr)
        return 2
    try:
        problems, updated = check(root, engine, args.update)
    except OSError as exc:
        print("error: %s" % printable(exc), file=sys.stderr)
        return 2
    except SchemaError as exc:
        print("problem: %s" % printable(exc))
        return 1
    for problem in problems:
        print("problem: %s" % printable(problem))
    if problems:
        return 1
    if updated is not None:
        path = os.path.join(root, *RECORD_PATH.split("/"))
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(updated, indent=2) + "\n")
        print("updated: %s" % RECORD_PATH)
        return 0
    print("ok: %s" % RECORD_PATH + (" matches the engine tree" if engine else " is well formed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
