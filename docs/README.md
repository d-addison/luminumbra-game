# Luminumbra Game Documentation

Categorized index of maintained guides, authoring contracts, and validation references
for **[d-addison/luminumbra-game](https://github.com/d-addison/luminumbra-game)**.

---

## Architecture & Engine Integration

| Document | Description |
|---|---|
| [Project Overview](../README.md) | Repository purpose, layout, packs, and local validation commands |
| [Engine/Game Boundary](engine-game-boundary.md) | Accepted separation between reusable engine modules and game content/code |
| [Extraction Plan](extraction-plan.md) | Staged plan for migrating game code out of `d-addison/luminumbra` |
| [Engine Surfaces](engine-surfaces.md) | Supported engine APIs, configs, and schema inventories |
| [Engine-Hosted Content](engine-hosted-content.md) | Content currently hosted by the engine and its migration status |
| [Engine Compat Fixtures](engine-compat-fixtures.md) | Deterministic compatibility fixtures pinned against engine revisions |
| [Standalone Launchers](standalone-launchers.md) | Headless server skeleton built against a pinned engine SDK |
| [Roadmap](roadmap.md) | Coordinated milestone tracking and verification status |

---

## Content Authoring

| Document | Description |
|---|---|
| [Content Layout](content-layout.md) | Directory structure and schema conventions under `content/` |
| [Simulation Authoring](simulation-authoring.md) | Coarse distant-policy overrides, creature population rules, and exports |
| [Audio Authoring](audio-authoring.md) | Soundscapes, acoustic profiles, and event coverage definitions |
| [Items Authoring](items-authoring.md) | Item definitions, identity rules, and export contracts |
| [Multiplayer Authoring](multiplayer-authoring.md) | Session flows, browser metadata, previews, and AI player definitions |
| [Distant-World Scenes](distant-world-scenes.md) | Scene station definitions and distant-world test scenes |
| [Meshgen Authoring](authoring-meshgen.md) | Provisional mesh-generation profiles and Blender companion contracts |

---

## Rendering, Motion & Performance

| Document | Description |
|---|---|
| [Rendering Foundation](rendering-foundation.md) | Graphics settings, parity matrices, and scene acceptance definitions |
| [Game Lighting](game-lighting.md) | Lighting tiers and visual baseline definitions |
| [Aether Effects Design](aether-effects-design.md) | Aether visual effect definitions and budgets |
| [Motion History Fixtures](motion-history-fixtures.md) | Motion fixtures and history-reset trigger definitions |
| [Reconstruction & Latency](reconstruction-latency.md) | Reconstruction targets and latency budgets |
| [Performance Workloads](performance-workloads.md) | Traversal and reference workloads (`cave-walk`, `surface-flight`, `edited-world-tour`) |

---

## Asset Packs & Verification

| Document | Description |
|---|---|
| [Pack Distribution](pack-distribution.md) | Supported pack types, reproducible builder, and engine acquisition contract |
| [Asset Verification](asset-verification.md) | Independent download, checksum, and cross-platform acquisition verification |
| [Canopy Conversion](canopy-conversion.md) | Foliage/canopy conversion budgets and pipeline |
| [Packaged v0.3 Acceptance](acceptance/packaged-v0.3.md) | Packaged v0.3 acceptance evidence and gates |
