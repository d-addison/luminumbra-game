# Content layout and repository checks

This page describes how game content is laid out in the repository, how the
registry and the public tree guard work, and how CI runs. It covers only the
checks in this repository; the engine lives elsewhere.

## Layout

```
content/
  audio/        environmental soundscape, acoustic profiles and event coverage
  presets/      engine-format generation presets (JSON, glob-validated)
  scenes/       scene definitions
  workloads/    workload definitions
  sim/          simulation parameters
  items/        item definitions
  motion/       motion-history fixtures and history-reset trigger catalogue
  ui/           game screen and HUD registrations
  diagnostics/  game commands, widgets, inspectors and capture context
  rules/        rule and content composition
  rendering/    graphics presets, render acceptance scenes and parity data
  multiplayer/  session flows, server browser, AI players and preview matrices
  players/      player avatar appearance
assets/
  <name>/       release-pack specs (pack.json) and committed pins (runtime-manifest.json)
tools/
  lumlib/       stdlib-only helpers shared by the scripts (schema loading, identity, traversal)
  validators/   content validator registry (one module per content family)
  validate_public_tree.py
  validate_content.py
tests/
  fixtures/     small engine-format and .traversal samples used by the tests
```

Every JSON file under `content/` carries a top-level `schema` key unless a
registered glob pattern claims it. Schema ids follow the convention
`luminumbra.game.<kind>.v1`, for example `luminumbra.game.items.v1`. A new
incompatible shape gets a new suffix; the old id stays registered until its
files are migrated.

H1 simulation authoring uses the accepted engine policy identifier
`luminumbra.distant_policy.v1` and the new population identifier
`luminumbra.game.region-population.v1`. See [simulation authoring](simulation-authoring.md)
for its separate inventory pin, exact schemas, export transaction and runtime gates.
H2 uses `luminumbra.game.items.v1`; see [item authoring](items-authoring.md) for its
type identities, strict catalogue limits, shared export and pending runtime gates.
The screen, diagnostics and composition manifests describe what the game will
register through engine services; see [engine surfaces](engine-surfaces.md).
Composition is checked against the engine SystemConfig pin in
`tools/lumlib/engine_config_inventory.json`, refreshed with
`tools/pin_engine_config.py`.

The v0.7.0 rendering data uses `luminumbra.game.graphics-settings.v1`,
`luminumbra.game.render-scene-acceptance.v1` and `luminumbra.game.render-parity-matrix.v1`;
see [rendering foundation data](rendering-foundation.md).

The v0.4 multiplayer groundwork uses `luminumbra.game.mp-session-flows.v1`,
`luminumbra.game.mp-browser.v1`, `luminumbra.game.mp-connections.v1` (user profile
data, never shipped in `content/`), `luminumbra.game.avatar-appearance.v1`,
`luminumbra.game.ai-players.v1` and `luminumbra.game.mp-previews.v1`. See
[multiplayer authoring](multiplayer-authoring.md) for their rules and engine blockers.

Environmental audio uses `luminumbra.game.soundscape.v1`,
`luminumbra.game.acoustic-profiles.v1` and `luminumbra.game.audio-event-coverage.v1`;
see [audio authoring](audio-authoring.md).

Release packs and their checks are described in [pack distribution](pack-distribution.md).

## Validator registry

`tools/validators/` is a package. Each module in it is discovered with
`pkgutil.iter_modules` and imported as `validators.<name>`. A module may define:

- `SCHEMAS`: maps a schema id to `fn(path, obj, ctx) -> list[str]`. Called for
  each JSON file whose `schema` key equals that id.
- `GLOBS`: maps an fnmatch pattern relative to the repository root (posix
  separators) to `fn(path, text, ctx) -> list[str]`. Used for files that cannot
  carry a `schema` key, such as engine-format presets and `.traversal` files.

`ctx` is a `Context(root, allow_pending, release)` with an optional `raw` field.
Schema validators receive the same captured bytes used to parse the document.
Problems are strings of the
form `PATH: reason`. Duplicate schema ids or glob patterns across modules are an
error, reported by `discover()`. A validator that raises is reported as a
problem and does not stop the run.

Later content families add a module to the package; the shared script does not
change.

## Content validation

`tools/validate_content.py --root DIR` walks `content/`:

- Every file is captured once with a bounded regular-file read (at most 1 MiB).
  Every `.json` file is parsed with `lumlib.schema.load_json_bytes`. Parse errors
  and duplicate keys are problems.
- A JSON file matched by a glob pattern is handed to that glob validator and does
  not need a `schema` key.
- Any other JSON file must be an object whose `schema` is registered.
- Every non-JSON file must match a glob pattern, or it is reported as
  `unrecognised content file`.
- Symlinks under `content/` are refused.
- JSON files under `docs/evidence/` use the same rules: a top-level `schema` must
  be registered (the download verification record is checked by
  `validators/evidence.py`), and an unregistered or future id such as `...v999`
  is reported as `schema 'X' is not registered`. Non-JSON files there are left to
  the public tree guard. A symlink or non-directory `docs/evidence` is refused.

If neither `content/` nor any JSON file under `docs/evidence/` exists, the script
prints `no content/ directory` and exits 0.

## Pending entries: `--allow-pending` and `--release`

With no flag, entries marked pending are refused. `--allow-pending` permits them
during development. `--release` refuses them and sets `release=True` in the
validator context. The two flags are mutually exclusive.

## Public tree guard

`tools/validate_public_tree.py --root DIR` inspects the tracked files of the
repository (with `--worktree`, also untracked non-ignored files). Without git it
walks the tree and skips `.git`. For each file it refuses:

- symlinks;
- files larger than 1 MiB (1048576 bytes);
- forbidden extensions, matched case-insensitively: audio, archives,
  executables and libraries, saves and chunks, logs and dumps, SDK blobs;
- files whose first 16 bytes match a known container or executable signature;
- text-zone files (Markdown, JSON, Python, C/C++, YAML, text, `.traversal`,
  `.gitignore`, and files without an extension) that contain NUL bytes or are
  not valid UTF-8;
- in the strict zones `content/` and `docs/evidence/`: CR bytes, a UTF-8 BOM,
  a missing final LF, and `.json` files that do not parse;
- files whose leading bytes match an archive, executable or media signature
  (ZIP, 7z, gzip, xz, bzip2, RAR, ELF, PE, Mach-O, and the others listed in the
  tool), whatever their extension;
- in every text file: absolute local path shapes and credential-shaped strings.
  For `.json` files these checks also run on the decoded keys and string values,
  so escaped forms such as `\` or `\/` are caught. A JSON nesting depth that
  the parser refuses is reported as `json nesting is too deep` in the strict zones.

The guard is a tripwire, not a proof of absence. It catches what it knows how to
recognise. A clean run does not show that the repository is free of private
material, and a reviewer still reads the diff.

## Public and private boundary

The repository is public. Saves, logs, audio, SDK payloads, captures and reports
are private evidence. Only hashes and counts of such material may be committed,
never the material itself. `docs/evidence/` may hold verification records, but
those records must follow the strict-zone rules above.

## How CI runs

The workflow is `.github/workflows/ci.yml`. It runs on pushes to `main`, on pull
requests to `main`, and on manual dispatch.

- Matrix: `ubuntu-24.04` on push; `ubuntu-24.04` and `windows-2022` on pull
  requests.
- Steps: checkout (no persisted credentials), unit tests, the public tree guard,
  and content validation with `--allow-pending`.
- The scripts use the Python standard library only. Nothing is installed and
  there is no network access beyond checkout.
- Scripts run as `python -I -B`: `-B` disables bytecode writing and `-I` ignores PYTHONDONTWRITEBYTECODE.

## Local check policy

Local checks in this repository are limited to a syntax check that parses a
file's AST without executing it. Builds, game runs and test runs are not part of
the local policy for this workstream; CI runs the tests.

The H1 slice explicitly authorizes Python stdlib unittest with a clone-local
TMPDIR, deleted afterwards. That task-specific exception permits author checks
without authorizing engine builds, native/Blender/GPU work or network access.

## Engine baseline

The engine baseline pin for this content is
`b56cdba12e425ed2786778d5b02c98ba61466584`. Content generated for a different
engine revision is not valid under this layout until it is re-validated against
the pin.

The `cave_dense` preset export supersedes that preset baseline with revision 9;
see [distant-world scenes](distant-world-scenes.md#the-cave_dense-preset) for its
canonical preset checksum and file hash. Historical traversal workloads retain
their frozen revision 6 fixtures and pins.

H1 species and biome content instead use the separately reviewed inventory pin
`fe22e6bb8eb7a5acbb05586103d85502755e56c9` (engine devel, 2026-12-18) in
`tools/lumlib/engine_inventory.json`; it does not repin existing terrain/workloads.

Motion-history fixtures in `content/motion/` pin the engine motion contract
revision separately; see [motion-history fixtures](motion-history-fixtures.md).
