#!/usr/bin/env python3
"""Capture or check engine compatibility fixtures (issue #5).

Runs the headless engine server for each case in two separate processes, each
with a fresh runtime root, normalises both smoke artifacts and requires them to
match before writing anything. Never starts the client.

Capture (writes docs/evidence/engine-compat):
    python3 -B tools/capture_engine_compat.py --server <luminumbra_server_app> \
        --engine-root <engine checkout> --engine-revision <40-hex sha> --work <scratch dir>

Check (compares a fresh capture against the committed fixtures, writes nothing):
    python3 -B tools/capture_engine_compat.py ... --check

The engine checkout must be at --engine-revision; the tool verifies this with git
when the checkout is a git work tree.
"""

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from lumlib import engine_compat as ec  # noqa: E402

# One case run is about a minute on a developer machine; this bounds a hung engine.
RUN_TIMEOUT_SECONDS = 900


def _fail(message):
    print("capture_engine_compat: %s" % message, file=sys.stderr)
    return 1


def _git_revision(engine_root):
    try:
        out = subprocess.run(["git", "-C", str(engine_root), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def _fresh_root(engine_root, root):
    """Build a runtime root: shared read-only data, copied presets, empty saves."""
    root.mkdir(parents=True)
    os.symlink(engine_root / "data", root / "data", target_is_directory=True)
    shutil.copytree(engine_root / "worlds" / "atlas", root / "worlds" / "atlas")
    (root / "worlds" / "saves").mkdir()


def _run_once(server, engine_root, case_id, slot_dir, systems_off):
    _fresh_root(engine_root, slot_dir / "root")
    artifact = slot_dir / "artifact.json"
    cmd = [str(server), "--root", str(slot_dir / "root"), "--artifact", str(artifact)]
    cmd += ec.resolve_arguments(case_id, str(systems_off))
    log = slot_dir / "server.log"
    with open(log, "wb") as handle:
        try:
            proc = subprocess.run(cmd, stdout=handle, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, cwd=str(slot_dir),
                                  timeout=RUN_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            raise ec.CompatError("%s: engine did not finish (log %s)" % (case_id, log)) from None
    if proc.returncode != 0:
        raise ec.CompatError("%s: engine exited %d (log %s)" % (case_id, proc.returncode, log))
    try:
        data = json.loads(artifact.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ec.CompatError("%s: unreadable artifact: %s" % (case_id, exc)) from None
    return ec.normalise(case_id, data)


def capture_case(server, engine_root, case_id, work, systems_off):
    """Run CASE_ID twice in separate processes; return the shared observation."""
    results = []
    for slot in ("a", "b"):
        slot_dir = work / case_id / slot
        if slot_dir.exists():
            raise ec.CompatError("%s already exists; use an empty --work directory" % slot_dir)
        results.append(_run_once(server, engine_root, case_id, slot_dir, systems_off))
    diffs = ec.compare(results[0], results[1])
    if diffs:
        raise ec.CompatError("%s: the two processes disagree:\n  %s"
                             % (case_id, "\n  ".join(diffs[:40])))
    return results[0]


def build_fixtures(args):
    engine_root = pathlib.Path(args.engine_root).resolve()
    server = pathlib.Path(args.server).resolve()
    work = pathlib.Path(args.work).resolve()
    if not ec.HEX40.match(args.engine_revision):
        raise ec.CompatError("--engine-revision must be a full 40-character lowercase sha")
    actual = _git_revision(engine_root)
    if actual is not None and actual != args.engine_revision:
        raise ec.CompatError("engine checkout is at %s, not %s" % (actual, args.engine_revision))
    if not server.is_file():
        raise ec.CompatError("no server binary at %s" % server)
    work.mkdir(parents=True, exist_ok=True)
    systems_off = work / "systems-off.json"
    systems_off.write_bytes(ec.canonical_bytes(ec.all_sim_off_config()))

    files = {}
    schema_bytes = (engine_root / ec.CONFIG_SOURCE).read_bytes()
    files[ec.CONFIG_NAME] = ec.canonical_bytes(
        ec.config_positions(schema_bytes, args.engine_revision))
    cases = args.cases or sorted(ec.CASES)
    for case_id in cases:
        if case_id not in ec.CASES:
            raise ec.CompatError("unknown case %s (known: %s)"
                                 % (case_id, ", ".join(sorted(ec.CASES))))
        print("capturing %s" % case_id, flush=True)
        observed = capture_case(server, engine_root, case_id, work, systems_off)
        files[case_id + ".json"] = ec.canonical_bytes(
            ec.run_fixture(case_id, args.engine_revision, observed))
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", required=True, help="luminumbra_server_app binary")
    parser.add_argument("--engine-root", required=True, help="engine checkout (runtime data)")
    parser.add_argument("--engine-revision", required=True, help="engine commit sha")
    parser.add_argument("--work", required=True, help="empty scratch directory")
    parser.add_argument("--out", default=None, help="fixture directory (default: %s)"
                        % ec.FIXTURE_DIR)
    parser.add_argument("--cases", nargs="*", help="subset of cases to check (default: all)")
    parser.add_argument("--check", action="store_true",
                        help="compare with the committed fixtures instead of writing")
    args = parser.parse_args(argv)
    if args.cases and not args.check:
        # Every fixture in the index comes from one engine revision.
        return _fail("--cases is only allowed with --check; a capture writes every case")
    out = pathlib.Path(args.out) if args.out else \
        pathlib.Path(__file__).resolve().parent.parent / ec.FIXTURE_DIR
    try:
        files = build_fixtures(args)
    except (ec.CompatError, OSError) as exc:
        return _fail(str(exc))

    if args.check:
        drift = []
        for name in sorted(files):
            path = out / name
            try:
                expected = json.loads(path.read_text(encoding="ascii"))
            except (OSError, ValueError) as exc:
                drift.append("%s: %s" % (name, exc))
                continue
            got = json.loads(files[name].decode("ascii"))
            # Only the observations matter when checking a different engine revision.
            expected.pop("engine", None)
            got.pop("engine", None)
            drift += ["%s: %s" % (name, d) for d in ec.compare(expected, got, "fixture")]
        if drift:
            print("engine compatibility drift:\n  " + "\n  ".join(drift[:200]))
            return 1
        print("engine compatibility ok (%d fixtures)" % len(files))
        return 0

    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / name).write_bytes(data)
    (out / ec.INDEX_NAME).write_bytes(
        ec.canonical_bytes(ec.index_document(args.engine_revision, files)))
    print("wrote %d fixtures to %s" % (len(files) + 1, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
