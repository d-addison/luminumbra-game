#!/usr/bin/env python3
"""Check the engine pin and keep the standalone launchers on the installed SDK.

Usage: python3 -I -B tools/check_launchers.py [--root DIR]

config/engine-pin.json names the reviewed engine commit and the installed SDK
package, version and components the launchers request. The launcher sources
under launchers/ may include only standard headers and the public headers the
installed SDK ships, and the CMake project may reach the engine only through
find_package(Luminumbra ... CONFIG REQUIRED) with package registries disabled.
No engine source path, private header, subdirectory or fetched copy is allowed.

Exit codes: 0 ok; 1 a check failed; 2 usage. One "PATH: reason" line per problem.
"""

import argparse
import os
import re
import sys
from pathlib import Path

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib.diagnostics import printable  # noqa: E402
from lumlib.schema import SchemaError, check_keys, check_schema_id, load_json_bytes  # noqa: E402

PIN = "config/engine-pin.json"
PIN_SCHEMA = "luminumbra.game.engine-pin.v1"
LAUNCHERS = "launchers"
# Components and headers installed by the engine's tools/sdk project.
SDK_COMPONENTS = {"ABI", "ModuleContracts", "Runtime", "SimulationClock", "Commands"}
SDK_HEADERS = {
    "luminumbra/abi/luminumbra_abi.h",
    "luminumbra/abi/body_feature.h",
    "luminumbra/body/Feature.h",
    "luminumbra/modules/ModuleRegistry.h",
    "luminumbra/modules/PhaseScheduler.h",
    "luminumbra/core/SimulationClock.h",
    "luminumbra/core/CommandRegistry.h",
}
SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".h", ".hpp"}
_SHA_RE = re.compile(r"[0-9a-f]{40}")
_VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?")
_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.MULTILINE)
_STD_HEADER_RE = re.compile(r"[a-z_0-9]+")
_FIND_RE = re.compile(r"find_package\(\s*Luminumbra\s+\$\{_sdk_version\}\s+EXACT\s+CONFIG\s+REQUIRED\b")
_FORBIDDEN_CMAKE = (
    "add_subdirectory", "include_directories", "FetchContent", "ExternalProject",
    "link_directories", "luminumbra_common", "luminumbra_client", "luminumbra_server",
    "CMAKE_FIND_USE_PACKAGE_REGISTRY TRUE",
)
_FORBIDDEN_SOURCE = ("luminumbra_common", "luminumbra_client", "luminumbra_server", "../")


def check_pin(root):
    pin = load_json_bytes((Path(root) / PIN).read_bytes(), PIN, max_bytes=64 * 1024, final_lf=True)
    check_schema_id(pin, PIN_SCHEMA, PIN)
    check_keys(pin, {"schema", "repository", "ref", "commit", "engine_version", "sdk"}, set(), PIN)
    if pin["repository"] != "d-addison/luminumbra":
        raise SchemaError(f"{PIN}: repository must be d-addison/luminumbra")
    if not isinstance(pin["ref"], str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,64}", pin["ref"]):
        raise SchemaError(f"{PIN}: invalid ref")
    if not isinstance(pin["commit"], str) or not _SHA_RE.fullmatch(pin["commit"]):
        raise SchemaError(f"{PIN}: commit must be a full 40-character lowercase sha")
    match = isinstance(pin["engine_version"], str) and _VERSION_RE.fullmatch(pin["engine_version"])
    if not match:
        raise SchemaError(f"{PIN}: engine_version must be MAJOR.MINOR.PATCH[-pre]")
    sdk = pin["sdk"]
    check_keys(sdk, {"package", "version", "source_dir", "components"}, set(), f"{PIN}: sdk")
    if sdk["package"] != "Luminumbra" or sdk["source_dir"] != "tools/sdk":
        raise SchemaError(f"{PIN}: sdk must be the Luminumbra package from tools/sdk")
    numeric = ".".join(match.group(i) for i in (1, 2, 3))
    if sdk["version"] != numeric:
        raise SchemaError(f"{PIN}: sdk.version must be {numeric}, the numeric engine_version")
    components = sdk["components"]
    if (not isinstance(components, list) or not components
            or components != sorted(set(components)) or not set(components) <= SDK_COMPONENTS):
        raise SchemaError(f"{PIN}: sdk.components must be sorted unique installed SDK components")
    return pin


def _files(root, suffixes=None, name=None):
    base = Path(root) / LAUNCHERS
    for path in sorted(base.rglob("*")):
        if path.is_symlink():
            yield path, "symlink"
        elif path.is_file() and ((suffixes and path.suffix in suffixes) or path.name == name):
            yield path, None


def check_sources(root):
    problems = []
    base = Path(root) / LAUNCHERS
    if not base.is_dir():
        return [f"{LAUNCHERS}: missing launcher directory"]
    for path, issue in _files(root, SOURCE_SUFFIXES):
        rel = path.relative_to(root).as_posix()
        if issue:
            problems.append(f"{rel}: {issue} is not allowed")
            continue
        text = path.read_text(encoding="utf-8")
        for token in _FORBIDDEN_SOURCE:
            if token in text:
                problems.append(f"{rel}: refers to {token!r}; use the installed SDK only")
        for kind, header in _INCLUDE_RE.findall(text):
            if kind == "<" and (header in SDK_HEADERS or _STD_HEADER_RE.fullmatch(header)):
                continue
            if kind == '"' and "/" not in header and (path.parent / header).is_file():
                continue
            problems.append(f"{rel}: include {header!r} is not an installed SDK or standard header")
    lists = [p for p, _ in _files(root, name="CMakeLists.txt")]
    if not lists:
        problems.append(f"{LAUNCHERS}/CMakeLists.txt: missing")
    for path in lists:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
        for token in _FORBIDDEN_CMAKE:
            if token in code:
                problems.append(f"{rel}: {token!r} would reach past the installed SDK")
        for line in re.findall(r"target_link_libraries\(([^)]*)\)", code):
            for item in line.split()[1:]:
                if item not in {"PRIVATE", "PUBLIC", "INTERFACE"} and not item.startswith("Luminumbra::"):
                    problems.append(f"{rel}: links {item!r}; only Luminumbra:: SDK targets are allowed")
    top = Path(root) / LAUNCHERS / "CMakeLists.txt"
    if top.is_file():
        code = top.read_text(encoding="utf-8")
        if not _FIND_RE.search(code):
            problems.append(f"{LAUNCHERS}/CMakeLists.txt: must find_package(Luminumbra ${{_sdk_version}} "
                            "EXACT CONFIG REQUIRED ...) from the pin")
        for setting in ("CMAKE_FIND_USE_PACKAGE_REGISTRY FALSE",
                        "CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY FALSE"):
            if setting not in code:
                problems.append(f"{LAUNCHERS}/CMakeLists.txt: must set {setting}")
    return problems


def check(root):
    problems = []
    try:
        check_pin(root)
    except (SchemaError, OSError) as exc:
        problems.append(str(exc))
    problems.extend(check_sources(root))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the engine pin and launcher sources.")
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: --root {printable(args.root)} is not a directory")
        return 2
    problems = check(root)
    for problem in problems:
        print(printable(problem))
    if problems:
        return 1
    print("launchers ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
