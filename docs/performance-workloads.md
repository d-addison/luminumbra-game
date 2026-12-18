# Performance workloads

This page describes the deterministic traversal workloads used for render and
streaming benchmarks, how their sources are validated, and which evidence is
still outstanding. The scripts mirror engine `devel` fixtures under
`tools/perf/fixtures/` at preset revision 9.

## Purpose

A workload is a scripted camera path with a fixed seed, preset, preset revision
and duration. The game repository keeps the workload source as JSON under
`content/workloads/`. A pinned source emits a canonical traversal text file
under `content/workloads/traversal/`, which the engine client replays during a
render benchmark: `luminumbra.traversal.v1` for a speed-driven camera polyline,
or `luminumbra.traversal.v2` for a scripted workload with keyed camera ticks,
actions and an optional `commit_and_bake` checkpoint.

Only the source and the committed traversal are public. Render reports are
private. A receipt under `content/receipts/` records hashes and verdicts of a
native run, never the report itself.

## Timing evidence belongs to engine v0.8.0

All timing and profile evidence, and every A/B timing bar, moved to the engine
milestone v0.8.0 (profiling and optimization), tracked by the engine issue for
per-frame render timing distributions. This repository defines the
deterministic workloads now (routes, seeds, presets, action counts and
checkpoints). Captured reports, floor verdicts and receipts are produced under
that milestone. Nothing here claims native evidence.

## The three workloads

All three are pinned, use seed `424242`, last 60 s at 30 ticks/second (1800
ticks) and move at 8 m/s. Each emitted traversal equals its engine fixture byte
for byte; the copies live in `tests/fixtures/` and the tests compare them.

| Workload | Engine workload | Preset (revision) | Preset identity | Content identity | Points | Actions | `commit_and_bake` | Engine fixture |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `surface-flight` | `camera-traversal` (traversal v1) | `default` (9) | `f204372e7e97450d` | `6842380690415991833` | 3 | 0 | none | `surface-flight.traversal` |
| `cave-walk` | `cave` (traversal v2) | `cave_dense` (9) | `dd8b34e77fc8ee3d` | `14769766832214642539` | 4 | 15 (14 at tick 0, 1 at tick 120) | 180 | `far-cave-dense.traversal` |
| `edited-world-tour` | `edit` (traversal v2) | `default` (9) | `f204372e7e97450d` | `6842380690415991833` | 6 | 28 (4 digs, 24 fills, last at 1360) | 1380 | `far-edited.traversal` |

- `surface-flight` flies along +X at y 80 from x 8 to x 488.
- `cave-walk` starts at 260 m and descends through a shaft that the tick-0
  preparation digs open, into a gallery at y -24. A measured dig at tick 120
  finishes the tunnel and `commit_and_bake` runs at tick 180. It measures render
  and streaming cost only; it does not exercise walking, activation or wildlife.
- `edited-world-tour` cuts a pit with four radius-5 m digs at (8, 8) from y 16
  down to y -8. It then raises a ridge with radius-8 m fills at x 48, 56, 64 and
  72 from y 8 to y 68, one every 40 ticks. `commit_and_bake` at tick 1380 commits
  the edited snapshot. The camera orbits the site from 120 m and holds the final
  pose from tick 1360. Engine traversal v2 has no snapshot action, so the
  earlier snapshot events are replaced by that checkpoint.

Preset identities are recomputed by the tests from
`tests/fixtures/engine-default-preset-rev9.json` and
`tests/fixtures/engine-cave_dense-preset-rev9.json`, copies of the engine
`worlds/atlas/presets/` files. Content identities are the engine's offline
`ComputeTerrainParamsHash` values from its far-world fixture provenance; the
native identity echo is still the final check. The revision 6 pins
(`026f24207a8ffc7e`, `ebf1507e76482151`) remain valid only for legacy
`luminumbra.game.workload.v1` sources, because new worlds use the revision 9
presets and the revision 6 set serves old saves.

## Workload source rules (`luminumbra.game.workload.v2`)

- Required keys: `schema`, `id`, `workload`, `description`, `preset`,
  `preset_revision`, `seed`, `duration_seconds`, `tick_rate`, `speed_mps`,
  `pins`, `status`, `points`, `actions`, `commit_and_bake`, `engine_reference`,
  `native`. Unknown keys are refused.
- `workload` is `camera-traversal` (emits traversal v1) or one of the engine
  scripted kinds `cave`, `edit`, `region_crossing`, `save_load`, `menu_entry`
  (emits traversal v2).
- `preset_revision` is an integer in `[6, 9]`, the range the engine reader accepts.
- `id`, `preset`, `seed`, `tick_rate`, `duration_seconds`, `speed_mps`, `pins`
  and `native` follow the v1 rules below.
- `engine_reference` is null or `tools/perf/fixtures/<name>.traversal`, the
  engine fixture the source mirrors.
- A pinned `camera-traversal` source has 5-number points `[x, y, z, yaw, pitch]`,
  `actions` `[]` and `commit_and_bake` null. The v1 rules apply: no zero-length
  segment, and the path is at least `duration_seconds * speed_mps` long.
- A pinned scripted source has keyed points `[tick, x, y, z, yaw, pitch]` and
  actions `[tick, name, x, y, z, radius]`. The engine reader rules apply:
  - Point ticks start at 0, strictly increase and end at `expected_ticks`.
    Coordinates are within 32000 and `abs(pitch) < 90`.
  - At most 64 actions. Ticks are in `[0, expected_ticks)` and never decrease,
    and nonzero ticks are distinct.
  - `dig` and `fill` take a radius in `(0, 16]`. Other actions take a zero
    position and radius. Only `cave` digs may run at tick 0.
  - Action names must match the workload: `cave` is all digs starting at tick 0;
    `edit` is digs and fills; `region_crossing` has none; `save_load` is
    `save, reload`; `menu_entry` is `menu_open, settings_open, settings_close,
    menu_close, main_menu, enter_world`.
  - `commit_and_bake` is only for `cave` and `edit`. It follows the last action
    tick (which must be nonzero) and is at most `expected_ticks`. A `cave` script
    with a measured (nonzero) dig requires it.
- A `pending-discovery` source has `points`, `actions` and `commit_and_bake` null.

## Legacy workload source rules (`luminumbra.game.workload.v1`)


- Required keys: `schema`, `id`, `kind`, `description`, `preset`, `seed`,
  `duration_seconds`, `tick_rate`, `speed_mps`, `pins`, `status`, `points`,
  `events`, `native`. Unknown keys are refused.
- `id` is lowercase kebab-case and equals the file stem. `kind` is
  `camera-traversal`. `preset` uses `[a-z0-9_-]+`.
- `seed` is an integer in `[0, 4294967295]`. `tick_rate` is 30.
- `duration_seconds * tick_rate` must be within `1e-9` ticks of an integer in
  `[1, 18000]`, the engine tolerance. The check uses exact decimal arithmetic, and
  the expected tick count is the nearest integer to the product. So
  `0.03333333333333333` is one tick, while `0.0333334` (1.000002 ticks) is refused.
- `speed_mps` is greater than 0. Exponent number tokens (`8e0`, `1E-8`) are refused
  when the file is parsed, so no validator sees them. Numbers are rendered in
  fixed-point form, so `0.00000001` stays `0.00000001`.
- `pins.preset_identity` is null or 16 lowercase hex digits.
  `pins.content_identity` is null or 1 to 20 decimal digits.
- `status` is `pinned` or `pending-discovery`.
- `points` must be null while `status` is `pending-discovery`; an array, even an
  empty one, is refused. A pinned workload needs both pins and an array of 2 to
  1024 `[x, y, z, yaw, pitch]` rows.
- `events` holds at most 16 entries. Ticks are integers in `[1, expected_ticks]`
  and strictly ascending. Event ids are kebab-case and unique. An `edit` event
  has `x`, `y`, `z` (numbers; null only while the workload is pending), `radius_m`
  (greater than 0), and `mode` (`fill` or `dig`). A pinned workload's edits need
  coordinates, so null coordinates are refused with `events[i] null coordinates
  are refused for a pinned workload`. A `snapshot` event has no other keys. No
  other kinds exist, and there is no material field.
- `native.commands` is `docs/performance-workloads.md`. `native.receipt` is null
  or a `.json` path under `content/receipts/`. No component of that path may
  contain `:`, so Windows drive syntax is refused. In release mode the receipt
  must be set (`native.receipt must be set in release mode`), must resolve
  (following symlinks) to an existing file directly under `content/receipts/`,
  must parse strictly, must have schema `luminumbra.game.traversal-receipt.v1`
  and name this workload, and must pass the receipt validator in release mode.
  A link that resolves outside `content/receipts/` is refused.

A pinned workload is also validated with the strict v1 traversal rules:

- 2 to 1024 points; 18000-tick cap; tick rate 30; preset revision 6;
  `cold_cache true`.
- No zero-length segments.
- Path length is at least `duration_seconds * speed_mps`.
- Coordinates have absolute value at most 32000. Pitch satisfies
  `abs(pitch) < 90`.
- Traversal text is LF only, with a single final LF, no blank lines and no BOM.

## Pending semantics

- `pending-discovery` workloads are refused by default. They are accepted only
  with `--allow-pending`.
- The release gate (`tools/validate_content.py --release`) refuses any workload
  that is not `pinned`, any workload with null pins, any workload whose
  `native.receipt` is null or does not resolve to a bound, release-valid
  receipt, and any event with null coordinates.
- `emit` refuses pending workloads and v1 workloads with events.
- A pinned v1 workload with events is valid as a source but has no emitted
  traversal; scripted edits use `luminumbra.game.workload.v2` instead.

## Commands

```
python3 -I tools/traversal_tool.py validate --root . [--allow-pending]
python3 -I tools/traversal_tool.py emit content/workloads/surface-flight.json [-o OUT]
python3 -I tools/traversal_tool.py check --root .
python3 -I tools/traversal_tool.py identity PRESET_JSON
```

- `validate` checks every file under `content/workloads/`.
- `emit` prints (or writes) the canonical traversal for a pinned source (v2, or
  v1 without events).
- `check` confirms that each pinned, emittable workload has a committed
  `.traversal` file equal to its emitted text, and that each committed
  `.traversal` has an emittable source. It is `validate --allow-pending`.
- `identity` prints the preset identity of an engine-format preset file. It
  refuses values outside the preset value space.

## Traversal receipts (`luminumbra.game.traversal-receipt.v1`)

A receipt must live at `content/receipts/<name>.json`; any other location is
refused with `receipts must live under content/receipts/`. It records one native
benchmark cell.
Its keys are `schema`, `workload`, `cell_id`, `profile` (`quality` or
`performance`), `display` (`3840x1600` or `3440x1440`), `report_sha256`,
`verdict` (`pass`, `fail`, or `unevaluated`), `verdict_sha256`,
`traversal_sha256`, `preset_identity`, `content_identity`, `adapter` (containing
`RTX 5070 Ti`), `engine_revision` and `game_revision` (40 lowercase hex digits
each).

The validator checks that the workload exists and that its non-null pins equal
the receipt's identities. When `content/workloads/traversal/<workload>.traversal`
exists, `traversal_sha256` must equal its SHA-256. In release mode the verdict
must be `pass`. No receipts are committed yet.

## Qualification (engine v0.8.0)

The render floor and the qualification matrix belong to the engine acceptance
work, not to this repository. The matrix is `tools/perf/qualification/matrix.json`
in the engine tree. The floor check is `validate_render_capture.py --enforce-floor`.

- Each traversal needs 4 reports: 2 profiles (quality, performance) by 2 displays
  (3840x1600, 3440x1440). Three traversals need 12 reports in total.
- The qualification matrix defines 36 cells, which include the six fixed views.
- A successful run of the capture checker on its own is not qualification. The
  floor verdict and the matrix cells must both be satisfied.

Native commands for one cell use the client flags from the engine
`docs/render-benchmark.md`. Traversal v1 (`surface-flight`) uses artifact
schema v3; traversal v2 (`cave-walk`, `edited-world-tour`) needs artifact schema
v4, selected explicitly:

```
luminumbra_client_app --no-audio --hidden-window --render-benchmark OUT.json --render-benchmark-schema v3 --capture-size 3840x1600 --perf-profile quality --traversal content/workloads/traversal/surface-flight.traversal
luminumbra_client_app --no-audio --hidden-window --render-benchmark OUT.json --render-benchmark-schema v4 --capture-size 3440x1440 --perf-profile performance --traversal content/workloads/traversal/<id>.traversal
python3 tools/perf/validate_render_capture.py OUT.json --qualified-renderer 'NVIDIA GeForce RTX 5070 Ti' --traversal content/workloads/traversal/<id>.traversal --enforce-floor
```

The reports (`OUT.json`) stay private. Only `report_sha256` and
`verdict_sha256` go into a receipt.

## Native handoff

Everything in this table is execution-bound, belongs to engine milestone
v0.8.0 and has not been run.

| Item | Status | Owner | Candidate identity | Commands | Receipts to produce | Completion |
| --- | --- | --- | --- | --- | --- | --- |
| Qualified benchmark runs for `surface-flight` (4 cells) | NEEDS-NATIVE-RUN (v0.8.0) | Operator on the qualified machine | Release candidate git SHA plus archive SHA-256 | Native commands above, schema v3 | 4 traversal receipts, verdict `pass` | 4 receipts with verdict pass |
| Qualified benchmark runs for `cave-walk` (4 cells) | NEEDS-NATIVE-RUN (v0.8.0) | Operator on the qualified machine | Release candidate git SHA plus archive SHA-256 | Native commands above, schema v4, `<id>` = `cave-walk` | 4 traversal receipts, verdict `pass` | 4 receipts with verdict pass |
| Qualified benchmark runs for `edited-world-tour` (4 cells) | NEEDS-NATIVE-RUN (v0.8.0) | Operator on the qualified machine | Release candidate git SHA plus archive SHA-256 | Native commands above, schema v4, `<id>` = `edited-world-tour` | 4 traversal receipts, verdict `pass` | 4 receipts with verdict pass |
| Native identity echo of the revision 9 pins | NEEDS-NATIVE-RUN | Operator on the qualified machine | Engine `devel` at the capture | Echoed `preset_identity` and `content_identity` of each run | None; a mismatch is a source update | Echoes equal the pins |

Completion of the workload qualification is 12 traversal receipts with verdict
`pass`, one per cell of the three traversals' 4-cell sets.
