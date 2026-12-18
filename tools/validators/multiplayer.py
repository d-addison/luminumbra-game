"""v0.4 multiplayer authoring contracts: session flows, browser, connection store,
avatar appearance, AI players and preview fault/load matrices.

These documents describe what the game will present and exercise once the engine
provides admission, reconnect, discovery and physical avatars. Every shipped
document carries ``status``: ``pending-engine`` with the exact blocking issues, or
``ready`` with none. Pending documents pass only with ``--allow-pending``; the
release gate refuses them. Nothing here claims runtime acceptance.

Load scenarios carry deterministic counts and tick positions only. Timing keys are
refused: timing and comparative evidence belong to engine milestone v0.8.0.
"""

import hashlib
import ipaddress
import re

from lumlib.engine_inventory import read_captured
from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab, load_json_bytes

FLOWS_SCHEMA = "luminumbra.game.mp-session-flows.v1"
BROWSER_SCHEMA = "luminumbra.game.mp-browser.v1"
CONNECTIONS_SCHEMA = "luminumbra.game.mp-connections.v1"
APPEARANCE_SCHEMA = "luminumbra.game.avatar-appearance.v1"
AI_SCHEMA = "luminumbra.game.ai-players.v1"
PREVIEWS_SCHEMA = "luminumbra.game.mp-previews.v1"

FLOWS_PATH = "content/multiplayer/session_flows.json"
BROWSER_PATH = "content/multiplayer/browser.json"
APPEARANCE_PATH = "content/players/avatar_appearance.json"
AI_PATH = "content/multiplayer/ai_players.json"
PREVIEWS_PATH = "content/multiplayer/previews.json"

STATUS_PENDING = "pending-engine"
STATUS_READY = "ready"
BLOCKER_RE = re.compile(r"d-addison/luminumbra(-game)?#[1-9][0-9]{0,5}")
TIMING_KEY_RE = re.compile(r"(?i).*(_ms|_us|_ns|_sec|_secs|_seconds|_minutes|_fps|_hz|duration|deadline|budget_time)$")
HEX64_RE = re.compile(r"[0-9a-f]{64}")
COLOUR_RE = re.compile(r"#[0-9a-f]{6}")
DNS_LABEL_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
U32_MAX = 4294967295
MAX_TICKS = 36000  # 20 minutes of 30 Hz ticks: a count bound, not a timing gate
MAX_TEXT = 160
MAX_LABEL = 64

# Owner limits: at most 16 bots per host (owner ruling, game #15).
MAX_BOTS_PER_HOST = 16
# Session models. The authoritative cap is the body controller session bound of 64
# covered character owners (engine docs/plans/body-controller.md, count budgets).
# Lockstep is the engine's strict two-peer LockstepSession. Owner ruling (game #15/#16):
# a seeded network bot may take one of the two lockstep slots, so 1 human + 1 bot is a
# valid lockstep session; the other slot stays a human peer.
SESSION_MODELS = {
    "authoritative": {"engine_session": "replication", "max_peers": 64, "max_bot_peers": MAX_BOTS_PER_HOST,
                      "first_time_admission": "any-tick", "returning_admission": "any-tick"},
    "lockstep": {"engine_session": "lockstep", "max_peers": 2, "max_bot_peers": 1,
                 "first_time_admission": "before-start",
                 "returning_admission": "established-peers-only"},
}
FLOW_STEPS = {
    "host": ["world-load", "host-listen", "active"],
    "join-first-time": ["resolve-endpoint", "transport-connect", "hello", "admission",
                        "checkpoint-transfer", "catch-up", "spawn", "active"],
    "reconnect-returning": ["resolve-endpoint", "transport-connect", "hello", "credential-check",
                            "admission", "checkpoint-transfer", "catch-up", "spawn", "active"],
}
OPTIONAL_STEPS = {"host": {"advertise"}, "join-first-time": set(), "reconnect-returning": set()}
STEP_PROGRESS = {"checkpoint-transfer": "bytes", "catch-up": "ticks", "spawn": "none", "active": "none"}
PROGRESS = {"bytes", "indeterminate", "none", "ticks"}
UNCANCELLABLE = {"spawn", "active"}
ACTIONS = {"back", "choose-other", "retry", "update-game", "wait"}
REFUSAL_CODES = {"body-mismatch", "cancelled", "content-mismatch", "disconnected", "full",
                 "history-expired", "malformed", "protocol-mismatch", "returning-only",
                 "session-mismatch", "timeout", "unknown-identity", "unreachable"}
# Codes with no engine source yet: capacity and returning-only admission (#81),
# identities and expired history (#82). They must name a blocker, never "existing".
PENDING_REFUSALS = {"full", "history-expired", "returning-only", "unknown-identity"}
# Engine BodyRejectReason enumerators (src/luminumbra_common/net/ReplicationProtocol.h), None excluded.
BODY_REJECT_REASONS = {"BodyDigest", "FeatureCaps", "Features", "ItemDigest", "Lead", "Malformed",
                       "ModuleDigest", "PolicyEpoch", "Precision", "Residency", "RigDigest",
                       "RulesRevision", "TickRate", "Version"}

SOURCES = {"direct", "favorites", "lan", "public", "recent"}
DIRECTORY_SOURCES = {"public"}
COLUMNS = {"admission", "bots", "capacity", "compatibility", "humans", "name", "ping",
           "population", "reachability", "session-model", "world"}
STATES = {
    "admission": ["accepting-new", "full", "returning-only"],
    "compatibility": ["compatible", "content-mismatch", "format-mismatch", "protocol-mismatch"],
    "reachability": ["online", "stale", "unreachable"],
}
FILTERS = {"has-bots", "hide-full", "hide-incompatible", "hide-unreachable", "lan-only", "returning-only"}
BROWSER_LIMITS = {"max_entries": 256, "max_concurrent_probes": 32, "max_favorites": 64, "max_recent": 16}
MAX_FAVORITES = BROWSER_LIMITS["max_favorites"]
MAX_RECENT = BROWSER_LIMITS["max_recent"]
RECENT_SOURCES = SOURCES - {"recent"}
MAX_SEQUENCE = 2 ** 53

# Engine client BodyKit core clips (src/luminumbra_client/app/BodyKit.h, kBipedCoreClips).
CORE_CLIPS = ["idle", "run", "stance", "walk"]
PROCEDURAL_CLIPS = {"fall", "jump", "land"}
MOTION_PRESETS = {"agile", "balanced", "milsim"}
TINT_KEYS = {"accent", "primary", "secondary"}
MAX_VARIANTS = 16
MAX_DETAILED_RIGS = 32  # body plan rendering budget: 32 detailed rigs per frame incl. the owner

GOAL_KINDS = {"follow-nearest-human", "visit-edits", "wade-shoreline", "wander"}
STUCK_STEPS = {"back-off", "disconnect-reconnect", "pick-new-goal", "replan"}
AI_LIMITS = {"max_bots_per_host": (1, MAX_BOTS_PER_HOST), "decisions_per_tick": (1, 4),
             "max_waypoints": (1, 64), "max_replans": (0, 16)}
DISCOVERY_SOURCES = {"direct", "lan", "public"}

SLICES = ["avatar", "admission", "rejoin", "browser", "bots"]
EVIDENCE = {"count-report", "engine-revision", "fault-report", "game-revision",
            "launch-instructions", "native-captures", "process-logs", "state-hashes"}
FAULT_EXPECT = {
    "capacity": "refusal:full",
    "client-kill": "host-continues",
    "directory-down": "lan-direct-usable",
    "expired-history": "rejoin-from-checkpoint",
    "incompatible-content": "refusal:content-mismatch",
    "incompatible-protocol": "refusal:protocol-mismatch",
    "interrupted-transfer": "clean-refusal",
    "network-conditions": "converge",
    "server-kill": "clients-report-disconnected",
    "wrong-credential": "refusal:unknown-identity",
}
# Engine NetworkConditions (src/luminumbra_common/net/NetworkSim.h), all in ticks or 1-in-N.
CONDITION_FIELDS = {"latency_ticks": (0, 30), "jitter_ticks": (0, 30), "drop_one_in": (0, 1000)}
LOAD_REPORT = {"accepted", "attempted", "duplicates", "peak-bots", "peak-humans", "reconnects", "refused"}


# ---------------------------------------------------------------- helpers

def _int(value, low, high, where):
    if type(value) is not int or not low <= value <= high:
        raise SchemaError("%s: requires integer in %d..%d" % (where, low, high))
    return value


def _bool(value, where):
    if type(value) is not bool:
        raise SchemaError("%s: requires true or false" % where)
    return value


def _text(value, where, limit=MAX_TEXT):
    if not isinstance(value, str) or not 1 <= len(value) <= limit or not value.strip():
        raise SchemaError("%s: requires text of 1..%d characters" % (where, limit))
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise SchemaError("%s: control characters are not allowed" % where)
    return value


def _list(value, where, low=0, high=256):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise SchemaError("%s: requires a list of %d..%d entries" % (where, low, high))
    return value


def _unique(values, where):
    if len(set(values)) != len(values):
        raise SchemaError("%s: duplicate entry" % where)


def _sorted_unique(values, where):
    _unique(values, where)
    if values != sorted(values):
        raise SchemaError("%s: must be sorted" % where)


def _names(value, allowed, where, low=1):
    """A sorted unique list of strings drawn from ``allowed``."""
    _list(value, where, low, len(allowed))
    for item in value:
        if not isinstance(item, str) or item not in allowed:
            raise SchemaError("%s: unknown entry %r" % (where, item))
    _sorted_unique(value, where)
    return value


def _ids(rows, where, low=1, high=64):
    _list(rows, where, low, high)
    ids = []
    for row in rows:
        if not isinstance(row, dict) or not is_kebab(row.get("id")) or len(row["id"]) > MAX_LABEL:
            raise SchemaError("%s: every entry needs a kebab-case id" % where)
        ids.append(row["id"])
    _sorted_unique(ids, where + " ids")
    return ids


def refuse_timing_keys(obj, where="document"):
    """Refuse any key that would carry a duration or timing threshold."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and TIMING_KEY_RE.fullmatch(key):
                raise SchemaError("%s.%s: timing keys are not allowed; timing evidence belongs to engine v0.8.0"
                                  % (where, key))
            refuse_timing_keys(value, "%s.%s" % (where, key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            refuse_timing_keys(value, "%s[%d]" % (where, index))


def _blockers(value, where, low):
    _list(value, where, low, 16)
    for item in value:
        if not isinstance(item, str) or not BLOCKER_RE.fullmatch(item):
            raise SchemaError("%s: blockers use d-addison/luminumbra[-game]#N" % where)
    _unique(value, where)


def _check_header(obj, schema, where, keys):
    check_schema_id(obj, schema, where)
    refuse_timing_keys(obj, where)
    check_keys(obj, set(keys) | {"schema", "status", "blocked_by"}, set(), where)
    if obj["status"] not in (STATUS_PENDING, STATUS_READY):
        raise SchemaError("%s.status: must be 'pending-engine' or 'ready'" % where)
    _blockers(obj["blocked_by"], where + ".blocked_by", 1 if obj["status"] == STATUS_PENDING else 0)
    if obj["status"] == STATUS_READY and obj["blocked_by"]:
        raise SchemaError("%s: a ready document cannot list blockers" % where)


def check_status(obj, allow_pending, release):
    """Apply the shared pending rules: pending needs --allow-pending; release refuses it."""
    if obj["status"] == STATUS_PENDING:
        if release:
            raise SchemaError("release mode refuses status 'pending-engine'")
        if not allow_pending:
            raise SchemaError("status 'pending-engine' is not allowed in this mode")


# ---------------------------------------------------------------- session flows (#12)

def check_flows(obj):
    _check_header(obj, FLOWS_SCHEMA, "flows",
                  {"session_models", "flows", "identity", "refusals", "body_reject_reasons"})
    models = obj["session_models"]
    ids = _ids(models, "session_models", 2, 2)
    if set(ids) != set(SESSION_MODELS):
        raise SchemaError("session_models: requires exactly authoritative and lockstep")
    for row in models:
        where = "session_models." + row["id"]
        check_keys(row, {"id", "engine_session", "max_peers", "max_bot_peers", "first_time_admission",
                         "returning_admission", "bots_count_in_capacity", "rule_text"}, set(), where)
        expected = SESSION_MODELS[row["id"]]
        for key in ("engine_session", "first_time_admission", "returning_admission"):
            if row[key] != expected[key]:
                raise SchemaError("%s.%s: must be %r" % (where, key, expected[key]))
        _int(row["max_peers"], 2, expected["max_peers"], where + ".max_peers")
        if row["id"] == "lockstep" and row["max_peers"] != 2:
            raise SchemaError("%s.max_peers: lockstep is strictly two peers" % where)
        _int(row["max_bot_peers"], 1, expected["max_bot_peers"], where + ".max_bot_peers")
        if row["id"] == "lockstep" and row["max_bot_peers"] != 1:
            raise SchemaError("%s.max_bot_peers: a seeded bot takes one of the two lockstep slots" % where)
        if _bool(row["bots_count_in_capacity"], where + ".bots_count_in_capacity") is not True:
            raise SchemaError("%s: bots must count against normal capacity" % where)
        _text(row["rule_text"], where + ".rule_text")

    flows = obj["flows"]
    if _ids(flows, "flows", 3, 3) != sorted(FLOW_STEPS):
        raise SchemaError("flows: requires host, join-first-time and reconnect-returning")
    for flow in flows:
        where = "flows." + flow["id"]
        check_keys(flow, {"id", "session_models", "steps"}, set(), where)
        _names(flow["session_models"], set(SESSION_MODELS), where + ".session_models")
        kinds = []
        for index, step in enumerate(_list(flow["steps"], where + ".steps", 2, 16)):
            at = "%s.steps[%d]" % (where, index)
            check_keys(step, {"kind", "progress", "cancellable"}, set(), at)
            if step["progress"] not in PROGRESS:
                raise SchemaError("%s.progress: unknown progress kind" % at)
            _bool(step["cancellable"], at + ".cancellable")
            kind = step["kind"]
            if kind in STEP_PROGRESS and step["progress"] != STEP_PROGRESS[kind]:
                raise SchemaError("%s: %s reports %s progress" % (at, kind, STEP_PROGRESS[kind]))
            if step["cancellable"] == (kind in UNCANCELLABLE):
                raise SchemaError("%s: every step before spawn must be cancellable; spawn and active are not"
                                  % at)
            kinds.append(kind)
        _unique(kinds, where + ".steps")
        optional = OPTIONAL_STEPS[flow["id"]]
        if [kind for kind in kinds if kind not in optional] != FLOW_STEPS[flow["id"]]:
            raise SchemaError("%s.steps: must be %s in order" % (where, ", ".join(FLOW_STEPS[flow["id"]])))
        if kinds[-1] != "active":
            raise SchemaError("%s.steps: must end with active" % where)

    identity = obj["identity"]
    check_keys(identity, {"storage", "in_connection_store", "first_time_label", "returning_label"},
               set(), "identity")
    if identity["storage"] != "per-world-credential-store":
        raise SchemaError("identity.storage: must be per-world-credential-store")
    if _bool(identity["in_connection_store"], "identity.in_connection_store") is not False:
        raise SchemaError("identity.in_connection_store: credentials never enter favorites or recent")
    _text(identity["first_time_label"], "identity.first_time_label", MAX_LABEL)
    _text(identity["returning_label"], "identity.returning_label", MAX_LABEL)
    if identity["first_time_label"] == identity["returning_label"]:
        raise SchemaError("identity: first-time and returning labels must differ")

    refusals = _list(obj["refusals"], "refusals", 1, 64)
    codes = []
    for row in refusals:
        check_keys(row, {"code", "engine", "actions", "text"}, set(), "refusal")
        code = row["code"]
        if code not in REFUSAL_CODES:
            raise SchemaError("refusals: unknown code %r" % code)
        codes.append(code)
        actions = _list(row["actions"], "refusals.%s.actions" % code, 1, len(ACTIONS))
        if any(action not in ACTIONS for action in actions):
            raise SchemaError("refusals.%s.actions: unknown action" % code)
        _unique(actions, "refusals.%s.actions" % code)
        _text(row["text"], "refusals.%s.text" % code)
        engine = row["engine"]
        if code in PENDING_REFUSALS:
            if not isinstance(engine, str) or not BLOCKER_RE.fullmatch(engine):
                raise SchemaError("refusals.%s.engine: no engine source exists yet; name the blocker" % code)
        elif engine != "existing" and not (isinstance(engine, str) and BLOCKER_RE.fullmatch(engine)):
            raise SchemaError("refusals.%s.engine: must be 'existing' or a blocker" % code)
    _sorted_unique(codes, "refusals")
    if set(codes) != REFUSAL_CODES:
        raise SchemaError("refusals: missing codes %s" % ", ".join(sorted(REFUSAL_CODES - set(codes))))

    reasons = obj["body_reject_reasons"]
    if not isinstance(reasons, dict) or set(reasons) != BODY_REJECT_REASONS:
        raise SchemaError("body_reject_reasons: must map every engine BodyRejectReason except None")
    for name, code in reasons.items():
        if code not in REFUSAL_CODES:
            raise SchemaError("body_reject_reasons.%s: unknown refusal code" % name)
    return obj


def session_capacity(flows):
    return {row["id"]: row["max_peers"] for row in flows["session_models"]}


def session_bot_slots(flows):
    return {row["id"]: row["max_bot_peers"] for row in flows["session_models"]}


DEFAULT_BOT_SLOTS = {key: value["max_bot_peers"] for key, value in SESSION_MODELS.items()}


# ---------------------------------------------------------------- browser and connections (#13)

def check_browser(obj):
    _check_header(obj, BROWSER_SCHEMA, "browser",
                  {"sources", "columns", "states", "compatibility_rule", "filters", "limits",
                   "directory_down"})
    sources = obj["sources"]
    if set(_ids(sources, "sources", len(SOURCES), len(SOURCES))) != SOURCES:
        raise SchemaError("sources: requires direct, favorites, lan, public and recent")
    for row in sources:
        check_keys(row, {"id", "needs_directory"}, set(), "sources." + row["id"])
        if _bool(row["needs_directory"], "sources.needs_directory") != (row["id"] in DIRECTORY_SOURCES):
            raise SchemaError("sources.%s: only the public list may depend on the directory" % row["id"])
    columns = _list(obj["columns"], "columns", len(COLUMNS), len(COLUMNS))
    _unique(columns, "columns")
    if set(columns) != COLUMNS:
        raise SchemaError("columns: requires %s" % ", ".join(sorted(COLUMNS)))
    states = obj["states"]
    if not isinstance(states, dict) or states != STATES:
        raise SchemaError("states: must list exactly %s" % STATES)
    rule = obj["compatibility_rule"]
    check_keys(rule, {"game_version", "protocol", "content"}, set(), "compatibility_rule")
    if rule != {"game_version": "same-minor", "protocol": "exact", "content": "exact"}:
        raise SchemaError("compatibility_rule: network play is same-minor only, with exact protocol and content")
    _names(obj["filters"], FILTERS, "filters")
    limits = obj["limits"]
    check_keys(limits, set(BROWSER_LIMITS), set(), "limits")
    for key, high in BROWSER_LIMITS.items():
        _int(limits[key], 1, high, "limits." + key)
    down = obj["directory_down"]
    check_keys(down, {"keep_sources", "text"}, set(), "directory_down")
    keep = sorted(row["id"] for row in sources if not row["needs_directory"])
    if down["keep_sources"] != keep:
        raise SchemaError("directory_down.keep_sources: every source that does not need the directory stays usable")
    _text(down["text"], "directory_down.text")
    return obj


def check_endpoint(endpoint, where):
    check_keys(endpoint, {"host", "port"}, set(), where)
    host = endpoint["host"]
    if not isinstance(host, str) or not 1 <= len(host) <= 253:
        raise SchemaError("%s.host: requires 1..253 characters" % where)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if str(address) != host:
            raise SchemaError("%s.host: write the address in canonical form" % where)
    elif not all(DNS_LABEL_RE.fullmatch(label) for label in host.split(".")):
        raise SchemaError("%s.host: requires an IP address or a lowercase DNS name" % where)
    _int(endpoint["port"], 1, 65535, where + ".port")
    return (host, endpoint["port"])


def check_connections(obj, refusal_codes=REFUSAL_CODES):
    """User-profile store of favourites and recent servers. Never holds credentials."""
    check_schema_id(obj, CONNECTIONS_SCHEMA, "connections")
    check_keys(obj, {"schema", "favorites", "recent"}, set(), "connections")
    seen = []
    for index, row in enumerate(_list(obj["favorites"], "favorites", 0, MAX_FAVORITES)):
        where = "favorites[%d]" % index
        check_keys(row, {"label", "endpoint"}, set(), where)
        _text(row["label"], where + ".label", MAX_LABEL)
        seen.append(check_endpoint(row["endpoint"], where + ".endpoint"))
    _unique(seen, "favorites endpoints")
    seen, sequences = [], []
    results = set(refusal_codes) | {"joined"}
    for index, row in enumerate(_list(obj["recent"], "recent", 0, MAX_RECENT)):
        where = "recent[%d]" % index
        check_keys(row, {"sequence", "label", "endpoint", "source", "world_fingerprint", "returning",
                         "last_result"}, set(), where)
        sequences.append(_int(row["sequence"], 1, MAX_SEQUENCE, where + ".sequence"))
        _text(row["label"], where + ".label", MAX_LABEL)
        seen.append(check_endpoint(row["endpoint"], where + ".endpoint"))
        if row["source"] not in RECENT_SOURCES:
            raise SchemaError("%s.source: unknown source" % where)
        fingerprint = row["world_fingerprint"]
        if fingerprint is not None and (not isinstance(fingerprint, str) or not HEX64_RE.fullmatch(fingerprint)):
            raise SchemaError("%s.world_fingerprint: requires null or 64 lowercase hex" % where)
        if _bool(row["returning"], where + ".returning") and fingerprint is None:
            raise SchemaError("%s: a returning destination needs its world fingerprint" % where)
        if row["last_result"] not in results:
            raise SchemaError("%s.last_result: requires joined or a refusal code" % where)
    _unique(seen, "recent endpoints")
    if any(a <= b for a, b in zip(sequences, sequences[1:])):
        raise SchemaError("recent: newest first, with strictly decreasing sequence numbers")
    return obj


def parse_connections(raw):
    return check_connections(load_json_bytes(raw, "connections", max_bytes=65536, final_lf=True))


def empty_connections():
    return {"schema": CONNECTIONS_SCHEMA, "favorites": [], "recent": []}


def record_connection(store, *, label, endpoint, source, world_fingerprint, returning, last_result):
    """Return a new store with this attempt first; older entries for the endpoint drop out."""
    check_connections(store)
    key = check_endpoint(endpoint, "endpoint")
    sequence = store["recent"][0]["sequence"] + 1 if store["recent"] else 1
    entry = {"sequence": sequence, "label": label, "endpoint": dict(endpoint), "source": source,
             "world_fingerprint": world_fingerprint, "returning": returning, "last_result": last_result}
    kept = [row for row in store["recent"]
            if (row["endpoint"]["host"], row["endpoint"]["port"]) != key]
    result = {"schema": CONNECTIONS_SCHEMA, "favorites": [dict(row) for row in store["favorites"]],
              "recent": ([entry] + kept)[:MAX_RECENT]}
    return check_connections(result)


def set_favorite(store, *, label, endpoint, favorite):
    """Add or remove a favourite. Adding past the cap is refused, never silently dropped."""
    check_connections(store)
    key = check_endpoint(endpoint, "endpoint")
    kept = [dict(row) for row in store["favorites"]
            if (row["endpoint"]["host"], row["endpoint"]["port"]) != key]
    if favorite:
        if len(kept) >= MAX_FAVORITES:
            raise SchemaError("favorites: limit of %d reached" % MAX_FAVORITES)
        kept.append({"label": label, "endpoint": dict(endpoint)})
    result = {"schema": CONNECTIONS_SCHEMA, "favorites": kept, "recent": list(store["recent"])}
    return check_connections(result)


# ---------------------------------------------------------------- avatar appearance (#14)

def check_appearance(obj):
    _check_header(obj, APPEARANCE_SCHEMA, "appearance",
                  {"body", "clips", "camera", "selection", "variants", "limits"})
    body = obj["body"]
    check_keys(body, {"plan", "profile", "motion_preset", "kit"}, set(), "body")
    if body["plan"] != "biped":
        raise SchemaError("body.plan: player avatars use the biped plan")
    if not is_kebab(body["profile"]) or len(body["profile"]) > MAX_LABEL:
        raise SchemaError("body.profile: requires a kebab-case profile id")
    if body["motion_preset"] not in MOTION_PRESETS:
        raise SchemaError("body.motion_preset: requires agile, balanced or milsim")
    kit = body["kit"]
    check_keys(kit, {"source", "manifest_sha256"}, set(), "body.kit")
    if kit["source"] == "generated-proxy":
        if kit["manifest_sha256"] is not None:
            raise SchemaError("body.kit: a generated proxy has no published manifest")
    elif kit["source"] == "body-kit":
        if not isinstance(kit["manifest_sha256"], str) or not HEX64_RE.fullmatch(kit["manifest_sha256"]):
            raise SchemaError("body.kit.manifest_sha256: a body kit needs its reviewed manifest digest")
    else:
        raise SchemaError("body.kit.source: requires generated-proxy or body-kit")
    clips = obj["clips"]
    check_keys(clips, {"core", "procedural"}, set(), "clips")
    if clips["core"] != CORE_CLIPS:
        raise SchemaError("clips.core: must be the engine biped core clips %s" % ", ".join(CORE_CLIPS))
    _names(clips["procedural"], PROCEDURAL_CLIPS, "clips.procedural", 0)
    camera = obj["camera"]
    check_keys(camera, {"default", "third_person", "local_head"}, set(), "camera")
    if camera["default"] != "first-person":
        raise SchemaError("camera.default: the body plan starts in first person")
    if camera["third_person"] not in ("disabled", "server-permission"):
        raise SchemaError("camera.third_person: requires disabled or server-permission")
    if camera["local_head"] != "hide-interior-faces":
        raise SchemaError("camera.local_head: one body in both views; hide only interior head faces")
    selection = obj["selection"]
    check_keys(selection, {"rule", "allow_player_choice"}, set(), "selection")
    if selection["rule"] != "sha256-identity-mod":
        raise SchemaError("selection.rule: requires sha256-identity-mod")
    _bool(selection["allow_player_choice"], "selection.allow_player_choice")
    variants = obj["variants"]
    _ids(variants, "variants", 1, MAX_VARIANTS)
    palettes = []
    for row in variants:
        where = "variants." + row["id"]
        check_keys(row, {"id", "tints"}, set(), where)
        tints = row["tints"]
        check_keys(tints, TINT_KEYS, set(), where + ".tints")
        for key in sorted(TINT_KEYS):
            if not isinstance(tints[key], str) or not COLOUR_RE.fullmatch(tints[key]):
                raise SchemaError("%s.tints.%s: requires #rrggbb in lowercase hex" % (where, key))
        palettes.append(tuple(tints[key] for key in sorted(TINT_KEYS)))
    _unique(palettes, "variants tints")
    limits = obj["limits"]
    check_keys(limits, {"max_visible_avatars", "max_detailed_rigs"}, set(), "limits")
    _int(limits["max_visible_avatars"], 2, MAX_DETAILED_RIGS, "limits.max_visible_avatars")
    _int(limits["max_detailed_rigs"], 2, MAX_DETAILED_RIGS, "limits.max_detailed_rigs")
    return obj


def select_variant(identity, appearance):
    """Stable default appearance: first 8 bytes of SHA-256(identity) modulo the variant count."""
    if not isinstance(identity, str) or not identity:
        raise SchemaError("identity: requires a nonempty string")
    digest = hashlib.sha256(identity.encode("utf-8")).digest()
    variants = appearance["variants"]
    return variants[int.from_bytes(digest[:8], "big") % len(variants)]["id"]


# ---------------------------------------------------------------- AI players (#15)

def check_ai_players(obj, capacity=None, profile=None, bot_slots=None):
    capacity = capacity or {key: value["max_peers"] for key, value in SESSION_MODELS.items()}
    bot_slots = bot_slots or DEFAULT_BOT_SLOTS
    _check_header(obj, AI_SCHEMA, "ai_players", {"client", "limits", "goals", "stuck_recovery", "scenarios"})
    client = obj["client"]
    check_keys(client, {"process", "admission", "input", "profile", "counted_as", "discovery_sources"},
               set(), "client")
    for key, value in (("process", "separate-headless"), ("admission", "ordinary"),
                       ("input", "body-intent"), ("counted_as", "bot")):
        if client[key] != value:
            raise SchemaError("client.%s: must be %r; bots use the human admission and input path" % (key, value))
    if not is_kebab(client["profile"]):
        raise SchemaError("client.profile: requires a kebab-case profile id")
    if profile is not None and client["profile"] != profile:
        raise SchemaError("client.profile: bots must use the player avatar profile %r" % profile)
    _names(client["discovery_sources"], DISCOVERY_SOURCES, "client.discovery_sources")
    limits = obj["limits"]
    check_keys(limits, set(AI_LIMITS), set(), "limits")
    for key, (low, high) in AI_LIMITS.items():
        _int(limits[key], low, high, "limits." + key)
    goals = obj["goals"]
    goal_ids = _ids(goals, "goals", 1, 16)
    for row in goals:
        where = "goals." + row["id"]
        check_keys(row, {"id", "kind", "radius_m", "waypoints"}, set(), where)
        if row["kind"] not in GOAL_KINDS:
            raise SchemaError("%s.kind: unknown goal kind" % where)
        _int(row["radius_m"], 1, 512, where + ".radius_m")
        _int(row["waypoints"], 1, limits["max_waypoints"], where + ".waypoints")
    stuck = obj["stuck_recovery"]
    check_keys(stuck, {"window_ticks", "min_progress_mm", "steps"}, set(), "stuck_recovery")
    _int(stuck["window_ticks"], 30, 900, "stuck_recovery.window_ticks")
    _int(stuck["min_progress_mm"], 1, 5000, "stuck_recovery.min_progress_mm")
    steps = _list(stuck["steps"], "stuck_recovery.steps", 1, 8)
    if any(step not in STUCK_STEPS for step in steps):
        raise SchemaError("stuck_recovery.steps: unknown step; bots never teleport")
    _unique(steps, "stuck_recovery.steps")
    if steps[-1] != "disconnect-reconnect":
        raise SchemaError("stuck_recovery.steps: must end with disconnect-reconnect")
    scenarios = obj["scenarios"]
    _ids(scenarios, "scenarios", 1, 16)
    for row in scenarios:
        where = "scenarios." + row["id"]
        check_keys(row, {"id", "session_model", "seed", "humans", "bots", "reconnects", "ticks"}, set(), where)
        if row["session_model"] not in capacity:
            raise SchemaError("%s.session_model: unknown session model" % where)
        _int(row["seed"], 0, U32_MAX, where + ".seed")
        humans = _int(row["humans"], 0, 64, where + ".humans")
        ticks = _int(row["ticks"], 1, MAX_TICKS, where + ".ticks")
        mix = _list(row["bots"], where + ".bots", 1, len(goal_ids))
        names, total = [], 0
        for entry in mix:
            check_keys(entry, {"goal", "count"}, set(), where + ".bots")
            if entry["goal"] not in goal_ids:
                raise SchemaError("%s.bots: unknown goal %r" % (where, entry["goal"]))
            names.append(entry["goal"])
            total += _int(entry["count"], 1, limits["max_bots_per_host"], where + ".bots.count")
        _sorted_unique(names, where + ".bots")
        _check_population(where, row["session_model"], humans, total, capacity, limits, bot_slots)
        last = {}
        previous = 0
        for entry in _list(row["reconnects"], where + ".reconnects", 0, 16):
            check_keys(entry, {"bot", "leave_tick", "rejoin_after_ticks"}, set(), where + ".reconnects")
            bot = _int(entry["bot"], 0, total - 1, where + ".reconnects.bot")
            leave = _int(entry["leave_tick"], 1, ticks - 1, where + ".reconnects.leave_tick")
            back = _int(entry["rejoin_after_ticks"], 1, 900, where + ".reconnects.rejoin_after_ticks")
            if leave < previous:
                raise SchemaError("%s.reconnects: sort by leave_tick" % where)
            if leave + back >= ticks:
                raise SchemaError("%s.reconnects: the bot must rejoin before the scenario ends" % where)
            if leave <= last.get(bot, 0):
                raise SchemaError("%s.reconnects: bot %d leaves again before it rejoined" % (where, bot))
            previous, last[bot] = leave, leave + back
    return obj


def _check_population(where, model, humans, bots, capacity, limits, bot_slots):
    if bots > limits["max_bots_per_host"]:
        raise SchemaError("%s: %d bots exceed max_bots_per_host" % (where, bots))
    if humans + bots > capacity[model]:
        raise SchemaError("%s: %d peers exceed %s capacity %d" % (where, humans + bots, model, capacity[model]))
    if bots > bot_slots[model]:
        raise SchemaError("%s: %d bots exceed the %s bot slots %d" % (where, bots, model, bot_slots[model]))
    if model == "lockstep" and humans + bots != 2:
        raise SchemaError("%s: lockstep fills exactly both slots" % where)
    if humans + bots < 1:
        raise SchemaError("%s: requires at least one peer" % where)


def expand_roster(ai_players, scenario_id):
    """Deterministic bot roster: identity, goal and per-bot seed. Identities survive rejoin."""
    scenario = next((row for row in ai_players["scenarios"] if row["id"] == scenario_id), None)
    if scenario is None:
        raise SchemaError("unknown scenario %r" % scenario_id)
    roster = []
    for entry in scenario["bots"]:
        for _ in range(entry["count"]):
            index = len(roster)
            material = ("%d:%s:%d" % (scenario["seed"], scenario_id, index)).encode("ascii")
            seed = int.from_bytes(hashlib.sha256(material).digest()[:4], "big")
            roster.append({"index": index, "identity": "bot-%s-%02d" % (scenario_id, index),
                           "goal": entry["goal"], "seed": seed})
    return roster


# ---------------------------------------------------------------- previews and fault/load matrix (#16)

def check_previews(obj, flows=None, ai_players=None):
    capacity = session_capacity(flows) if flows else {k: v["max_peers"] for k, v in SESSION_MODELS.items()}
    bot_slots = session_bot_slots(flows) if flows else DEFAULT_BOT_SLOTS
    flow_ids = {row["id"] for row in flows["flows"]} if flows else set(FLOW_STEPS)
    refusal_codes = {row["code"] for row in flows["refusals"]} if flows else REFUSAL_CODES
    scenarios = {row["id"] for row in ai_players["scenarios"]} if ai_players else None
    ai_limits = ai_players["limits"] if ai_players else {"max_bots_per_host": AI_LIMITS["max_bots_per_host"][1]}
    _check_header(obj, PREVIEWS_SCHEMA, "previews", {"previews", "evidence", "faults", "load", "load_report"})
    previews = _list(obj["previews"], "previews", len(SLICES), len(SLICES))
    ids = []
    for index, row in enumerate(previews):
        where = "previews[%d]" % index
        check_keys(row, {"id", "slice", "flows", "appearance", "browser", "bot_scenarios", "session_models",
                         "blocked_by"}, set(), where)
        if not is_kebab(row["id"]):
            raise SchemaError("%s.id: requires kebab-case" % where)
        ids.append(row["id"])
        slice_name = SLICES[index]
        if row["slice"] != slice_name:
            raise SchemaError("%s.slice: previews follow %s in order" % (where, ", ".join(SLICES)))
        names = _list(row["flows"], where + ".flows", 1, len(flow_ids))
        if any(name not in flow_ids for name in names):
            raise SchemaError("%s.flows: unknown flow" % where)
        _unique(names, where + ".flows")
        if not {"host", "join-first-time"} <= set(names):
            raise SchemaError("%s.flows: every preview hosts and admits a first-time client" % where)
        if index >= SLICES.index("rejoin") and "reconnect-returning" not in names:
            raise SchemaError("%s.flows: rejoin and later previews keep the reconnect flow" % where)
        if _bool(row["appearance"], where + ".appearance") is not True:
            raise SchemaError("%s.appearance: every preview shows visible avatars" % where)
        if _bool(row["browser"], where + ".browser") != (index >= SLICES.index("browser")):
            raise SchemaError("%s.browser: the browser joins at the browser slice and stays" % where)
        bots = _list(row["bot_scenarios"], where + ".bot_scenarios", 0, 16)
        _sorted_unique(bots, where + ".bot_scenarios")
        if bool(bots) != (slice_name == "bots"):
            raise SchemaError("%s.bot_scenarios: only the bots slice runs bot scenarios" % where)
        if scenarios is not None and any(name not in scenarios for name in bots):
            raise SchemaError("%s.bot_scenarios: unknown scenario" % where)
        models = _names(row["session_models"], set(capacity), where + ".session_models")
        if slice_name == "bots" and set(models) != set(capacity):
            raise SchemaError("%s.session_models: the final preview covers both session models" % where)
        _blockers(row["blocked_by"], where + ".blocked_by", 1 if obj["status"] == STATUS_PENDING else 0)
        if obj["status"] == STATUS_READY and row["blocked_by"]:
            raise SchemaError("%s.blocked_by: a ready document cannot list blockers" % where)
    _unique(ids, "previews ids")
    if set(_list(obj["evidence"], "evidence", 1, 32)) != EVIDENCE or obj["evidence"] != sorted(EVIDENCE):
        raise SchemaError("evidence: must list %s in sorted order" % ", ".join(sorted(EVIDENCE)))

    faults = obj["faults"]
    _ids(faults, "faults", len(FAULT_EXPECT), 64)
    kinds = set()
    for row in faults:
        where = "faults." + row["id"]
        kind = row.get("kind")
        if kind not in FAULT_EXPECT:
            raise SchemaError("%s.kind: unknown fault kind" % where)
        extra = set(CONDITION_FIELDS) if kind == "network-conditions" else set()
        check_keys(row, {"id", "kind", "session_models", "expect"} | extra, set(), where)
        kinds.add(kind)
        _names(row["session_models"], set(capacity), where + ".session_models")
        for key in sorted(extra):
            low, high = CONDITION_FIELDS[key]
            _int(row[key], low, high, "%s.%s" % (where, key))
        if row["expect"] != FAULT_EXPECT[kind]:
            raise SchemaError("%s.expect: %s must expect %s" % (where, kind, FAULT_EXPECT[kind]))
        if row["expect"].startswith("refusal:") and row["expect"][8:] not in refusal_codes:
            raise SchemaError("%s.expect: unknown refusal code" % where)
    if kinds != set(FAULT_EXPECT):
        raise SchemaError("faults: the matrix keeps every commitment; missing %s"
                          % ", ".join(sorted(set(FAULT_EXPECT) - kinds)))

    loads = obj["load"]
    _ids(loads, "load", 1, 16)
    covered = set()
    for row in loads:
        where = "load." + row["id"]
        check_keys(row, {"id", "session_model", "seed", "humans", "bots", "concurrent_joins",
                         "reconnect_cycles", "ticks"}, set(), where)
        model = row["session_model"]
        if model not in capacity:
            raise SchemaError("%s.session_model: unknown session model" % where)
        covered.add(model)
        _int(row["seed"], 0, U32_MAX, where + ".seed")
        humans = _int(row["humans"], 0, 64, where + ".humans")
        bots = _int(row["bots"], 0, 64, where + ".bots")
        _check_population(where, model, humans, bots, capacity, ai_limits, bot_slots)
        _int(row["concurrent_joins"], 1, humans + bots, where + ".concurrent_joins")
        _int(row["reconnect_cycles"], 0, 16, where + ".reconnect_cycles")
        _int(row["ticks"], 1, MAX_TICKS, where + ".ticks")
    if covered != set(capacity):
        raise SchemaError("load: requires at least one scenario per session model")
    if obj["load_report"] != sorted(LOAD_REPORT):
        raise SchemaError("load_report: must list %s in sorted order" % ", ".join(sorted(LOAD_REPORT)))
    return obj


# ---------------------------------------------------------------- registry adapters

def _sibling(root, rel, checker, *args):
    """Load and check a sibling document for cross-checks; None when it is absent."""
    raw = read_captured("%s/%s" % (root, rel), optional=True)
    if raw is None:
        return None
    try:
        return checker(load_json_bytes(raw, rel), *args)
    except SchemaError as exc:
        raise SchemaError("cannot cross-check against %s: %s" % (rel, exc)) from None


def _registered(path, obj, ctx, expected, check):
    try:
        if path != expected:
            raise SchemaError("must live at " + expected)
        if ctx.raw is not None:
            load_json_bytes(ctx.raw, path, final_lf=True)
        check(obj)
        check_status(obj, ctx.allow_pending, ctx.release)
    except (SchemaError, OSError, ValueError, RecursionError) as exc:
        return ["%s: %s" % (path, exc)]
    return []


def validate_flows(path, obj, ctx):
    return _registered(path, obj, ctx, FLOWS_PATH, check_flows)


def validate_browser(path, obj, ctx):
    return _registered(path, obj, ctx, BROWSER_PATH, check_browser)


def validate_appearance(path, obj, ctx):
    return _registered(path, obj, ctx, APPEARANCE_PATH, check_appearance)


def validate_ai_players(path, obj, ctx):
    def check(doc):
        flows = _sibling(ctx.root, FLOWS_PATH, check_flows)
        appearance = _sibling(ctx.root, APPEARANCE_PATH, check_appearance)
        return check_ai_players(doc, session_capacity(flows) if flows else None,
                                appearance["body"]["profile"] if appearance else None,
                                session_bot_slots(flows) if flows else None)
    return _registered(path, obj, ctx, AI_PATH, check)


def validate_previews(path, obj, ctx):
    def check(doc):
        flows = _sibling(ctx.root, FLOWS_PATH, check_flows)
        ai_players = _sibling(ctx.root, AI_PATH, check_ai_players,
                              session_capacity(flows) if flows else None, None,
                              session_bot_slots(flows) if flows else None)
        return check_previews(doc, flows, ai_players)
    return _registered(path, obj, ctx, PREVIEWS_PATH, check)


def validate_connections(path, obj, ctx):
    # A connection store is user profile data; the repository ships none.
    return ["%s: connection stores are user profile data and are not shipped in content" % path]


SCHEMAS = {
    FLOWS_SCHEMA: validate_flows,
    BROWSER_SCHEMA: validate_browser,
    CONNECTIONS_SCHEMA: validate_connections,
    APPEARANCE_SCHEMA: validate_appearance,
    AI_SCHEMA: validate_ai_players,
    PREVIEWS_SCHEMA: validate_previews,
}
