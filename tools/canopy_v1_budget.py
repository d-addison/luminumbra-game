#!/usr/bin/env python3
"""Account a published tree pack against the engine's luminumbra.canopy.v1 caps.

The engine's canopy contract (engine docs/parts-library.md, "Canopy
qualification") caps the full-tree triangle count, summed over the trunk,
branches and leaves roles, at 12,000 / 6,000 / 2,000 triangles for mesh levels
0 to 2, followed by one two-triangle impostor quad. The engine's forest gate
holds a pinned 16,000-tree stand at no more than 60 million triangles and 24
draws.

This tool reads the triangle and vertex counts of a tree pack's nine `.lmesh`
members and reports them against those caps. All figures are deterministic
counts; no timing or GPU measurement is involved.

Counts come from the runtime manifest. With --archive the published archive
is verified against the manifest pin (size and sha256, then each mesh member's
size and sha256) and the counts are measured again from each `.lmesh` header,
which must agree with the manifest.

--manifest accepts either a game runtime manifest (for example
assets/tree-small-02/runtime-manifest.json) or the engine's
config/game-asset-packs.json, from which --pack selects one pack.

Exit status: 0 when every check passes, 1 when a check fails, 2 for usage
errors (bad arguments or unreadable inputs). Problems are printed to stderr as
"PATH: reason" lines. A pack that exceeds the caps is reported, not refused,
unless --require-qualified is given.
"""

import argparse
import hashlib
import json
import re
import struct
import sys
import tarfile
from pathlib import Path

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib import schema  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = REPO / "assets" / "tree-small-02" / "runtime-manifest.json"
DEFAULT_PACK = "tree-small-02-runtime"
PACKS_SCHEMA = "luminumbra.game.asset-packs.v1"

# Engine src/luminumbra_client/rendering/Canopy.cpp, Canopy::CheckLevels.
LEVEL_CAPS = (12000, 6000, 2000)
IMPOSTOR_TRIANGLES = 2
# Engine test/rendering/forest_perf_budget_test.cpp.
FOREST_TREES = 16000
FOREST_TRIANGLE_BUDGET = 60000000
FOREST_DRAW_BUDGET = 24
ROLES = ("trunk", "branches", "leaves")

# Engine src/luminumbra_client/rendering/Mesh.cpp, LMeshHeader.
LMESH_MAGIC = b"LMSH"
LMESH_HEADER = struct.Struct("<4sII4f")
VERTEX_BYTES = 32
INDEX_BYTES = 4

MAX_COUNT = 2**31 - 1
MAX_ARCHIVE_BYTES = 1 << 30

BEGIN_MARKER = "<!-- canopy-v1:begin -->"
END_MARKER = "<!-- canopy-v1:end -->"

_MESH_RE = re.compile(r"data/models/trees/([a-z0-9_]+?)_(trunk|branches|leaves)(?:\.lod([12]))?\.lmesh")
_SHA_RE = re.compile(r"[0-9a-f]{64}")


class CheckError(Exception):
    """A failed check, reported as one or more 'PATH: reason' lines."""

    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = list(problems)


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_COUNT


def _is_sha256(value):
    return isinstance(value, str) and _SHA_RE.fullmatch(value) is not None


def select_pack(label, document, pack):
    """Return the runtime manifest object from a runtime manifest or a packs file."""
    if not isinstance(document, dict):
        raise CheckError(["%s: manifest root must be an object" % label])
    if document.get("schema") == PACKS_SCHEMA:
        packs = document.get("packs")
        if not isinstance(packs, dict) or pack not in packs:
            raise CheckError(["%s: pack %r is not pinned" % (label, pack)])
        return packs[pack]
    if "schema" in document:
        raise CheckError(["%s: unsupported schema %r" % (label, document["schema"])])
    return document


def mesh_entries(label, manifest):
    """Return {(role, level): entry} for the nine pinned tree meshes."""
    problems = []
    if not isinstance(manifest, dict):
        raise CheckError(["%s: pack entry must be an object" % label])
    archive = manifest.get("archive")
    if not isinstance(archive, dict) or not _is_count(archive.get("size")):
        problems.append("%s: archive.size must be a non-negative integer" % label)
    elif not _is_sha256(archive.get("sha256")):
        problems.append("%s: archive.sha256 must be 64 lowercase hex digits" % label)
    files = manifest.get("files")
    if not isinstance(files, list):
        raise CheckError(problems + ["%s: files must be a list" % label])
    meshes = {}
    stems = set()
    for index, entry in enumerate(files):
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            problems.append("%s: files[%d] must be an object with a string path" % (label, index))
            continue
        path = entry["path"]
        if not path.endswith(".lmesh"):
            continue
        match = _MESH_RE.fullmatch(path)
        if match is None:
            problems.append("%s: %s is not a tree role mesh" % (label, path))
            continue
        stems.add(match.group(1))
        key = (match.group(2), int(match.group(3) or 0))
        if key in meshes:
            problems.append("%s: %s duplicates role %s level %d" % (label, path, key[0], key[1]))
            continue
        bad = [field for field in ("size", "vertices", "triangles") if not _is_count(entry.get(field))]
        for field in bad:
            problems.append("%s: %s must be a non-negative integer" % (path, field))
        if not _is_sha256(entry.get("sha256")):
            problems.append("%s: sha256 must be 64 lowercase hex digits" % path)
            bad.append("sha256")
        if not bad:
            meshes[key] = entry
    if len(stems) > 1:
        problems.append("%s: meshes name more than one tree: %s" % (label, ", ".join(sorted(stems))))
    for role in ROLES:
        for level in range(len(LEVEL_CAPS)):
            if (role, level) not in meshes and not problems:
                problems.append("%s: missing %s mesh for level %d" % (label, role, level))
    if problems:
        raise CheckError(problems)
    return meshes


def _read_member(archive, name, limit):
    member = archive.getmember(name)
    if not member.isreg() or member.size > limit:
        raise CheckError(["%s: archive member is not a bounded regular file" % name])
    handle = archive.extractfile(member)
    if handle is None:
        raise CheckError(["%s: archive member is unreadable" % name])
    return handle.read(limit + 1)


def _archive_digest(archive_path, pin):
    label = str(archive_path)
    try:
        size = archive_path.stat().st_size
    except OSError as exc:
        raise CheckError(["%s: cannot read (%s)" % (label, exc.strerror)]) from None
    if size != pin["size"] or size > MAX_ARCHIVE_BYTES:
        raise CheckError(["%s: size %d, pinned %d" % (label, size, pin["size"])])
    digest = hashlib.sha256()
    with archive_path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != pin["sha256"]:
        raise CheckError(["%s: sha256 %s, pinned %s" % (label, digest.hexdigest(), pin["sha256"])])


def _measure_member(archive, entry):
    """Return (vertices, triangles) from one verified mesh member, or a problem string."""
    path = entry["path"]
    try:
        data = _read_member(archive, path, entry["size"])
    except KeyError:
        return "%s: not in the archive" % path
    except CheckError as exc:
        return exc.problems[0]
    if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
        return "%s: member size or sha256 differs from the manifest" % path
    if len(data) < LMESH_HEADER.size:
        return "%s: shorter than the mesh header" % path
    magic, vertices, indices = LMESH_HEADER.unpack_from(data)[:3]
    expected = LMESH_HEADER.size + VERTEX_BYTES * vertices + INDEX_BYTES * indices
    if magic != LMESH_MAGIC or indices % 3 or len(data) != expected:
        return "%s: invalid mesh header or size" % path
    triangles = indices // 3
    if (vertices, triangles) != (entry["vertices"], entry["triangles"]):
        return "%s: header has %d vertices and %d triangles, manifest %d and %d" % (
            path,
            vertices,
            triangles,
            entry["vertices"],
            entry["triangles"],
        )
    return vertices, triangles


def measure_archive(archive_path, manifest, meshes):
    """Verify the archive pin and return {(role, level): (vertices, triangles)} from the headers."""
    _archive_digest(archive_path, manifest["archive"])
    problems = []
    measured = {}
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            for key, entry in sorted(meshes.items()):
                result = _measure_member(archive, entry)
                if isinstance(result, str):
                    problems.append(result)
                else:
                    measured[key] = result
    except (tarfile.TarError, OSError, EOFError) as exc:
        problems.append("%s: cannot read archive (%s)" % (archive_path, exc.__class__.__name__))
    if problems:
        raise CheckError(problems)
    return measured


def build_report(meshes):
    levels = []
    for level, cap in enumerate(LEVEL_CAPS):
        roles = {role: meshes[(role, level)]["triangles"] for role in ROLES}
        total = sum(roles.values())
        levels.append(
            {
                "level": level,
                "roles": roles,
                "vertices": sum(meshes[(role, level)]["vertices"] for role in ROLES),
                "triangles": total,
                "cap": cap,
                "within_cap": total <= cap,
                "forest_triangles": total * FOREST_TREES,
            }
        )
    cheapest = min(level["triangles"] for level in levels)
    return {
        "levels": levels,
        "impostor_triangles": IMPOSTOR_TRIANGLES,
        "qualified": all(level["within_cap"] for level in levels),
        "forest": {
            "trees": FOREST_TREES,
            "triangle_budget": FOREST_TRIANGLE_BUDGET,
            "draw_budget": FOREST_DRAW_BUDGET,
            "average_triangles_per_tree": FOREST_TRIANGLE_BUDGET // FOREST_TREES,
            "cheapest_mesh_level_triangles": cheapest,
            "mesh_trees_within_budget": FOREST_TRIANGLE_BUDGET // cheapest if cheapest else None,
        },
    }


def _ratio(total, cap):
    # Tenths, rounded half up, in integer arithmetic.
    tenths = (total * 20 + cap) // (cap * 2)
    return "%d.%d" % divmod(tenths, 10)


def render_doc_block(report):
    lines = [
        "| Level | Trunk | Branches | Leaves | Full tree | Cap | Over cap | 16,000 trees at this level |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for level in report["levels"]:
        roles = level["roles"]
        over = "no" if level["within_cap"] else "%sx" % _ratio(level["triangles"], level["cap"])
        lines.append(
            "| %d | %d | %d | %d | %d | %d | %s | %d |"
            % (
                level["level"],
                roles["trunk"],
                roles["branches"],
                roles["leaves"],
                level["triangles"],
                level["cap"],
                over,
                level["forest_triangles"],
            )
        )
    lines.append(
        "| 3 (impostor) | | | | %d | %d | no | %d |"
        % (report["impostor_triangles"], IMPOSTOR_TRIANGLES, IMPOSTOR_TRIANGLES * FOREST_TREES)
    )
    forest = report["forest"]
    lines.append("")
    lines.append("- Qualifies under `luminumbra.canopy.v1`: %s." % ("yes" if report["qualified"] else "no"))
    lines.append(
        "- Forest gate: %d trees, at most %d triangles (%d per tree on average) and %d draws."
        % (forest["trees"], forest["triangle_budget"], forest["average_triangles_per_tree"], forest["draw_budget"])
    )
    lines.append(
        "- At its cheapest mesh level (%d triangles) the gate admits at most %d mesh trees."
        % (forest["cheapest_mesh_level_triangles"], forest["mesh_trees_within_budget"])
    )
    return "\n".join(lines) + "\n"


def check_doc(path, block):
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ["%s: cannot read (%s)" % (path, exc.__class__.__name__)]
    lines = text.split("\n")
    begins = [index for index, line in enumerate(lines) if line == BEGIN_MARKER]
    ends = [index for index, line in enumerate(lines) if line == END_MARKER]
    if len(begins) != 1 or len(ends) != 1:
        return ["%s: expected exactly one %s and one %s marker" % (path, BEGIN_MARKER, END_MARKER)]
    if ends[0] <= begins[0]:
        return ["%s: end marker precedes begin marker" % path]
    found = "\n".join(lines[begins[0] + 1 : ends[0]]) + "\n"
    if found != block:
        return ["%s: canopy v1 block is stale; regenerate it with --emit-doc-block" % path]
    return []


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Account a tree pack's mesh levels against the luminumbra.canopy.v1 caps."
    )
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST), help="runtime manifest or packs JSON")
    parser.add_argument("--pack", default=DEFAULT_PACK, help="pack name when --manifest is a packs file")
    parser.add_argument("--archive", help="published archive to verify and measure")
    parser.add_argument("--emit-doc-block", action="store_true", help="print the generated markdown block")
    parser.add_argument("--emit-json", action="store_true", help="print the report as JSON")
    parser.add_argument("--check-doc", metavar="PATH", help="compare PATH's canopy v1 block with the report")
    parser.add_argument(
        "--require-qualified", action="store_true", help="fail when any mesh level exceeds its cap"
    )
    return parser


def _report_problems(problems):
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1


def main(argv=None):
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    manifest_path = Path(args.manifest)
    try:
        manifest_path.read_bytes()
    except OSError as exc:
        print("%s: cannot read (%s)" % (manifest_path, exc.strerror), file=sys.stderr)
        return 2
    if args.archive is not None and not Path(args.archive).is_file():
        print("%s: cannot read (not a regular file)" % args.archive, file=sys.stderr)
        return 2
    try:
        document = schema.load_json_file(manifest_path)
        manifest = select_pack(str(manifest_path), document, args.pack)
        meshes = mesh_entries(str(manifest_path), manifest)
        if args.archive is not None:
            measure_archive(Path(args.archive), manifest, meshes)
    except (SchemaError, RecursionError) as exc:
        return _report_problems(["%s: %s" % (manifest_path, exc)])
    except CheckError as exc:
        return _report_problems(exc.problems)

    report = build_report(meshes)
    report["source"] = "archive" if args.archive is not None else "manifest"
    if args.emit_json:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if args.emit_doc_block:
        sys.stdout.flush()
        sys.stdout.buffer.write(render_doc_block(report).encode("utf-8"))
        sys.stdout.buffer.flush()
    if args.check_doc:
        problems = check_doc(args.check_doc, render_doc_block(report))
        if problems:
            return _report_problems(problems)
    if args.require_qualified and not report["qualified"]:
        over = ", ".join(str(level["level"]) for level in report["levels"] if not level["within_cap"])
        return _report_problems(["%s: mesh levels %s exceed the canopy v1 caps" % (manifest_path, over)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
