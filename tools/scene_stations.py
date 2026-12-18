#!/usr/bin/env python3
"""Distant-world scene stations as engine far-horizon station manifests.

Maps content/scenes/distant-world.json onto the engine
luminumbra.farlod_stations.v1 format read by the farlod_horizon_smoke QA
scenario (--station-manifest). One manifest covers one preset and seed.

Usage:
  python3 -I tools/scene_stations.py list [--root DIR]
  python3 -I tools/scene_stations.py emit --preset NAME [--seed N] [--root DIR] [-o OUT]
  python3 -I tools/scene_stations.py check MANIFEST_JSON [--preset NAME] [--seed N]

emit refuses while any row of that preset still has a null pose (poses come
only from native discovery). check validates any manifest, for example an
engine discovery stations.json, with the engine reader's rules.
Exit codes: 0 ok, 1 refused, 2 usage error.
"""

import argparse
import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib import stations  # noqa: E402
from lumlib.schema import SchemaError, load_json_file  # noqa: E402

SCENE_SET = "content/scenes/distant-world.json"
DEFAULT_SEED = 424242


def _scene_set(root):
    return load_json_file(os.path.join(os.path.abspath(root), *SCENE_SET.split("/")))


def _cmd_list(args):
    scene_set = _scene_set(args.root)
    for preset, seed in stations.worlds(scene_set):
        rows = stations.plan(scene_set, preset, seed)
        pending = sum(1 for _, _, pose in rows if pose is None)
        state = "ready" if not pending else "%d pending" % pending
        print("%s seed %d: %s (%s)" % (preset, seed, ", ".join("%s=%s" % (row_id, kind)
                                                              for row_id, kind, _ in rows), state))
    return 0


def _cmd_emit(args):
    raw = stations.manifest_bytes(stations.build_manifest(_scene_set(args.root), args.preset, args.seed))
    if args.output:
        with open(args.output, "xb") as handle:
            handle.write(raw)
    else:
        sys.stdout.write(raw.decode("utf-8"))
    return 0


def _cmd_check(args):
    with open(args.manifest, "rb") as handle:
        raw = handle.read(stations.MAX_MANIFEST_BYTES + 1)
    obj = stations.parse_manifest(raw, args.preset, args.seed)
    print("%s: ok (%s seed %d, %d stations)" % (args.manifest, obj["world_preset"], obj["seed"],
                                                 len(obj["stations"])))
    return 0


def _build_parser():
    parser = argparse.ArgumentParser(prog="scene_stations.py",
                                     description="Emit and check engine far-horizon station manifests.")
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="list scene-set worlds, station kinds and pose state")
    listing.add_argument("--root", default=".", help="repository root (default: current directory)")
    listing.set_defaults(func=_cmd_list)
    emit = sub.add_parser("emit", help="emit the manifest for one preset and seed")
    emit.add_argument("--root", default=".", help="repository root (default: current directory)")
    emit.add_argument("--preset", required=True, help="world preset name")
    emit.add_argument("--seed", type=int, default=DEFAULT_SEED, help="world seed (default: 424242)")
    emit.add_argument("-o", "--output", help="write to this new file instead of stdout")
    emit.set_defaults(func=_cmd_emit)
    check = sub.add_parser("check", help="validate a manifest with the engine reader's rules")
    check.add_argument("manifest", metavar="MANIFEST_JSON")
    check.add_argument("--preset", help="required world_preset")
    check.add_argument("--seed", type=int, help="required seed")
    check.set_defaults(func=_cmd_check)
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (stations.StationError, SchemaError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
