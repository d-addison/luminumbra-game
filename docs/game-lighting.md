# Game lighting tiers

This is the game-side groundwork for integrating scalable raster lighting and
optional hybrid ray tracing (v0.9.0). It records which lighting features the
game relies on, how each provisional tier uses them, and which scenes the tiers
are judged in. It accepts nothing: qualification needs the engine lighting work
and native captures, and every timing or memory number belongs to the engine's
v0.8.0 profiling milestone.

## Files

| File | Schema | Purpose |
| --- | --- | --- |
| `content/rendering/lighting-tiers.json` | `luminumbra.game.lighting-tiers.v1` | Lighting features, the Low, High and Ultra-RT tiers and the lighting scenes |

`tools/validators/lighting_effects.py` validates it and
`tests/test_lighting_effects.py` checks the real file and a mutation for each
rule.

## Features

Every feature records its raster path (the engine pass it uses today) and, where
the engine plans one, its ray-traced path with the engine issues that deliver it.

| Feature | Raster path today | RT path |
| --- | --- | --- |
| sun shadows | cascaded shadow pass | pending (luminumbra#2469, #102, #2472) |
| local lights | uniform light loop in the lighting pass; clustered forward-plus is luminumbra#2463 | none planned |
| emissive materials | material emissive column in the lighting pass | none planned |
| global illumination | hemispheric sky and ground ambient | pending (luminumbra#2471, #102, #2472) |
| reflections | sky and water reflections | pending (luminumbra#2470, #102, #2472) |
| ambient occlusion | SSAO pass | none planned |
| volumetrics | froxel volumetric pass | none planned |

Sun shadows, local lights, emissive materials and global illumination are
required: no tier turns them off.

## Tiers

The tier ids follow engine issue luminumbra#2462 (owner decision: the GTX 1060 /
RX 580 class is the floor, plus named Low, High and Ultra-RT tiers). They stay
provisional until that issue lands.

- **Low** is the floor and pure raster. Volumetrics are off, as in the engine's
  low graphics preset.
- **High** is raster with every feature on.
- **Ultra-RT** uses ray-traced shadows, reflections and global illumination. It
  needs acceleration structures and ray queries and falls back to High.

The validator enforces these rules:

- RT is used only on an RT tier, and only for features with an RT path.
- An RT tier falls back to a raster tier.
- Every tier falls back to a lower tier and tells the player when it does. RT is
  never silently turned on or refused.
- Material colour is judged against the raster floor (Low), so materials keep
  the same colours on every tier.

## Scenes

The issue names streamed terrain, edited terrain, animated wildlife and foliage,
and the validator requires scenes that cover all four. The scenes use the
existing game workloads or engine runtime scenarios:

- day cycle;
- edited cave interior;
- edited world tour;
- foliage canopy;
- animated wildlife;
- emissive crystals at night.

Every scene keeps Low and needs a baseline image, an enhanced image and a
temporal capture. Each scene stays `pending-engine` until its blockers land. It
can only be accepted with evidence:

- capture hashes;
- the light set;
- hardware and driver;
- settings;
- engine and game revisions;
- the engine's measurement report.

## Remaining work

- **Engine:**
  - raster lighting (luminumbra#101);
  - hybrid RT and denoising (luminumbra#102, #2469 to #2472);
  - the lighting decision record and tier table (luminumbra#2458);
  - the capability model and tiers (luminumbra#2462);
  - clustered lights (luminumbra#2463);
  - lighting settings and tier presets (luminumbra#2476);
  - tier qualification (luminumbra#2477).
- **Game:** composed scene parity on production backends (luminumbra-game#22).
- **Owner window:** native baseline and enhanced captures for each scene on
  qualified hardware.
- **Engine v0.8.0:** the frame and memory costs each tier is judged against.
