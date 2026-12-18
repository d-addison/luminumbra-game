# Engine-hosted content inventory

Part of the work to move authored content out of the engine (#8). The record
`docs/evidence/engine-hosted-content.json` lists every file under the engine's
`data/` and `worlds/` trees at one pinned engine commit. Files are grouped into
families. Each family records:

- `owner`: `game`, `engine`, or `split` when one file or directory mixes both.
- `state`: one of
  - `in-engine`: game or split content that only the engine tree holds and the
    runtime reads from a fixed engine path;
  - `mirrored`: the game holds a byte-identical authored copy, but the runtime
    still reads the engine copy;
  - `pack-override`: the engine copy is a default, and the game content ships in
    a pinned pack that the client loads when it is installed;
  - `engine-owned`: engine fixtures, fonts and effects that stay in the engine.
- `readers`: engine sources that load the family, so a move knows what to change.
- `game_source`: the game path holding the authored copy, if any.
- `files`, `bytes`, `digest`: recomputed from the engine tree. The digest is the
  SHA-256 of the lines `<sha256> <bytes> <path>\n` for the family's files,
  sorted by path.
- `blocker` and `next_step`: what stops the move and what it needs.

## Summary at the pinned commit

| Family | Owner | State | Blocker |
| --- | --- | --- | --- |
| audio-banks | game | in-engine | no soundscape pack type; the runtime root marker is a bank file |
| biome-content-kit | split | in-engine | owner undecided; only engine tests read it |
| biomes | game | in-engine | no biome registration (luminumbra#75) |
| creature-art | game | in-engine | fixed engine paths; textures come from an engine tool |
| creature-species | game | in-engine | no species registration (luminumbra#75) |
| engine-fixtures | engine | engine-owned | stays |
| foliage-defaults | engine | pack-override | pack updates still need an engine rebuild (#34) |
| fonts | engine | engine-owned | stays |
| items | game | mirrored | the runtime reads the engine copy (luminumbra#75) |
| materials | split | in-engine | material lanes active; owner split undecided |
| particles | engine | engine-owned | stays |
| scenario-stimulus-prop | engine | engine-owned | stays |
| structures | game | in-engine | no template registration (luminumbra#75) |
| systems | split | in-engine | engine switches and game tuning in one file (#7) |
| terrain-textures | split | in-engine | material lanes active; owner split undecided |
| tree-texture-map | game | in-engine | read from the runtime root, not the tree pack |
| ui-fixtures | split | in-engine | thumbnails follow the screens (#10) |
| ui-screens | game | in-engine | tracked by #10 |
| world-presets | split | in-engine | no preset pack type (#34) |

Nothing else can move as data without an engine change. The foliage profiles and
the tree-small-02 packs have already moved: they are published as game releases
and pinned by the engine. The item catalogue already has its authored copy in
`content/items/items.json`. Every other game-owned family is read from a fixed
path under the engine's runtime root, so removing it from the engine needs the
engine to load registered or packed game content first.

## Checking

```sh
# Record shape only (also run by tools/validate_content.py):
python3 -B tools/check_engine_hosted_content.py

# Against an engine tree exported at the record's engine_commit:
git -C <engine> archive <engine_commit> data worlds src test tools | tar -x -C <dir>
python3 -B tools/check_engine_hosted_content.py --engine <dir>
```

With `--engine`, the checker requires every file under `data/` and `worlds/` to
belong to exactly one family. Each pattern must match at least one file, the
counts and digests must match, every reader must exist, and a `mirrored` game
copy must be byte-identical to the engine file. A pattern ending in `/` covers a
directory recursively; otherwise `*` matches within one path segment.

To move the record to a new engine commit, export that commit, set
`engine_commit`, run the checker with `--update`, and review the changed
families. A new uncovered file is reported, not guessed: add it to a family by
hand.
