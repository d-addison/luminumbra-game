# Luminumbra game

This repository owns the current Luminumbra game's code and content. The reusable engine remains at [d-addison/luminumbra](https://github.com/d-addison/luminumbra).

The initial repository supplies independently versioned, verified game asset packs for engine v0.3.0 acceptance. Game code will move here after the engine release is verified and the revised implementation roadmap is approved. That extraction has not been implemented yet.

See the [coordinated roadmap](docs/roadmap.md) for populated milestones, current
verification and release status, and the [accepted engine/game boundary](docs/engine-game-boundary.md)
for reusable modules and script/component/data authoring without rebuilding engine C++.
[Standalone launchers](docs/standalone-launchers.md) describes the headless server
skeleton built against a pinned, installed engine SDK, and the engine pieces still
missing for a real client and server.

[H1 simulation authoring](docs/simulation-authoring.md) supplies empty coarse-policy
overrides, bounded creature population rules, a pinned public species/biome inventory
and exact-byte exports. Runtime adoption and native population acceptance remain
unqualified; deferred distant-scene work is not a dependency of this slice.

Public art packs contain redistributable source/runtime content, provenance, conversion instructions and checksums. Private audio recordings and Steam SDK payloads are excluded. Public engine software releases remain source-only.

The [September 13 recovery status](docs/roadmap.md#current-state) separates merged implementation, remaining verification and unpublished v0.3.0. The promotion gate remains blocked on expanded acceptance.

## Tree Small 02

The initial tree source is [Tree Small 02](https://polyhaven.com/a/tree_small_02) by Rico Cilliers, published by Poly Haven under [CC0](https://polyhaven.com/license). Local glTF, buffer and nine JPG source files were compared byte-for-byte by size and upstream MD5 with Poly Haven's API manifest; the separate leaf alpha PNG was downloaded and verified as well. SHA-256 identities are recorded in `assets/tree-small-02/source-manifest.json`.

The [published pack verification](docs/asset-verification.md) records independent downloads,
member checks and Linux/Windows acquisition results.
[Pack distribution](docs/pack-distribution.md) lists the pack types the engine can
install and the reproducible pack builder and checks.

The [conversion instructions](assets/tree-small-02/CONVERSION.md) describe the source-derived leaf cards, mesh LODs and material processing. The engine acquisition manifest pins the published runtime archive and every required file. No engine dependency on this repository is required for building the engine.

Repository software and conversion tools use the [MIT license](LICENSE). Tree Small 02 art remains CC0, as recorded in its source manifest and each pack’s `LICENSE.txt`.

The [MG2 project configuration guide](docs/authoring-meshgen.md) describes the
mock-only provisional profiles, game-owned companion skeleton and offline E1
contract checks. Mesh generation and native Blender acceptance remain pending.
