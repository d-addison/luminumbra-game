"""Tests for tools/canopy_v1_budget.py."""

import contextlib
import copy
import hashlib
import io
import json
import struct
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import canopy_v1_budget as budget  # noqa: E402

MANIFEST = REPO / "assets" / "tree-small-02" / "runtime-manifest.json"
DOC = REPO / "docs" / "canopy-conversion.md"
ROLES = ("trunk", "branches", "leaves")


def _run(argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = budget.main(argv)
    return code, out.getvalue(), err.getvalue()


def _mesh_path(stem, role, level):
    suffix = "" if level == 0 else ".lod%d" % level
    return "data/models/trees/%s_%s%s.lmesh" % (stem, role, suffix)


def _mesh_bytes(vertices, triangles):
    header = struct.pack("<4sII4f", b"LMSH", vertices, triangles * 3, 0.0, 1.0, 0.0, 2.0)
    return header + b"\0" * (32 * vertices + 12 * triangles)


class CanopyBudgetTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _write_json(self, name, data):
        path = self.dir / name
        path.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))
        return path

    def _synthetic_pack(self, counts, stem="fixture_tree", mutate_member=None):
        """Write an archive and runtime manifest; counts maps (role, level) to (vertices, triangles)."""
        members = {}
        for (role, level), (vertices, triangles) in counts.items():
            members[_mesh_path(stem, role, level)] = (_mesh_bytes(vertices, triangles), vertices, triangles)
        archive = self.dir / "pack.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for path, (data, _, _) in sorted(members.items()):
                if mutate_member is not None and path == mutate_member[0]:
                    data = mutate_member[1](data)
                info = tarfile.TarInfo(path)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        blob = archive.read_bytes()
        manifest = {
            "version": "1.0.0",
            "install_dir": "game-assets/fixture/1.0.0",
            "archive": {
                "url": "https://example.invalid/pack.tar.gz",
                "size": len(blob),
                "sha256": hashlib.sha256(blob).hexdigest(),
                "uncompressed_size": 0,
            },
            "files": [
                {
                    "path": path,
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "vertices": vertices,
                    "triangles": triangles,
                }
                for path, (data, vertices, triangles) in sorted(members.items())
            ],
        }
        return archive, self._write_json("manifest.json", manifest), manifest

    @staticmethod
    def _qualifying_counts():
        triangles = {0: (2000, 3000, 7000), 1: (1000, 1500, 3500), 2: (300, 500, 1200)}
        return {
            (role, level): (triangles[level][index] * 2, triangles[level][index])
            for level in range(3)
            for index, role in enumerate(ROLES)
        }

    def test_public_page_block_matches_manifest(self):
        code, _, err = _run(["--manifest", str(MANIFEST), "--check-doc", str(DOC)])
        self.assertEqual(code, 0, err)

    def test_published_pack_exceeds_every_mesh_cap(self):
        meshes = budget.mesh_entries("manifest", json.loads(MANIFEST.read_text(encoding="utf-8")))
        report = budget.build_report(meshes)
        self.assertEqual([level["triangles"] for level in report["levels"]], [116496, 90597, 74498])
        self.assertEqual([level["within_cap"] for level in report["levels"]], [False, False, False])
        self.assertFalse(report["qualified"])
        self.assertEqual(report["forest"]["average_triangles_per_tree"], 3750)
        self.assertEqual(report["forest"]["mesh_trees_within_budget"], 805)
        code, _, err = _run(["--manifest", str(MANIFEST), "--require-qualified"])
        self.assertEqual(code, 1)
        self.assertIn("mesh levels 0, 1, 2 exceed", err)

    def test_packs_file_selects_named_pack(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        packs = self._write_json(
            "packs.json",
            {"schema": "luminumbra.game.asset-packs.v1", "packs": {"tree-small-02-runtime": manifest}},
        )
        code, _, err = _run(["--manifest", str(packs), "--check-doc", str(DOC)])
        self.assertEqual(code, 0, err)
        code, _, err = _run(["--manifest", str(packs), "--pack", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("is not pinned", err)

    def test_qualifying_archive_is_measured_and_passes(self):
        archive, manifest, _ = self._synthetic_pack(self._qualifying_counts())
        code, out, err = _run(["--manifest", str(manifest), "--archive", str(archive), "--require-qualified", "--emit-json"])
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertTrue(report["qualified"])
        self.assertEqual(report["source"], "archive")
        self.assertEqual([level["triangles"] for level in report["levels"]], [12000, 6000, 2000])

    def test_archive_hash_mismatch_is_refused(self):
        archive, manifest_path, manifest = self._synthetic_pack(self._qualifying_counts())
        manifest["archive"]["sha256"] = "0" * 64
        manifest_path = self._write_json("manifest.json", manifest)
        code, _, err = _run(["--manifest", str(manifest_path), "--archive", str(archive)])
        self.assertEqual(code, 1)
        self.assertIn("pinned", err)

    def test_header_disagreeing_with_manifest_is_refused(self):
        counts = self._qualifying_counts()
        archive, manifest_path, manifest = self._synthetic_pack(counts)
        target = _mesh_path("fixture_tree", "leaves", 1)
        entry = next(item for item in manifest["files"] if item["path"] == target)
        entry["triangles"] -= 1
        manifest_path = self._write_json("manifest.json", manifest)
        code, _, err = _run(["--manifest", str(manifest_path), "--archive", str(archive)])
        self.assertEqual(code, 1)
        self.assertIn("header has", err)

    def test_corrupt_member_is_refused(self):
        target = _mesh_path("fixture_tree", "trunk", 0)

        def corrupt(data):
            return b"XXXX" + data[4:]

        counts = self._qualifying_counts()
        archive, manifest_path, manifest = self._synthetic_pack(counts, mutate_member=(target, corrupt))
        # The manifest pins the uncorrupted bytes, so the member hash check fires first.
        code, _, err = _run(["--manifest", str(manifest_path), "--archive", str(archive)])
        self.assertEqual(code, 1)
        self.assertIn("differs from the manifest", err)

    def test_missing_role_and_mixed_trees_are_refused(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        broken = copy.deepcopy(manifest)
        broken["files"] = [item for item in broken["files"] if not item["path"].endswith("trunk.lod2.lmesh")]
        code, _, err = _run(["--manifest", str(self._write_json("a.json", broken))])
        self.assertEqual(code, 1)
        self.assertIn("missing trunk mesh for level 2", err)
        mixed = copy.deepcopy(manifest)
        extra = copy.deepcopy(next(item for item in mixed["files"] if item["path"].endswith("trunk.lmesh")))
        extra["path"] = "data/models/trees/other_tree_trunk.lod2.lmesh"
        mixed["files"].append(extra)
        code, _, err = _run(["--manifest", str(self._write_json("b.json", mixed))])
        self.assertEqual(code, 1)
        self.assertIn("more than one tree", err)

    def test_stale_or_unmarked_doc_is_refused(self):
        stale = self.dir / "stale.md"
        text = DOC.read_text(encoding="utf-8").replace("| 0 | 9996 |", "| 0 | 9995 |")
        stale.write_bytes(text.encode("utf-8"))
        code, _, err = _run(["--manifest", str(MANIFEST), "--check-doc", str(stale)])
        self.assertEqual(code, 1)
        self.assertIn("stale", err)
        bare = self.dir / "bare.md"
        bare.write_bytes(b"# No block\n")
        code, _, err = _run(["--manifest", str(MANIFEST), "--check-doc", str(bare)])
        self.assertEqual(code, 1)
        self.assertIn("marker", err)

    def test_unreadable_inputs_are_usage_errors(self):
        code, _, _ = _run(["--manifest", str(self.dir / "absent.json")])
        self.assertEqual(code, 2)
        code, _, _ = _run(["--manifest", str(MANIFEST), "--archive", str(self.dir / "absent.tar.gz")])
        self.assertEqual(code, 2)

    def test_ratio_rounds_half_up_in_tenths(self):
        self.assertEqual(budget._ratio(116496, 12000), "9.7")
        self.assertEqual(budget._ratio(74498, 2000), "37.2")
        self.assertEqual(budget._ratio(12060, 12000), "1.0")


if __name__ == "__main__":
    unittest.main()
