# Engine compatibility fixtures

Moving game code out of the engine ([#6](https://github.com/d-addison/luminumbra-game/issues/6),
[#7](https://github.com/d-addison/luminumbra-game/issues/7)) must not change what a
world computes. These fixtures record what a pinned engine build produces before
anything moves, so each extraction slice can prove it produces the same values.
They are the evidence for [#5](https://github.com/d-addison/luminumbra-game/issues/5).

The fixtures live in `docs/evidence/engine-compat/`. `index.json` names the
engine revision they were captured from and the sha256 of every fixture.

## What is captured

Every case runs the headless `luminumbra_server_app`. Nothing starts the client
or opens a window. All cases use seed `1337`, the `default` preset and 90 ticks
(three seconds at 30 Hz).

| Case | Engine mode | Pins |
|---|---|---|
| `empty-default` | `--smoke --sim-budget` | Shipping defaults: world hash, sub-hashes, entity counts, the ordered per-stage work trace |
| `default-off` | `--smoke --sim-budget` with every `sim.*` gate set to `enabled: false` | What a world computes with no optional simulation |
| `populated` | `--smoke --sim-budget` with the fixed ecology and planted rosters | Ecology, plant, scent and entity sub-hashes, roster counts, every game stage's work |
| `populated-water` | populated `--smoke --water-hash-trace` | The per-tick water hash |
| `populated-moving` | populated `--smoke-moving --avail-trace` | A moving streaming anchor and per-tick chunk availability |
| `populated-continuation` | `--populated-continuation` | Save at the midpoint, reload, continue: creature projection, ids and region transitions equal the uninterrupted run |

`config-positions.json` records the engine's configuration schema
(`ConfigSchema.json`): every key and parameter in order, which keys are hashed
into `config:v1`, and the owner the [extraction plan](extraction-plan.md)
proposes for each simulation key. Game registration (#7) must reproduce these
positions, because the configuration hash depends on them.

The `sim_budget.stages` list is in the order the engine runs its stages. Each
stage's `work.work` array has one entry per tick, starting at `work.first_tick`.
That order and those counts are the oracle for scheduling game stages through
the engine's phase scheduler.

## How a capture stays deterministic

- Each case runs in two separate processes, each with a fresh runtime root (the
  engine's `data/` and presets, and an empty save directory). The two normalised
  results must be identical, or nothing is written. Inside each process the engine
  also runs and compares its own replay.
- Normalisation keeps only values the engine reports as deterministic. It drops
  wall-clock members (any name ending `_ms`, `wall_seconds`), the generated-by
  text and world ids. Fractional numbers are stored as exact decimal strings.
- Normalisation refuses any artifact member it does not know. A new engine field
  must be classified in `tools/lumlib/engine_compat.py` before it can be captured.
- Save files are not committed. Saves are checked through the engine's own
  save, reload and continue comparison in the continuation case.

There are no timing gates. Timing evidence belongs to the engine's profiling
milestone.

## Capturing and checking

Build `luminumbra_server_app` from a clean engine checkout at a known commit,
then from this repository's root:

```sh
python3 -B tools/capture_engine_compat.py \
    --server <build>/bin/luminumbra_server_app \
    --engine-root <engine checkout> \
    --engine-revision <full engine commit sha> \
    --work <empty scratch directory>
```

That writes every fixture and `index.json`. To check an engine build against the
committed fixtures without writing anything, add `--check` (optionally with
`--cases <case> ...`). The check ignores the engine revision and reports every
observed difference by path. An extraction slice is ready when `--check` passes
on the engine and game revisions it produces.

`tools/validate_content.py` checks the committed fixtures without running the
engine. It requires canonical encoding, matching case definitions and digests,
run-equals-replay agreement, no wall-clock or local-path data, and one engine
revision across the index.

## What these fixtures do not cover

- **Save, load and resimulate (`--heavy`).** At the captured engine revision the
  engine's own heavy oracle fails. With the engine gate's arguments
  (`--heavy --ticks 60 --heavy-resim 30`) the loaded session breaks the boot
  water-settle contract: it reports no water chunks while regional water is on.
  With the ecology and planted rosters, the authoritative state also fails to
  round-trip: the creature, ecology, plant and region sub-hashes differ between
  save and load. The tooling already normalises heavy artifacts; add a heavy
  case once the engine oracle passes.
- **Call order inside a stage.** `sim_budget` counts work per stage. It does not
  record the order of calls inside the `creatures` and `crops` stages. That needs
  an engine trace hook (see the extraction plan, item 7 under "What blocks #6 and
  #7").
- **Edited terrain.** The headless smoke has no terrain-edit roster, so player
  edits are covered only by the save and load cases.
- **Client, Windows and packaged runs.** Native captures, Windows runs and
  packaged acceptance are owner-window work. They are not part of these fixtures.
- **Network and replay files.** Replay and lockstep admission use the same
  configuration and content identities these fixtures pin, but no replay file is
  committed.
