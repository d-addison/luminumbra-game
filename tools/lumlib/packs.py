"""Release-pack rules shared by tools/release_pack.py and its tests.

The engine installs game packs with tools/assets/acquire.py from the pins in
config/game-asset-packs.json (schema luminumbra.game.asset-packs.v1). These
helpers apply the same limits on the game side, before anything is published:
portable member paths, HTTPS release URLs on this repository, sizes and SHA-256
identities, at most 256 files and 512 MiB, an exact member set, and a tar
stream of regular-file members with no PAX headers inside a gzip wrapper.

Archives are built reproducibly: sorted members, USTAR headers with fixed
metadata, and stored gzip blocks with a zero timestamp. Rebuilding the same
member bytes therefore yields the same archive SHA-256 on every host.
"""

import gzip
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path, PurePosixPath

from lumlib.schema import SchemaError, check_keys, check_schema_id, is_kebab, load_json_bytes

SPEC_SCHEMA = "luminumbra.game.release-pack.v1"
ASSET_MANIFEST_SCHEMA = "luminumbra.game.asset-packs.v1"
RELEASE_PREFIX = "https://github.com/d-addison/luminumbra-game/releases/download/"
MAX_PACK_BYTES = 512 * 1024 * 1024
MAX_FILES = 256
MAX_SPEC_BYTES = 64 * 1024

# Pack types the game distributes. Only types with an engine install interface
# can be built; the others are reserved so a spec cannot claim support early.
BUILDABLE_TYPES = {
    "art-runtime": "installed by tools/assets/acquire.py and read by the client",
    "art-source": "installed by tools/assets/acquire.py for reproducible conversion",
    "tuning": "installed by tools/assets/acquire.py; the client verifies the pins",
}
RESERVED_TYPES = {
    "preset": "no engine pack loader; presets export to the engine worlds/ tree",
    "save": "no shareable current-format save pack; v1.0.0 makes a clean save break",
    "soundscape": "audio distribution is scheduled with the v0.5.0 audio work",
}

_SEMVER_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_PART_RE = re.compile(r"[A-Za-z0-9_.-]{1,255}")
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)),
                   *(f"LPT{i}" for i in range(10))}


def portable_path(value, where="path"):
    """Refuse any path that acquire.py would refuse, and return its parts."""
    if not isinstance(value, str):
        raise SchemaError(f"{where}: not a string")
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or str(path) != value
            or any(part in {"", ".", ".."} for part in value.split("/"))
            or "\\" in value or ":" in value or "\x00" in value):
        raise SchemaError(f"{where}: unsafe path {value!r}")
    for part in path.parts:
        if (not _PART_RE.fullmatch(part) or part.endswith(".")
                or part.split(".")[0].upper() in _RESERVED_NAMES):
            raise SchemaError(f"{where}: non-portable path {value!r}")
    return path.parts


def _identity(item, where):
    size = item.get("size")
    if type(size) is not int or not 0 < size <= MAX_PACK_BYTES:
        raise SchemaError(f"{where}: invalid size")
    if not isinstance(item.get("sha256"), str) or not _SHA_RE.fullmatch(item["sha256"]):
        raise SchemaError(f"{where}: invalid sha256")


def check_pin(pin, where="manifest"):
    """Validate one pack pin in the engine's asset-packs.v1 entry shape.

    Returns the files keyed by path. Raises SchemaError on the first problem.
    File rows may carry extra descriptive keys (mesh counts, bounds), which
    the installer ignores.
    """
    check_keys(pin, {"version", "install_dir", "archive", "files"}, set(), where)
    if not isinstance(pin["version"], str) or not _SEMVER_RE.fullmatch(pin["version"]):
        raise SchemaError(f"{where}: version must be MAJOR.MINOR.PATCH")
    portable_path(pin["install_dir"], f"{where}: install_dir")
    if not pin["install_dir"].endswith("/" + pin["version"]):
        raise SchemaError(f"{where}: install_dir must end with the version")
    archive = pin["archive"]
    check_keys(archive, {"url", "size", "sha256", "uncompressed_size"}, set(), f"{where}: archive")
    _identity(archive, f"{where}: archive")
    url = archive["url"]
    if not isinstance(url, str) or not url.startswith(RELEASE_PREFIX):
        raise SchemaError(f"{where}: archive url must be a release asset of this repository")
    tail = url[len(RELEASE_PREFIX):].split("/")
    if len(tail) != 2 or not all(_PART_RE.fullmatch(part) for part in tail):
        raise SchemaError(f"{where}: archive url must be .../download/<tag>/<archive>")
    if not tail[1].endswith(".tar.gz"):
        raise SchemaError(f"{where}: archive must be a .tar.gz")
    expanded = archive["uncompressed_size"]
    if type(expanded) is not int or not 0 < expanded <= MAX_PACK_BYTES:
        raise SchemaError(f"{where}: invalid uncompressed_size")
    rows = pin["files"]
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_FILES:
        raise SchemaError(f"{where}: files must list 1 to {MAX_FILES} entries")
    files, folded = {}, set()
    for index, row in enumerate(rows):
        row_where = f"{where}: files[{index}]"
        if not isinstance(row, dict) or "path" not in row:
            raise SchemaError(f"{row_where}: missing path")
        portable_path(row["path"], row_where)
        _identity(row, row_where)
        if row["path"].casefold() in folded:
            raise SchemaError(f"{row_where}: duplicate path {row['path']!r}")
        folded.add(row["path"].casefold())
        files[row["path"]] = row
    if [row["path"] for row in rows] != sorted(files):
        raise SchemaError(f"{where}: files must be sorted by path")
    if sum(row["size"] for row in rows) > expanded:
        raise SchemaError(f"{where}: required files exceed uncompressed_size")
    return files


def load_pin(root, relative):
    """Read a committed runtime manifest with the strict JSON loader."""
    path = Path(root) / relative
    if path.is_symlink() or not path.is_file():
        raise SchemaError(f"{relative}: missing regular manifest file")
    pin = load_json_bytes(path.read_bytes(), relative, max_bytes=1024 * 1024, final_lf=True)
    check_pin(pin, relative)
    return pin


def load_spec(root, relative):
    """Load and validate a release-pack spec; return (spec, member bytes by path)."""
    root = Path(root)
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise SchemaError(f"{relative}: missing regular spec file")
    spec = load_json_bytes(path.read_bytes(), relative, max_bytes=MAX_SPEC_BYTES, final_lf=True)
    check_schema_id(spec, SPEC_SCHEMA, relative)
    check_keys(spec, {"schema", "pack", "type", "version", "tag", "archive", "install_dir",
                      "manifest", "members", "compatibility"}, set(), relative)
    if not is_kebab(spec["pack"]):
        raise SchemaError(f"{relative}: pack must be kebab-case")
    kind = spec["type"]
    if kind in RESERVED_TYPES:
        raise SchemaError(f"{relative}: pack type {kind!r} is reserved: {RESERVED_TYPES[kind]}")
    if kind not in BUILDABLE_TYPES:
        raise SchemaError(f"{relative}: unknown pack type {kind!r}")
    version = spec["version"]
    if not isinstance(version, str) or not _SEMVER_RE.fullmatch(version):
        raise SchemaError(f"{relative}: version must be MAJOR.MINOR.PATCH")
    if spec["tag"] != f"{spec['pack']}-v{version}":
        raise SchemaError(f"{relative}: tag must be <pack>-v<version>")
    if spec["archive"] != f"{spec['tag']}.tar.gz":
        raise SchemaError(f"{relative}: archive must be <tag>.tar.gz")
    portable_path(spec["install_dir"], f"{relative}: install_dir")
    if not spec["install_dir"].startswith("game-assets/") or \
            not spec["install_dir"].endswith("/" + version):
        raise SchemaError(f"{relative}: install_dir must be game-assets/<name>/<version>")
    portable_path(spec["manifest"], f"{relative}: manifest")
    if not spec["manifest"].startswith("assets/") or not spec["manifest"].endswith(".json"):
        raise SchemaError(f"{relative}: manifest must be a JSON file under assets/")
    _check_compatibility(spec["compatibility"], relative)
    return spec, collect_members(root, spec, relative)


def _check_compatibility(value, where):
    check_keys(value, {"asset_manifest", "engine_min"}, {"formats"}, f"{where}: compatibility")
    if value["asset_manifest"] != ASSET_MANIFEST_SCHEMA:
        raise SchemaError(f"{where}: compatibility.asset_manifest must be {ASSET_MANIFEST_SCHEMA}")
    if not isinstance(value["engine_min"], str) or not _SEMVER_RE.fullmatch(value["engine_min"]):
        raise SchemaError(f"{where}: compatibility.engine_min must be MAJOR.MINOR.PATCH")
    formats = value.get("formats", [])
    if not isinstance(formats, list) or not all(isinstance(f, str) and f for f in formats) \
            or formats != sorted(set(formats)):
        raise SchemaError(f"{where}: compatibility.formats must be sorted unique strings")


def collect_members(root, spec, where):
    """Map each spec member rule onto repository files; return {archive path: bytes}."""
    root = Path(root)
    rules = spec["members"]
    if not isinstance(rules, list) or not rules:
        raise SchemaError(f"{where}: members must be a non-empty list")
    files, folded = {}, set()
    for index, rule in enumerate(rules):
        rule_where = f"{where}: members[{index}]"
        check_keys(rule, {"from", "to"}, set(), rule_where)
        source, target = rule["from"], rule["to"]
        if not isinstance(source, str) or not isinstance(target, str):
            raise SchemaError(f"{rule_where}: from and to must be strings")
        if source.endswith("/") != target.endswith("/"):
            raise SchemaError(f"{rule_where}: from and to must both be files or directories")
        portable_path(source.rstrip("/"), rule_where)
        portable_path(target.rstrip("/"), rule_where)
        if not source.startswith(("content/", "assets/")):
            raise SchemaError(f"{rule_where}: members must come from content/ or assets/")
        base = root / source
        if source.endswith("/"):
            if base.is_symlink() or not base.is_dir():
                raise SchemaError(f"{rule_where}: missing directory {source}")
            found = []
            for path in sorted(base.rglob("*")):
                if path.is_symlink():
                    raise SchemaError(f"{rule_where}: symlink {path.relative_to(root).as_posix()}")
                if path.is_file():
                    found.append((target + path.relative_to(base).as_posix(), path))
            if not found:
                raise SchemaError(f"{rule_where}: no files under {source}")
        else:
            if base.is_symlink() or not base.is_file():
                raise SchemaError(f"{rule_where}: missing file {source}")
            found = [(target, base)]
        for name, path in found:
            portable_path(name, rule_where)
            if name.casefold() in folded:
                raise SchemaError(f"{rule_where}: duplicate member {name}")
            folded.add(name.casefold())
            files[name] = path.read_bytes()
    if len(files) > MAX_FILES:
        raise SchemaError(f"{where}: more than {MAX_FILES} members")
    if sum(len(data) for data in files.values()) > MAX_PACK_BYTES:
        raise SchemaError(f"{where}: members exceed {MAX_PACK_BYTES} bytes")
    return dict(sorted(files.items()))


def archive_bytes(files):
    """Build the reproducible .tar.gz for {member path: bytes}."""
    raw = io.BytesIO()
    with tarfile.TarFile(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as output:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            output.addfile(info, io.BytesIO(data))
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", compresslevel=0, mtime=0) as output:
        output.write(raw.getvalue())
    return compressed.getvalue()


def pin_for(spec, files, archive):
    """Return the asset-packs.v1 entry for a built archive, in the engine's key order."""
    return {
        "version": spec["version"],
        "install_dir": spec["install_dir"],
        "archive": {
            "url": f"{RELEASE_PREFIX}{spec['tag']}/{spec['archive']}",
            "size": len(archive),
            "sha256": hashlib.sha256(archive).hexdigest(),
            "uncompressed_size": len(gzip.decompress(archive)),
        },
        "files": [{"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in sorted(files.items())],
    }


def verify_archive(data, pin, where="archive"):
    """Apply acquire.py's archive checks to archive bytes against a pin."""
    files = check_pin(pin, where)
    archive = pin["archive"]
    if len(data) != archive["size"] or hashlib.sha256(data).hexdigest() != archive["sha256"]:
        raise SchemaError(f"{where}: archive size or sha256 differs from the pin")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            expanded = stream.read(archive["uncompressed_size"] + 1)
    except (OSError, EOFError) as exc:
        raise SchemaError(f"{where}: not a gzip stream: {exc}") from None
    if len(expanded) != archive["uncompressed_size"]:
        raise SchemaError(f"{where}: decompressed size differs from the pin")
    seen = set()
    try:
        with tarfile.open(fileobj=io.BytesIO(expanded), mode="r|") as source:
            for member in source:
                row = files.get(member.name)
                if (not member.isfile() or row is None or member.name in seen
                        or member.size != row["size"] or member.pax_headers):
                    raise SchemaError(f"{where}: unexpected archive member {member.name!r}")
                body = source.extractfile(member).read()
                if hashlib.sha256(body).hexdigest() != row["sha256"]:
                    raise SchemaError(f"{where}: member {member.name!r} differs from the pin")
                seen.add(member.name)
    except tarfile.TarError as exc:
        raise SchemaError(f"{where}: unreadable tar stream: {exc}") from None
    if seen != files.keys():
        raise SchemaError(f"{where}: archive is missing required files")


def manifest_text(pin):
    """Serialise a pin exactly as the committed runtime manifests are written."""
    return json.dumps(pin, indent=2) + "\n"
