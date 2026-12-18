"""Validation for the engine compatibility fixtures in docs/evidence/engine-compat.

The fixtures are written by tools/capture_engine_compat.py. This module checks
their shape and internal consistency: canonical encoding, case definitions,
observation digests, run-versus-replay agreement, the absence of wall-clock and
local-path data, and an index that binds every fixture to one engine revision.
It does not run the engine; tools/capture_engine_compat.py --check does that.
"""

import json
import os
import posixpath
import re

from lumlib import engine_compat as ec

_RUN_KEYS = {"schema", "case", "pins", "engine", "producer", "kind", "arguments",
             "processes_compared", "observed", "observed_sha256"}
_CONFIG_KEYS = {"schema", "engine", "source", "source_sha256", "hash_order", "keys", "params"}
_INDEX_KEYS = {"schema", "engine", "fixtures"}
_ENGINE_KEYS = {"repository", "revision"}
_LOCAL_PATH = re.compile(r"(^/|^[A-Za-z]:[\\/]|^\\\\|^~)")
_HASH = re.compile(r"[0-9a-f]{16}\Z")


def _in_fixture_dir(path):
    return posixpath.dirname(path) == ec.FIXTURE_DIR


def _canonical(path, ctx):
    if ctx.raw is None:
        return []
    try:
        decoded = json.loads(ctx.raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return ["%s: not ASCII JSON" % path]
    if ec.canonical_bytes(decoded) != ctx.raw:
        return ["%s: not in canonical form (sorted keys, two-space indent, final newline); "
                "regenerate it with tools/capture_engine_compat.py" % path]
    return []


def _engine(path, obj):
    engine = obj.get("engine")
    if not isinstance(engine, dict) or set(engine) != _ENGINE_KEYS:
        return ["%s: engine must have exactly repository and revision" % path]
    problems = []
    if engine["repository"] != ec.ENGINE_REPOSITORY:
        problems.append("%s: engine.repository must be %s" % (path, ec.ENGINE_REPOSITORY))
    if not isinstance(engine["revision"], str) or not ec.HEX40.match(engine["revision"]):
        problems.append("%s: engine.revision must be a 40-character lowercase sha" % path)
    return problems


def _scan(path, value, where, problems):
    """Refuse wall-clock members, floating-point numbers and local paths."""
    if isinstance(value, dict):
        for key, item in value.items():
            if ec.is_timing_key(key):
                problems.append("%s: %s.%s is a wall-clock measurement" % (path, where, key))
            _scan(path, item, "%s.%s" % (where, key), problems)
    elif isinstance(value, list):
        for n, item in enumerate(value):
            _scan(path, item, "%s[%d]" % (where, n), problems)
    elif isinstance(value, str):
        if _LOCAL_PATH.search(value) or "\\" in value:
            problems.append("%s: %s looks like a local path" % (path, where))
    elif isinstance(value, float) or type(value).__name__ == "Decimal":
        problems.append("%s: %s is a fractional number; fixtures store those as strings"
                        % (path, where))


def _observed_digest(path, ctx):
    if ctx.raw is None:
        return None
    try:
        return ec.sha256_hex(ec.canonical_bytes(json.loads(ctx.raw.decode("ascii"))["observed"]))
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        return None


def validate_run(path, obj, ctx):
    problems = _canonical(path, ctx)
    if set(obj) != _RUN_KEYS:
        return problems + ["%s: members must be exactly %s" % (path, ", ".join(sorted(_RUN_KEYS)))]
    problems += _engine(path, obj)
    if not _in_fixture_dir(path):
        problems.append("%s: engine compatibility fixtures live in %s" % (path, ec.FIXTURE_DIR))
    case = obj["case"]
    if case not in ec.CASES:
        return problems + ["%s: unknown case %r" % (path, case)]
    if posixpath.basename(path) != case + ".json":
        problems.append("%s: file name must be %s.json" % (path, case))
    if obj["pins"] != ec.CASES[case]["pins"]:
        problems.append("%s: pins differs from the case definition" % path)
    if obj["arguments"] != ec.case_arguments(case):
        problems.append("%s: arguments differ from the case definition" % path)
    if obj["kind"] != ec.CASES[case]["kind"]:
        problems.append("%s: kind must be %s" % (path, ec.CASES[case]["kind"]))
    if obj["producer"] != ec.PRODUCER:
        problems.append("%s: producer must be %s" % (path, ec.PRODUCER))
    if obj["processes_compared"] != 2:
        problems.append("%s: processes_compared must be 2" % path)
    digest = obj["observed_sha256"]
    if not isinstance(digest, str) or not ec.HEX64.match(digest):
        problems.append("%s: observed_sha256 must be a sha256" % path)
    else:
        recomputed = _observed_digest(path, ctx)
        if recomputed is not None and recomputed != digest:
            problems.append("%s: observed_sha256 does not match observed" % path)
    observed = obj["observed"]
    if not isinstance(observed, dict):
        return problems + ["%s: observed must be an object" % path]
    _scan(path, observed, "observed", problems)
    kind = ec.CASES[case]["kind"]
    if observed.get("schema") != ec.ARTIFACT_SCHEMAS[kind]:
        problems.append("%s: observed.schema must be %s" % (path, ec.ARTIFACT_SCHEMAS[kind]))
    if kind == "smoke":
        problems += _check_smoke(path, observed)
    elif kind == "continuation":
        problems += ["%s: observed: %s" % (path, p) for p in ec.continuation_problems(observed)]
    else:
        for flag in ec.HEAVY_FLAGS:
            if observed.get(flag) is not True:
                problems.append("%s: observed.%s must be true" % (path, flag))
    return problems


def _check_smoke(path, observed):
    problems = []
    for flag in ("deterministic", "passed", "sub_hashes_match"):
        if observed.get(flag) is not True:
            problems.append("%s: observed.%s must be true" % (path, flag))
    world = observed.get("world_hash")
    if not isinstance(world, str) or not _HASH.match(world):
        problems.append("%s: observed.world_hash must be 16 lowercase hex digits" % path)
    if observed.get("world_hash_replay") != world:
        problems.append("%s: observed.world_hash_replay differs from world_hash" % path)
    subs = observed.get("sub_hashes")
    if not isinstance(subs, dict) or not subs:
        problems.append("%s: observed.sub_hashes must be a non-empty object" % path)
    elif observed.get("sub_hashes_replay") != subs:
        problems.append("%s: observed.sub_hashes_replay differs from sub_hashes" % path)
    runs = observed.get("runs")
    if not isinstance(runs, list) or len(runs) != 2 or \
            not all(isinstance(r, dict) for r in runs):
        problems.append("%s: observed.runs must hold the run and its replay" % path)
    else:
        for n, run in enumerate(runs):
            if run.get("world_hash") != world:
                problems.append("%s: observed.runs[%d].world_hash differs" % (path, n))
            if run.get("ok") is not True:
                problems.append("%s: observed.runs[%d].ok must be true" % (path, n))
    budget = observed.get("sim_budget")
    if budget is not None:
        if not isinstance(budget, dict) or budget.get("work_replay_match") is not True:
            problems.append("%s: observed.sim_budget.work_replay_match must be true" % path)
    for trace in ("availability_trace", "water_hash_trace"):
        if trace in observed and observed.get(trace + "_match") is not True:
            problems.append("%s: observed.%s_match must be true" % (path, trace))
    return problems


def validate_config(path, obj, ctx):
    problems = _canonical(path, ctx)
    if set(obj) != _CONFIG_KEYS:
        return problems + ["%s: members must be exactly %s"
                           % (path, ", ".join(sorted(_CONFIG_KEYS)))]
    problems += _engine(path, obj)
    if path != posixpath.join(ec.FIXTURE_DIR, ec.CONFIG_NAME):
        problems.append("%s: the configuration fixture is %s/%s"
                        % (path, ec.FIXTURE_DIR, ec.CONFIG_NAME))
    if obj["source"] != ec.CONFIG_SOURCE:
        problems.append("%s: source must be %s" % (path, ec.CONFIG_SOURCE))
    if not isinstance(obj["source_sha256"], str) or not ec.HEX64.match(obj["source_sha256"]):
        problems.append("%s: source_sha256 must be a sha256" % path)
    keys, params = obj["keys"], obj["params"]
    if not isinstance(keys, list) or not isinstance(params, list):
        return problems + ["%s: keys and params must be arrays" % path]
    names, hashed = [], []
    for n, key in enumerate(keys):
        if not isinstance(key, dict) or set(key) != {"position", "key", "residency",
                                                     "proposed_owner"}:
            problems.append("%s: keys[%d] is malformed" % (path, n))
            continue
        if key["position"] != n:
            problems.append("%s: keys[%d].position must be %d" % (path, n, n))
        name = key["key"]
        names.append(name)
        section, _, short = name.partition(".") if isinstance(name, str) else ("", "", "")
        if section not in ("sim", "render") or not short:
            problems.append("%s: keys[%d].key must be sim.* or render.*" % (path, n))
            continue
        if key["residency"] not in ("hashed", "excluded"):
            problems.append("%s: keys[%d].residency must be hashed or excluded" % (path, n))
        elif (key["residency"] == "hashed") != (section == "sim"):
            problems.append("%s: keys[%d]: only sim keys are hashed" % (path, n))
        if key["residency"] == "hashed":
            hashed.append(name)
        if section == "sim":
            want = "game" if short in ec.GAME_SIM_KEYS else "engine"
        else:
            want = "unassigned"
        if key["proposed_owner"] != want:
            problems.append("%s: keys[%d].proposed_owner must be %s" % (path, n, want))
    if len(set(names)) != len(names):
        problems.append("%s: duplicate keys" % path)
    if sorted(k[4:] for k in names if k.startswith("sim.")) != sorted(ec.SIM_KEYS):
        problems.append("%s: simulation keys differ from the case definitions" % path)
    if obj["hash_order"] != hashed:
        problems.append("%s: hash_order must list the hashed keys in position order" % path)
    for n, param in enumerate(params):
        if not isinstance(param, dict) or set(param) != {"position", "key", "name", "type",
                                                         "default"}:
            problems.append("%s: params[%d] is malformed" % (path, n))
            continue
        if param["position"] != n:
            problems.append("%s: params[%d].position must be %d" % (path, n, n))
        if param["key"] not in names:
            problems.append("%s: params[%d].key is not a listed key" % (path, n))
        if param["type"] == "scalar":
            ok = isinstance(param["default"], str)
        elif param["type"] == "vec3":
            ok = isinstance(param["default"], list) and len(param["default"]) == 3 and \
                all(isinstance(v, str) for v in param["default"])
        else:
            ok = False
        if not ok:
            problems.append("%s: params[%d] default does not match type %r"
                            % (path, n, param["type"]))
    return problems


def validate_index(path, obj, ctx):
    problems = _canonical(path, ctx)
    if set(obj) != _INDEX_KEYS:
        return problems + ["%s: members must be exactly %s" % (path, ", ".join(sorted(_INDEX_KEYS)))]
    problems += _engine(path, obj)
    if path != posixpath.join(ec.FIXTURE_DIR, ec.INDEX_NAME):
        return problems + ["%s: the index is %s/%s" % (path, ec.FIXTURE_DIR, ec.INDEX_NAME)]
    fixtures = obj["fixtures"]
    if not isinstance(fixtures, list) or not all(
            isinstance(f, dict) and set(f) == {"file", "sha256"} for f in fixtures):
        return problems + ["%s: fixtures must be a list of {file, sha256}" % path]
    listed = [f["file"] for f in fixtures]
    if listed != sorted(set(listed)):
        problems.append("%s: fixtures must be sorted and unique" % path)
    directory = os.path.join(ctx.root, *ec.FIXTURE_DIR.split("/"))
    present = sorted(n for n in os.listdir(directory)
                     if n.endswith(".json") and n != ec.INDEX_NAME)
    if sorted(listed) != present:
        problems.append("%s: fixtures must list exactly the files beside it (%s)"
                        % (path, ", ".join(present)))
    expected = set(n + ".json" for n in ec.CASES) | {ec.CONFIG_NAME}
    if set(listed) != expected:
        problems.append("%s: fixtures must cover every case and the configuration" % path)
    revision = obj["engine"].get("revision") if isinstance(obj["engine"], dict) else None
    for entry in fixtures:
        name = entry["file"]
        if not isinstance(name, str) or "/" in name or "\\" in name:
            problems.append("%s: bad fixture name %r" % (path, name))
            continue
        try:
            with open(os.path.join(directory, name), "rb") as handle:
                data = handle.read()
        except OSError:
            continue
        if ec.sha256_hex(data) != entry["sha256"]:
            problems.append("%s: sha256 for %s does not match the file" % (path, name))
        try:
            engine = json.loads(data.decode("ascii")).get("engine", {})
        except (UnicodeDecodeError, ValueError, AttributeError):
            continue
        if not isinstance(engine, dict) or engine.get("revision") != revision:
            problems.append("%s: %s was captured from a different engine revision"
                            % (path, name))
    return problems


SCHEMAS = {
    ec.RUN_SCHEMA: validate_run,
    ec.CONFIG_SCHEMA: validate_config,
    ec.INDEX_SCHEMA: validate_index,
}
