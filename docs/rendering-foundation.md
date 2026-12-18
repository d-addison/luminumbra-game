# Rendering foundation data (v0.7.0)

This page covers game issues 22, 23 and 24 in the provisional v0.7.0 rendering
foundation milestone. It describes the game-side data committed for them and
what remains before any of them can be accepted.

Status: the data files, validator and tests are committed. Nothing on this page
is accepted. Real settings callbacks, composed scene captures and the backend
parity matrix all need engine work and native runs in the owner window.

The engine vocabularies the validator checks against are copied from engine
devel at `c5285042e1b5ee30417a412a2f91ff4a32f1c363` and listed in the
docstring of `tools/validators/rendering.py`. When the engine changes one of
them, update the table there and the data in the same change.

## Shared rules

- No timing bars. A key that names a frame time, fps, latency or seconds value
  is refused anywhere in these documents. Timing and A/B evidence belongs to
  engine milestone v0.8.0; game data here only names correctness and visual
  gates.
- A row with status `pending-engine` names at least one blocker as an issue
  reference such as `d-addison/luminumbra#94`. No other row names blockers.
- A row is `accepted` only with complete evidence: backend, platform,
  hardware, driver, settings, the engine and game revisions (40 hex) and the
  capture and content sha256 identities. Every other row carries
  `"evidence": null`.

## Graphics settings (issue 24)

`content/rendering/graphics-settings.json`
(`luminumbra.game.graphics-settings.v1`) holds:

- Game presets. Each names an engine base preset (`low`, `medium`, `high`,
  `ultra`, engine preset revision 4) and optional overrides. Overrides are
  limited to the nine keys the engine's `ApplyGraphicsOverrides` accepts, with
  the same ranges and choices. The validator resolves base plus overrides and
  refuses a grass fade start at or above the fade end, as the engine does. The
  four engine presets appear unmodified under their own ids; `vista` is the one
  game-authored preset (medium base with the full 3 km far terrain radius and
  thinner grass).
- Hardware tiers. Each tier maps the engine classifier's GPU allowlist
  (classifier rules revision 1) onto a recommended engine preset and a default
  game preset that may not exceed it. Every allowlisted GPU must appear in
  exactly the tier the engine assigns it to. `lighting_tier` stays null until
  the engine defines its v0.9.0 lighting tier ids.
- Option states. Every user-facing option is `available`, `restart-required`,
  `unavailable` or `fallback`, with an explanation. Unavailable options (backend
  selection, present mode, scene MSAA) are never persisted and name their
  blockers. The hardware-change fallback rule names the engine capability
  settings issue it depends on.

## Scene acceptance (issue 23)

`content/rendering/scene-acceptance.json`
(`luminumbra.game.render-scene-acceptance.v1`) lists material, weather, water
and long-view scenes. Each scene names:

- an existing engine runtime scenario, with sweep labels (time, season,
  weather, view) only for `world_visual_sweep`;
- the physical materials and finish classes it shows, drawn from the engine's
  physical material table and the interim finish classes;
- the game presets to capture it at;
- the capture verdict checks that must pass (always `frame_health` and
  `run_complete`) and the visual critique flags that must stay absent.

Long-view scenes may reference the distant-world stations in
`content/scenes/distant-world.json`; the validator resolves them.

Material scenes that need the engine material lanes in progress are
`pending-engine` with these blockers, and should be moved to
`pending-native-capture` as each lane lands (adding the new finish class ids to
`FINISH_CLASSES` at the same time):

| Scene | Engine work |
|---|---|
| `material-finish-classes` | finish classes beyond matte (#2734), shared tileable material library (#2740) |
| `material-emissive-subsurface-night` | emissive and subsurface finish classes (#2741) |
| `material-wet-weathered-storm` | runtime wetness and weathering (#2742) |
| `material-refractive-glass` | refractive tinted glass (#2743) |

`long-view-beyond-16km` covers the residual scope beyond the 16 km v0.3
contract and other hardware tiers. It is deferred: distant cave interiors and
edits beyond 16 km are not composed until engine issues 95 and 96 define the
longer-view boundary and the tier matrix.

## Parity matrix (issue 22)

`content/rendering/parity-matrix.json`
(`luminumbra.game.render-parity-matrix.v1`) defines what parity means for the
game: every composition (terrain, foliage, animated objects, materials, water,
weather) and every UI flow (the RmlUi documents and the ImGui developer
overlay) on every backend and platform, plus the lifecycle cases (world and UI
teardown, resize and window mode, device loss) per backend.

- `gl` is the shipping reference. `vulkan` (Diligent behind the engine RHI) is
  `pending-engine` until the backend-specific steps and the tier matrix land.
- Cells are recorded only when accepted, with evidence whose backend and
  platform match the cell. A cell on a backend that is not shipping is refused.
- The matrix can only be `accepted` when every backend, platform and target
  cell is present.

## Remaining work

- Engine: production backend (luminumbra#93), capability-based settings with
  requested and effective state (luminumbra#94), longer views (luminumbra#95),
  backend and tier qualification (luminumbra#96), the material lanes listed
  above, and game launchers against an installed engine (luminumbra-game#9).
- Owner window: native captures for every scene at its presets, the settings
  persistence and hardware-change matrix, and the parity cells on Windows,
  Linux and Proton.
