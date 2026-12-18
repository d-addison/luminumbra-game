"""Tests for tools/release_pack.py and tools/lumlib/packs.py."""

import contextlib
import copy
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import release_pack  # noqa: E402
from lumlib import packs  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402

# The published foliage-profiles-v1.0.0 release asset and the engine pin.
FOLIAGE_SHA256 = "ff2673de2bf553ac82afe0770b300d9edd76b1b11b958a4c4205bd20aa4b6f31"


def _spec(**changes):
    spec = {
        "schema": packs.SPEC_SCHEMA,
        "pack": "demo-tuning",
        "type": "tuning",
        "version": "1.2.0",
        "tag": "demo-tuning-v1.2.0",
        "archive": "demo-tuning-v1.2.0.tar.gz",
        "install_dir": "game-assets/demo/1.2.0",
        "manifest": "assets/demo/runtime-manifest.json",
        "members": [{"from": "content/demo/", "to": "data/common/demo/"}],
        "compatibility": {"asset_manifest": packs.ASSET_MANIFEST_SCHEMA, "engine_min": "0.3.3"},
    }
    spec.update(changes)
    return spec


class _Repo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        demo = self.root / "content/demo"
        (demo / "species").mkdir(parents=True)
        (demo / "palette.json").write_bytes(b'{"a": 1}\n')
        (demo / "species/b.json").write_bytes(b'{"id": "b"}\n')
        (self.root / "assets/demo").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write_spec(self, spec, name="assets/demo/pack.json"):
        (self.root / name).write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8",
                                      newline="\n")
        return name

    def commit_manifest(self, spec_path="assets/demo/pack.json"):
        _, pin, archive = release_pack.build_pin(self.root, spec_path)
        (self.root / "assets/demo/runtime-manifest.json").write_text(
            packs.manifest_text(pin), encoding="utf-8", newline="\n")
        return pin, archive


class CommittedPacks(unittest.TestCase):
    def test_committed_manifests_and_specs_check_clean(self):
        problems, count = release_pack.check(ROOT)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(count, 2)

    def test_foliage_rebuild_reproduces_the_published_archive(self):
        spec, pin, archive = release_pack.build_pin(ROOT, "assets/foliage/pack.json")
        self.assertEqual(hashlib.sha256(archive).hexdigest(), FOLIAGE_SHA256)
        self.assertEqual(pin["archive"]["sha256"], FOLIAGE_SHA256)
        self.assertEqual(spec["type"], "tuning")

    def test_tree_runtime_manifest_follows_the_installer_rules(self):
        pin = packs.load_pin(ROOT, "assets/tree-small-02/runtime-manifest.json")
        self.assertEqual(pin["install_dir"], "game-assets/tree-small-02/1.0.0")


class BuildAndVerify(_Repo):
    def test_build_is_reproducible_and_verifies(self):
        self.write_spec(_spec())
        pin, archive = self.commit_manifest()
        self.assertEqual([row["path"] for row in pin["files"]],
                         ["data/common/demo/palette.json", "data/common/demo/species/b.json"])
        _, again, second = release_pack.build_pin(self.root, "assets/demo/pack.json")
        self.assertEqual(archive, second)
        self.assertEqual(pin, again)
        packs.verify_archive(archive, pin)
        self.assertEqual(release_pack.check(self.root), ([], 1))

    def test_build_writes_archive_and_pin_into_a_new_directory(self):
        self.write_spec(_spec())
        out = self.root / "out"
        spec, pin = release_pack.build(self.root, "assets/demo/pack.json", out)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["demo-tuning-v1.2.0.tar.gz", "demo-tuning.pin.json"])
        self.assertTrue(pin["archive"]["url"].endswith("/demo-tuning-v1.2.0/demo-tuning-v1.2.0.tar.gz"))
        with self.assertRaisesRegex(SchemaError, "new or empty"):
            release_pack.build(self.root, "assets/demo/pack.json", out)

    def test_content_drift_is_reported_against_the_committed_manifest(self):
        self.write_spec(_spec())
        self.commit_manifest()
        (self.root / "content/demo/palette.json").write_bytes(b'{"a": 2}\n')
        problems, _ = release_pack.check(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("does not match a rebuild", problems[0])

    def test_tampered_archive_is_refused(self):
        self.write_spec(_spec())
        pin, archive = self.commit_manifest()
        broken = bytearray(archive)
        broken[-20] ^= 1
        with self.assertRaisesRegex(SchemaError, "differs from the pin"):
            packs.verify_archive(bytes(broken), pin)

    def _repinned(self, pin, archive):
        pin = copy.deepcopy(pin)
        pin["archive"]["size"] = len(archive)
        pin["archive"]["sha256"] = hashlib.sha256(archive).hexdigest()
        pin["archive"]["uncompressed_size"] = len(gzip.decompress(archive))
        return pin

    def test_unexpected_members_are_refused(self):
        self.write_spec(_spec())
        pin, _ = self.commit_manifest()
        files = {row["path"]: (self.root / "content/demo" /
                               row["path"].removeprefix("data/common/demo/")).read_bytes()
                 for row in pin["files"]}
        extra = packs.archive_bytes({**files, "data/common/demo/extra.json": b"{}\n"})
        with self.assertRaisesRegex(SchemaError, "unexpected archive member"):
            packs.verify_archive(extra, self._repinned(pin, extra))
        missing = packs.archive_bytes(dict(list(files.items())[:1]))
        with self.assertRaisesRegex(SchemaError, "missing required files"):
            packs.verify_archive(missing, self._repinned(pin, missing))

    def test_pax_headers_and_directory_members_are_refused(self):
        self.write_spec(_spec())
        pin, _ = self.commit_manifest()
        for make in ("pax", "dir"):
            raw = io.BytesIO()
            fmt = tarfile.PAX_FORMAT if make == "pax" else tarfile.USTAR_FORMAT
            with tarfile.TarFile(fileobj=raw, mode="w", format=fmt) as out:
                if make == "dir":
                    info = tarfile.TarInfo("data/common/demo")
                    info.type = tarfile.DIRTYPE
                    out.addfile(info)
                for row in pin["files"]:
                    data = (self.root / "content/demo" /
                            row["path"].removeprefix("data/common/demo/")).read_bytes()
                    info = tarfile.TarInfo(row["path"])
                    info.size = len(data)
                    if make == "pax":
                        info.pax_headers = {"comment": "x"}
                    out.addfile(info, io.BytesIO(data))
            archive = gzip.compress(raw.getvalue(), mtime=0)
            with self.subTest(make=make), self.assertRaisesRegex(SchemaError, "unexpected archive member"):
                packs.verify_archive(archive, self._repinned(pin, archive))


class SpecRefusals(_Repo):
    def assertRefused(self, spec, pattern):
        name = self.write_spec(spec)
        with self.assertRaisesRegex(SchemaError, pattern):
            packs.load_spec(self.root, name)

    def test_reserved_types_have_no_install_interface(self):
        for kind in ("preset", "save", "soundscape"):
            with self.subTest(kind=kind):
                self.assertRefused(_spec(type=kind), "reserved")
        self.assertRefused(_spec(type="mod"), "unknown pack type")

    def test_future_schema_and_unknown_keys_are_refused(self):
        self.assertRefused(_spec(schema="luminumbra.game.release-pack.v2"), "future schema")
        self.assertRefused(_spec(extra=1), "unknown key 'extra'")

    def test_identity_fields_must_agree(self):
        self.assertRefused(_spec(tag="demo-v1.2.0"), "tag must be")
        self.assertRefused(_spec(archive="demo-tuning-v1.2.0.zip"), "archive must be")
        self.assertRefused(_spec(install_dir="game-assets/demo/1.1.0"), "install_dir")
        self.assertRefused(_spec(install_dir="data/demo/1.2.0"), "install_dir")
        self.assertRefused(_spec(version="1.2"), "version")

    def test_member_paths_must_be_portable_and_unique(self):
        for rule, pattern in (
                ({"from": "content/demo/", "to": "data/../x/"}, "unsafe path"),
                ({"from": "content/demo/", "to": "data/CON/"}, "non-portable"),
                ({"from": "content/demo/", "to": "data\\x/"}, "unsafe path"),
                ({"from": "content/demo/", "to": "data/x"}, "both be files or directories"),
                ({"from": "tools/", "to": "data/x/"}, "content/ or assets/"),
                ({"from": "content/none/", "to": "data/x/"}, "missing directory")):
            with self.subTest(rule=rule):
                self.assertRefused(_spec(members=[rule]), pattern)
        twice = [{"from": "content/demo/palette.json", "to": "data/A.json"},
                 {"from": "content/demo/species/b.json", "to": "data/a.json"}]
        self.assertRefused(_spec(members=twice), "duplicate member")

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlinked_members_are_refused(self):
        try:
            os.symlink(self.root / "content/demo/palette.json", self.root / "content/demo/link.json")
        except OSError:
            self.skipTest("cannot create symlinks here")
        self.assertRefused(_spec(), "symlink")

    def test_compatibility_metadata_is_closed(self):
        self.assertRefused(_spec(compatibility={"asset_manifest": "other.v1", "engine_min": "0.3.3"}),
                           "asset_manifest")
        self.assertRefused(_spec(compatibility={"asset_manifest": packs.ASSET_MANIFEST_SCHEMA}),
                           "missing key 'engine_min'")
        self.assertRefused(_spec(compatibility={"asset_manifest": packs.ASSET_MANIFEST_SCHEMA,
                                                "engine_min": "0.3.3", "formats": ["b", "a"]}),
                           "sorted unique")


class PinRefusals(unittest.TestCase):
    def setUp(self):
        self.pin = packs.load_pin(ROOT, "assets/foliage/runtime-manifest.json")

    def assertRefused(self, pin, pattern):
        with self.assertRaisesRegex(SchemaError, pattern):
            packs.check_pin(pin)

    def test_release_url_must_be_on_this_repository(self):
        pin = copy.deepcopy(self.pin)
        pin["archive"]["url"] = "https://example.invalid/foliage.tar.gz"
        self.assertRefused(pin, "release asset of this repository")
        pin["archive"]["url"] = packs.RELEASE_PREFIX + "tag/foliage.zip"
        self.assertRefused(pin, r"\.tar\.gz")

    def test_file_rows_are_sorted_unique_and_bounded(self):
        pin = copy.deepcopy(self.pin)
        pin["files"].reverse()
        self.assertRefused(pin, "sorted")
        pin = copy.deepcopy(self.pin)
        pin["files"].append(dict(pin["files"][-1], path=pin["files"][-1]["path"].upper()))
        self.assertRefused(pin, "duplicate path")
        pin = copy.deepcopy(self.pin)
        pin["archive"]["uncompressed_size"] = 10
        self.assertRefused(pin, "exceed uncompressed_size")
        pin = copy.deepcopy(self.pin)
        pin["files"][0]["sha256"] = "0" * 63
        self.assertRefused(pin, "invalid sha256")

    def test_install_dir_names_the_version(self):
        pin = copy.deepcopy(self.pin)
        pin["version"] = "1.0.1"
        self.assertRefused(pin, "install_dir must end with the version")


class EngineComparison(unittest.TestCase):
    def _compare(self, packs_doc):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game-asset-packs.json"
            path.write_text(json.dumps({"schema": packs.ASSET_MANIFEST_SCHEMA, "packs": packs_doc}),
                            encoding="utf-8")
            return release_pack.compare_engine(ROOT, path)

    def test_matching_and_differing_engine_pins(self):
        pin = packs.load_pin(ROOT, "assets/foliage/runtime-manifest.json")
        self.assertEqual(self._compare({"foliage-profiles": pin}), ([], 1))
        changed = copy.deepcopy(pin)
        changed["files"][0]["size"] += 1
        problems, matched = self._compare({"foliage-profiles": changed})
        self.assertEqual(matched, 1)
        self.assertIn("differs from engine pin", problems[0])


class CommandLine(unittest.TestCase):
    def test_check_exit_code(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = release_pack.main(["--root", str(ROOT), "check"])
        self.assertEqual(code, 0, output.getvalue())
        self.assertIn("pack manifest(s) checked", output.getvalue())


if __name__ == "__main__":
    unittest.main()
