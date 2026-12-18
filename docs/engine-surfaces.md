# Engine registration surfaces

The game declares what it registers with engine services in three manifests.
Each one mirrors what the engine client registers for the game today, is checked
by a validator, and is marked `pending-engine-seam` until the engine accepts the
registration from a separately built game. Pending manifests pass only with
`--allow-pending`; the default mode and `--release` refuse them. Each manifest
names its blockers in `blocked_by` and the engine revision and sources it was
checked against in `mirrors`.

None of the manifests is loaded by the engine yet. They are authoring contracts:
they fix the ids, limits and policies so that the registration code can be
written against them once the seams exist, and they keep the game's side of the
boundary reviewable in data.

## Screens and HUD (`content/ui/screens.json`)

Schema `luminumbra.game.ui-screens.v1`, validator `tools/validators/ui_screens.py`.

The ten screens match the engine's `RegisterGameScreens`: main menu, world
selection and creation, pause, settings, gallery, HUD, photo mode, codex and the
window screen. Each entry gives the RmlUi document, title, layer, first focus,
back target, the element ids the screen navigates, its input context and the
host callback families it needs. The validator checks:

- documents are `<id>.rml`; back targets exist, are not the screen itself and do
  not form a cycle;
- the cursor is captured exactly when gameplay or photo tools own input, which
  is the `UiInputRouter` rule; only RmlUi screens take text entry;
- a HUD layer has no back target and leaves input with gameplay;
- host services are the callback families `RmlUiManager` accepts today
  (world creation, presets, saved worlds, settings bridge, pause actions,
  gallery capture source);
- at most 32 screens, the `UiInputService` context limit.

Settings parameters remain engine user settings; the game screen only hosts
them. The settings tab ids are generated at runtime, so `first_focus` names the
generated id.

Blocked by:

- `RmlUiManager` loads documents only from `<asset root>/data/ui/`; there is no
  game document root or mount.
- Screens are registered by the compiled-in `App::RegisterGameScreens` callback
  passed to the `RmlUiManager` constructor; there is no registration call or
  data path for a separately built game.
- Host callbacks are game-specific setters on `RmlUiManager`
  (`SetWorldCreationCallback`, `SetSettingsBridge`, `SetPauseActionCallback` and
  the others); there is no generic, game-owned action or callback registry.
- Engine issues d-addison/luminumbra#76 (shared focus, capture, cursor and
  navigation services; `UiInputService` has no game-facing registration) and
  d-addison/luminumbra#79 (game-free engine targets, content and startup).

## Commands, widgets, inspectors and capture context (`content/diagnostics/diagnostics.json`)

Schema `luminumbra.game.diagnostics.v1`, validator `tools/validators/diagnostics.py`.

Commands use the `Commands::Registry` rules: dotted names of `[A-Za-z0-9._-]`,
at most 128 bytes, at most 16 arguments of type bool, float, enum or string,
float arguments with finite minimum and maximum, enum arguments with 1 to 64
choices, optional arguments last, and a 4096-byte input budget. Game commands
must use a game namespace (`codex`, `creature`, `farm`, `game`, `objective`,
`photo`, `preset`); engine roots such as `help`, `render` or `settings` are
refused. `authority` separates local commands from authoritative ones.

Widgets are the game entries in the developer widget registry. The legacy id
`world.creature_labels` is kept so saved visibility and bindings survive.
Inspector panels follow `InspectorRegistry`: at most 8 panels, 8 metrics each,
80-byte text. Capture context fields are the game values that a capture bundle
would record; fields that identify a private world are never included by
default.

Blocked by:

- `Commands::Registry` refuses to execute authoritative commands ("cannot
  execute in this slice") and has no tick-boundary queue; registrations cannot
  be removed and the registry is sealed (d-addison/luminumbra#77).
- `farm.debug` and `world.creature_labels` are compiled into the engine's
  `DeveloperWidgetRegistry`; there is no game registration with teardown.
- `InspectorRegistry` shares its 8 panels with the engine and has no
  per-module quota or owner.
- There is no capture bundle or capture-context contribution API
  (d-addison/luminumbra#78).
- d-addison/luminumbra#79 for game-free startup.

## Rule and content composition (`content/rules/composition.json`)

Schema `luminumbra.game.rules-composition.v1`, validator
`tools/validators/rules_composition.py`.

The composition is the game package's selection of engine systems and the
content modules it ships. `systems` lists every `sim.*` and `render.*`
`SystemConfig` key in the pinned inventory with `enabled` and optional
`params`. `params` are overrides of the engine's shipping value; an empty
`params` keeps it. Disabled systems take no params because the engine uses
compiled defaults for them. Unknown keys, unknown params, wrong types and
missing keys are refused, so a new engine key shows up as a problem when the pin
is refreshed. `package` gives the package id, strict SemVer version and mod tier
using the engine's `ModManifest` rules; a `client_cosmetic` package cannot
change sim systems. `content_modules` lists the content files the package
ships, each with its schema id and whether it affects the simulation.

The shipping composition enables every engine system with no overrides, which
is the engine's shipping configuration. The contrasting fixture in
`tests/fixtures/rules/` shows a different rule set (reproduction off, faster
thirst, tuned moonlight) that the same validator accepts.

The inventory lives in `tools/lumlib/engine_config_inventory.json`. Refresh it
from the engine's `src/luminumbra_common/core/ConfigSchema.json` at a named
revision:

```
git -C ENGINE show REV:src/luminumbra_common/core/ConfigSchema.json > ConfigSchema.json
python3 -I tools/pin_engine_config.py --source ConfigSchema.json --engine-revision REV \
  --output tools/lumlib/engine_config_inventory.json
```

Then update `mirrors.engine_revision` in the composition to the same revision.

Blocked by:

- No script or component contract; the Lua host is a read-only test seam and
  there is no component registration or execution budget
  (d-addison/luminumbra#106).
- `SystemConfig` reads one `data/common/systems.json` and a user overlay that
  only affects `user.*`; there is no game-package configuration layer.
- `ConfigSchema.json` has no parameter ranges or units, so overrides can be
  type-checked here but not range-checked.
- `ModManifest` is parsed only for prop mods; there is no general package
  admission for a `sim_data` game package.
- Reusable resource, lifecycle and AI building blocks
  (d-addison/luminumbra#105) and game-free engine content and startup
  (d-addison/luminumbra#79).

## What remains

Registration, runtime behaviour, native captures and packaged acceptance are
not claimed by these manifests. Once a seam lands, the game registers the
matching manifest through it, sets `status` to `registered`, clears
`blocked_by`, and adds the runtime and native evidence the issue asks for.
