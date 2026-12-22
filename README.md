# Luminumbra Game

**Luminumbra Game** owns the game content, authored data schemas, asset packs,
validation contracts, and standalone launcher definitions for Luminumbra.
The reusable C++20 engine lives at **[d-addison/luminumbra](https://github.com/d-addison/luminumbra)**.

[Repository Layout](#repository-layout) · [Content & Asset Packs](#content--asset-packs) · [Local Validation](#local-validation) · [Documentation Hub](docs/README.md) · [Roadmap](docs/roadmap.md)

---

## Overview & Engine Pin

This repository separates game data, authored content, and redistributable asset
packs from the core engine under the accepted
[engine/game boundary](docs/engine-game-boundary.md). Engine compatibility and
pinned engine configuration live in `config/engine-pin.json` and
`docs/engine-compat-fixtures.md`.

| Area | Responsibility | Reference |
|---|---|---|
| **Authored Content (`content/`)** | Species/foliage, items, audio soundscapes, lighting tiers, motion fixtures, UI screens, multiplayer flows, scenes, and traversal workloads | [Content layout](docs/content-layout.md) |
| **Asset Packs (`assets/`)** | Independently versioned, SHA-256-pinned runtime packs consumed by the engine via `tools/assets/acquire.py` | [Pack distribution](docs/pack-distribution.md) |
| **Authoring Pipeline (`authoring/`)** | Mesh-generation config, pinned companion script inventories, and Blender companion setup | [Meshgen authoring](docs/authoring-meshgen.md) |
| **Validators & Exporters (`tools/`)** | Strict schema/public-tree checks, engine-compat capture harnesses, and deterministic pack builders | [Engine surfaces](docs/engine-surfaces.md) |
| **Launchers & Extraction** | Standalone headless server launcher skeleton and staged game-code extraction plan | [Standalone launchers](docs/standalone-launchers.md) · [Extraction plan](docs/extraction-plan.md) |

---

## Repository Layout

| Path | Contents |
|---|---|
| `content/` | Authored JSON definitions (`audio/`, `foliage/`, `items/`, `motion/`, `multiplayer/`, `players/`, `presets/`, `rendering/`, `rules/`, `scenes/`, `sim/`, `ui/`, `workloads/`) |
| `assets/` | Versioned runtime/source pack manifests (`foliage/`, transitional `tree-small-02/`) |
| `authoring/` | Meshgen configuration, script pins, and Blender companion skeleton |
| `config/` | Pinned engine integration metadata (`engine-pin.json`) |
| `tools/` | Validators, exporters, packagers, and shared `lumlib` library |
| `tests/` | Python `unittest` suites covering schemas, exports, receipts, and public-tree hygiene |
| `docs/` | Maintained contracts, acceptance evidence, and authoring guides ([docs/README.md](docs/README.md)) |

---

## Content & Asset Packs

Public art and tuning packs contain redistributable source/runtime content,
provenance, conversion recipes, and SHA-256 checksums. Private recordings and
proprietary SDK payloads are strictly excluded by `tools/validate_public_tree.py`.

| Pack | Type | Status | Reference |
|---|---|---|---|
| `foliage-profiles` (`assets/foliage/`) | Tuning pack (`engine_min: 0.3.3`) | Active | [Pack distribution](docs/pack-distribution.md) |
| `tree-small-02` (`assets/tree-small-02/`) | Transitional CC0 test tree pack (Poly Haven, Rico Cilliers) | Legacy v0.3.x runtime pin — scheduled for removal once native MIT tree packs replace it in `d-addison/luminumbra` | [Conversion notes](assets/tree-small-02/CONVERSION.md) · [Verification](docs/asset-verification.md) |

---

## Local Validation

All validation runs with Python 3 standard-library tooling (no C++ build required):

```sh
# 1. Run full unit test suite
python3 -I -B -m unittest discover -s tests -v

# 2. Check public-tree hygiene (no private/unapproved payloads)
python3 -I -B tools/validate_public_tree.py --root .

# 3. Validate all authored content, schemas, and evidence
python3 -I -B tools/validate_content.py --root . --allow-pending
```

CI runs these exact three gates on every pull request across Ubuntu and Windows.

---

## Documentation

Browse the categorized documentation index in **[docs/README.md](docs/README.md)**, including:

- [Engine/Game Boundary](docs/engine-game-boundary.md) & [Extraction Plan](docs/extraction-plan.md)
- [Content Layout](docs/content-layout.md) & [Engine-Hosted Content](docs/engine-hosted-content.md)
- [Pack Distribution](docs/pack-distribution.md) & [Asset Verification](docs/asset-verification.md)
- [Simulation Authoring](docs/simulation-authoring.md), [Audio Authoring](docs/audio-authoring.md), & [Items Authoring](docs/items-authoring.md)
- [Rendering Foundation](docs/rendering-foundation.md), [Game Lighting](docs/game-lighting.md), & [Motion History Fixtures](docs/motion-history-fixtures.md)
- [Roadmap](docs/roadmap.md)

---

## License

Repository software, schemas, and conversion tools are licensed under the
[MIT License](LICENSE). Third-party CC0 art packs (such as the transitional
`tree-small-02` pack) retain their own terms as recorded in their pack manifests
and `LICENSE.txt`.
