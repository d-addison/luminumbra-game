#!/usr/bin/env python3
"""Print the expanded motion-history fixture plan as deterministic JSON.

The plan validates content/motion/motion_fixtures.json and
content/motion/history_reset_triggers.json, then prints, for each fixture, the
seven full frame states (each frame's delta applied over the previous state)
with the reset reasons expected on that frame, and a sha256 over the canonical
fixture document. An engine-side harness can replay this plan headlessly; the
plan itself renders nothing and says nothing about native output.

Usage:
  python3 -I -B tools/motion_history_plan.py --root .
  python3 -I -B tools/motion_history_plan.py --root . --engine-root ENGINE_CHECKOUT

--engine-root also checks the pinned reset reasons, engine fixture names and
frame constants against an engine checkout at the pinned revision.

Exit codes: 0 ok, 1 validation failed, 2 usage error.
"""

import hashlib
import json
import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib.diagnostics import SingleLineParser, printable  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402
from validators import motion  # noqa: E402


def build_plan(root, engine_root=None):
    if engine_root is not None:
        motion.verify_engine_contract(engine_root)
    fixtures = motion._load(root, motion.FIXTURES_PATH)
    exercised = motion.check_fixtures(fixtures, motion._reference_ids(root))
    motion.check_triggers(motion._load(root, motion.TRIGGERS_PATH), exercised)
    canonical = json.dumps(fixtures, sort_keys=True, separators=(",", ":"), default=str)
    plan = []
    for fixture in fixtures["fixtures"]:
        plan.append({
            "id": fixture["id"],
            "issue": fixture["issue"],
            "engine_reference": fixture["engine_reference"],
            "frames": [dict(state, resets=fixture["resets"][index])
                       for index, state in enumerate(motion.expand_fixture(fixture))],
        })
    return {
        "engine_revision": fixtures["engine_revision"],
        "fixtures_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "teleport_threshold_mm": fixtures["teleport_threshold_mm"],
        "fixtures": plan,
    }


def main(argv=None):
    parser = SingleLineParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True)
    parser.add_argument("--engine-root")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root) or (args.engine_root and not os.path.isdir(args.engine_root)):
        print("usage error: --root and --engine-root must be directories", file=sys.stderr)
        return 2
    try:
        plan = build_plan(args.root, args.engine_root)
    except (SchemaError, OSError, ValueError) as exc:
        print(printable(str(exc)), file=sys.stderr)
        return 1
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
