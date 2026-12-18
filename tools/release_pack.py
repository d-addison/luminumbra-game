#!/usr/bin/env python3
"""Build and check game release packs for the engine's verified installer.

Usage:
  python3 -I -B tools/release_pack.py check [--root DIR]
      Validate every assets/*/runtime-manifest.json against the installer's
      rules, and rebuild every assets/*/pack.json in memory: the rebuilt pin
      must equal the committed manifest byte for byte.
  python3 -I -B tools/release_pack.py build SPEC --out DIR [--root DIR]
      Write <archive>.tar.gz and <pack>.pin.json into DIR, a new directory.
      The pin is the entry to copy into the committed manifest and, after the
      release asset is published, into the engine's config/game-asset-packs.json.
  python3 -I -B tools/release_pack.py verify-archive MANIFEST ARCHIVE [--root DIR]
      Check archive bytes against a committed manifest with the installer's
      member, size, digest and expansion rules.
  python3 -I -B tools/release_pack.py compare-engine PINS [--root DIR]
      Compare committed manifests with an engine config/game-asset-packs.json.
      Every pack pinned by both sides must match exactly.

See docs/pack-distribution.md. Exit codes: 0 ok; 1 a check failed; 2 usage.
Failures print one "PATH: reason" line each.
"""

import argparse
import os
import sys
from pathlib import Path

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib import packs  # noqa: E402
from lumlib.diagnostics import printable  # noqa: E402
from lumlib.schema import SchemaError, load_json_bytes  # noqa: E402

MANIFEST_NAME = "runtime-manifest.json"
SPEC_NAME = "pack.json"


def _assets(root, name):
    base = Path(root) / "assets"
    if not base.is_dir():
        return []
    return sorted(p.relative_to(root).as_posix() for p in base.glob("*/" + name))


def build_pin(root, spec_path):
    spec, files = packs.load_spec(root, spec_path)
    archive = packs.archive_bytes(files)
    pin = packs.pin_for(spec, files, archive)
    packs.check_pin(pin, spec_path)
    packs.verify_archive(archive, pin, spec_path)
    return spec, pin, archive


def check(root):
    problems = []
    manifests = _assets(root, MANIFEST_NAME)
    for manifest in manifests:
        try:
            packs.load_pin(root, manifest)
        except SchemaError as exc:
            problems.append(str(exc))
    for spec_path in _assets(root, SPEC_NAME):
        try:
            spec, pin, _ = build_pin(root, spec_path)
            expected = Path(spec_path).parent.as_posix() + "/" + MANIFEST_NAME
            if spec["manifest"] != expected:
                raise SchemaError(f"{spec_path}: manifest must be {expected}")
            committed = (Path(root) / spec["manifest"]).read_bytes()
            if committed != packs.manifest_text(pin).encode("utf-8"):
                raise SchemaError(f"{spec['manifest']}: does not match a rebuild of {spec_path}")
        except (SchemaError, OSError) as exc:
            problems.append(str(exc))
    return problems, len(manifests)


def build(root, spec_path, out):
    out = Path(out)
    if out.exists() and (out.is_symlink() or not out.is_dir() or any(out.iterdir())):
        raise SchemaError(f"{out.as_posix()}: --out must be a new or empty directory")
    spec, pin, archive = build_pin(root, spec_path)
    out.mkdir(parents=True, exist_ok=True)
    (out / spec["archive"]).write_bytes(archive)
    (out / f"{spec['pack']}.pin.json").write_text(packs.manifest_text(pin), encoding="utf-8",
                                                    newline="\n")
    return spec, pin


def verify_file(root, manifest, archive):
    pin = packs.load_pin(root, manifest)
    path = Path(archive)
    if path.is_symlink() or not path.is_file():
        raise SchemaError(f"{archive}: missing regular archive file")
    if path.stat().st_size != pin["archive"]["size"]:
        raise SchemaError(f"{path.name}: archive size differs from the pin")
    packs.verify_archive(path.read_bytes(), pin, path.name)
    return pin


def compare_engine(root, pins_path):
    path = Path(pins_path)
    document = load_json_bytes(path.read_bytes(), path.name, max_bytes=1024 * 1024)
    if not isinstance(document, dict) or document.get("schema") != packs.ASSET_MANIFEST_SCHEMA:
        raise SchemaError(f"{path.name}: schema must be {packs.ASSET_MANIFEST_SCHEMA}")
    engine = document.get("packs")
    if not isinstance(engine, dict):
        raise SchemaError(f"{path.name}: missing packs object")
    problems, matched = [], 0
    by_url = {}
    for name, pin in engine.items():
        if isinstance(pin, dict) and isinstance(pin.get("archive"), dict):
            by_url[pin["archive"].get("url")] = (name, pin)
    for manifest in _assets(root, MANIFEST_NAME):
        pin = packs.load_pin(root, manifest)
        found = by_url.get(pin["archive"]["url"])
        if found is None:
            continue
        matched += 1
        if found[1] != pin:
            problems.append(f"{manifest}: differs from engine pin {found[0]!r}")
    return problems, matched


def _parser():
    parser = argparse.ArgumentParser(description="Build and check game release packs.")
    parser.add_argument("--root", default=".", help="game repository root (default: .)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    p = sub.add_parser("build")
    p.add_argument("spec")
    p.add_argument("--out", required=True)
    p = sub.add_parser("verify-archive")
    p.add_argument("manifest")
    p.add_argument("archive")
    p = sub.add_parser("compare-engine")
    p.add_argument("pins")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: --root {printable(args.root)} is not a directory")
        return 2
    try:
        if args.command == "check":
            problems, count = check(root)
            for problem in problems:
                print(printable(problem))
            if problems:
                return 1
            print(f"ok: {count} pack manifest(s) checked")
        elif args.command == "build":
            spec, pin = build(root, args.spec, args.out)
            print(f"built {spec['archive']} sha256 {pin['archive']['sha256']}")
        elif args.command == "verify-archive":
            pin = verify_file(root, args.manifest, args.archive)
            print(f"ok: archive matches {pin['install_dir']}")
        else:
            problems, matched = compare_engine(root, args.pins)
            for problem in problems:
                print(printable(problem))
            if problems:
                return 1
            print(f"ok: {matched} pack(s) match the engine pins")
    except (SchemaError, OSError) as exc:
        print(printable(str(exc)))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
