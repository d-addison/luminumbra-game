"""Validator for docs/evidence/engine-hosted-content.json.

Checks the record's shape and that every game_source exists in the game tree.
Matching the record against an engine tree needs the engine files, so that is
done by tools/check_engine_hosted_content.py --engine DIR.
"""

import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib.engine_hosted import RECORD_PATH, SCHEMA_ID, check_document  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402


def validate(path, obj, ctx):
    if path != RECORD_PATH:
        return ["%s: %s records belong at %s" % (path, SCHEMA_ID, RECORD_PATH)]
    try:
        check_document(obj, ctx.root)
    except SchemaError as exc:
        return ["%s: %s" % (path, exc)]
    return []


SCHEMAS = {SCHEMA_ID: validate}
