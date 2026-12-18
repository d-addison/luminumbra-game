# Pack distribution

Status: December 18, 2026. This page records how game content reaches an
installed engine today, which pack types have an engine install interface, and
the game-side tooling that builds and checks packs before publication.

## The approved interface

Game packs are versioned release assets of this repository. The engine pins
each one in `config/game-asset-packs.json` (schema
`luminumbra.game.asset-packs.v1`): the archive URL, compressed and expanded
sizes, SHA-256, and every required member with its size and SHA-256. The
engine's `tools/assets/acquire.py` downloads or takes an offline archive,
verifies every byte, refuses links, traversal, duplicate, unexpected and PAX
members, and renames a fully verified directory into place. Installed packs
live under `game-assets/<name>/<version>/`, so versions never overwrite each
other. `--repair` preserves a corrupt directory and installs verified content.
Nothing in this path depends on Steam; a loose archive copied from another
machine installs with `--offline --archive`.

Kits from the Blender producer use the engine's parts-library interface
instead: ZIP bundles on `parts-<key>` releases of this repository, pinned in
the engine's `parts-library/` files. See the engine's `docs/parts-library.md`.

## Pack types

| Type | Interface today | State |
|---|---|---|
| `art-runtime` | `acquire.py`; the client reads the pinned directory | Published: `tree-small-02-runtime-v1.0.0` |
| `art-source` | `acquire.py`; used by the conversion tool | Published: `tree-small-02-source-v1.0.0` |
| `tuning` | `acquire.py`; the client verifies pins before world entry | Published: `foliage-profiles-v1.0.0` |
| kit | Engine parts-library bundles | Interface and synthetic fixture only; no game kit published |
| `preset` | None. Presets export into the engine's `worlds/` tree with `tools/export_engine_content.py` | Reserved |
| `save` | None. No shareable current-format save pack exists, and v1.0.0 makes a clean save break | Reserved |
| `soundscape` | None. Scheduled with the v0.5.0 audio work; private recordings stay private | Reserved |

`tools/release_pack.py` builds only the first three types. A spec naming a
reserved type is refused with the reason above, so no pack can claim an
install path the engine does not have.

## Release-pack specs

A pack built from tracked files has a spec at `assets/<name>/pack.json` with
schema `luminumbra.game.release-pack.v1`, next to its committed pin at
`assets/<name>/runtime-manifest.json`:

| Key | Meaning |
|---|---|
| `pack`, `version`, `type` | Kebab-case pack id, `MAJOR.MINOR.PATCH`, one of the buildable types |
| `tag`, `archive` | Must be `<pack>-v<version>` and `<tag>.tar.gz` |
| `install_dir` | `game-assets/<name>/<version>` |
| `manifest` | The committed pin, `assets/<name>/runtime-manifest.json` |
| `members` | Rules mapping `content/` or `assets/` files or directories (trailing `/`) to archive paths |
| `compatibility` | `asset_manifest` (the pin schema), `engine_min` and optional sorted `formats` |

The `compatibility` block is game-side metadata for reviewers and release
notes. The engine does not read it yet; it refuses a pack only by the exact
version, install directory and member pins it was built with.

Archives are reproducible. Members are sorted, written as USTAR regular files
with fixed metadata and no directory entries, and wrapped in stored gzip
blocks with a zero timestamp. Rebuilding `assets/foliage/pack.json` reproduces
the published `foliage-profiles-v1.0.0.tar.gz` byte for byte
(SHA-256 `ff2673de2bf553ac82afe0770b300d9edd76b1b11b958a4c4205bd20aa4b6f31`).

## Commands

```sh
python3 -I -B tools/release_pack.py check
python3 -I -B tools/release_pack.py build assets/foliage/pack.json --out ../pack-out
python3 -I -B tools/release_pack.py verify-archive assets/foliage/runtime-manifest.json ../pack-out/foliage-profiles-v1.0.0.tar.gz
python3 -I -B tools/release_pack.py compare-engine ../luminumbra/config/game-asset-packs.json
```

`check` validates every committed runtime manifest against the installer's
rules and rebuilds every spec in memory; the rebuilt pin must equal the
committed manifest byte for byte. The unit tests run it, so CI refuses content
that drifts from its pin. `build` writes the archive and its pin into a new
directory. `verify-archive` applies the installer's member checks to a
downloaded or built archive. `compare-engine` reports any pack pinned on both
sides whose pins differ.

## Publishing or updating a pack

1. Change the content, bump `version`, `tag`, `archive` and `install_dir` in
   the spec, and run `build`. Copy the printed pin into the committed manifest
   and confirm `check` passes.
2. Publish the archive as a release asset on the new tag with a SHA-256 sum
   file, then download it again and run `verify-archive` on the download.
3. In the engine, replace the pack's entry in `config/game-asset-packs.json`
   with the committed manifest and run `compare-engine`. The old version's
   directory stays installed until it is removed by hand.

## Remaining gaps

- The client hard-codes version `1.0.0` and its install directory for both
  the tree and foliage packs, so step 3 currently also needs an engine code
  change and rebuild. Reading the version from the pin is engine work under
  d-addison/luminumbra#75.
- Preset, save and soundscape packs have no engine interface (table above).
- No game kit has been published through the parts library yet.
- Engine-side refusal by `compatibility.engine_min` does not exist.
