# Game extraction plan

Status: plan, December 18, 2026. Game code still lives in the engine repository.
Nothing in this document has been extracted yet. It maps today's engine code to
its target owner and names the engine seams each move needs. The accepted
direction is in [engine-game-boundary.md](engine-game-boundary.md). The Foundations
issues are:

- [#5](https://github.com/d-addison/luminumbra-game/issues/5) captures compatibility fixtures before anything moves;
- [#6](https://github.com/d-addison/luminumbra-game/issues/6) moves mechanics, authoritative components and composition;
- [#7](https://github.com/d-addison/luminumbra-game/issues/7) registers configuration, save, hash, checkpoint, replay and network state.

Engine references are to `devel` at
`c5285042e1b5ee30417a412a2f91ff4a32f1c363`. Paths below are engine paths unless
they say otherwise.

## Fixed constraints

- **v1.0.0 promises.** The engine makes one clean save break at 1.0, and every mod
  surface is SemVer-stable from then on. Extraction before 1.0 keeps today's
  formats and does not get a second save break. Each seam the game uses becomes
  a public mod surface, so it must be designed for SemVer stability, not shaped
  around the current file layout.
- **Formats preserved through extraction:** preset revision 7 (with revision 6
  omission compatibility), LMR1 v2, FSD2 payload v3, canonical in-memory
  serialization and authority rules revision 22
  (`SystemConfig::kAuthorityRulesRevision`). Extraction never changes a hash or
  byte expectation. A needed format change is a separate, reviewed change.
- **No reverse dependencies.** Engine targets must build and run with game code
  and content absent. `tools/ci/test_engine_game_boundary.py` already enforces
  this for the installed SDK. It ratchets the mixed targets with
  `tools/ci/engine_game_include_baseline.json` (375 edges today). Every slice
  must shrink or keep that baseline and never add to it.
- **Moving directories is not separation.** A slice counts only when the game
  composes the behaviour through a supported engine interface and the
  compatibility fixtures still match.
- **No timing gates.** Timing and A/B evidence belongs to engine v0.8.0. Fixtures
  pin hashes, bytes, counts and order only.

## What the engine exposes today

| Seam | Where | State |
|---|---|---|
| Module lifecycle | `core/ModuleRegistry.h` (installed as `luminumbra/modules/ModuleRegistry.h`) | Exported. Modules declare provided and required services with startup and shutdown hooks. Inside `GameSession` only the ecology schedule and the world-clock adapter use it. |
| Phase scheduling | `core/PhaseScheduler.h` (installed) | Exported. Explicit phases with ASCII tie order. `GameSession` compiles one phase with two tasks (`ecology.pollination`, `ecology.disease`). The rest of `TickSimulation` is a fixed call sequence. |
| Authority contributors | `persistence/AuthorityContributor.h` | In-tree only. A registry of canonical-state and metadata contributors bound to module identities, with required-module validation before restore. One production user: `WorldClockAuthority` (`game/WorldClockAuthorityAdapter.cpp`). |
| Commands | `core/CommandRegistry.h` (installed) | Exported. Local command dispatch. No authoritative command scheduling. |
| Simulation clock | `core/SimulationClock.h` (installed) | Exported. |
| C plugin ABI | `include/luminumbra/abi/luminumbra_abi.h`, `mods/NativePluginLoader.*` | ABI 1.0: query, init, shutdown and `get_proc_address`. The host publishes no game-facing procedures and no session loads plugins. |
| Mod manifests | `mods/ModManifest.*`, `mods/ModDependencySolver.*` | Tiers, SemVer ranges and load order. Prop mods use them. The simulation tiers have no runtime consumer. |
| Lua | `scripting/LuaState.*`, `docs/scripting.md` | Read-only energy-field sampling only. No component registration, events, budgets or tick entry. |
| System configuration | `core/ConfigSchema.json`, generated `SystemConfigRegistry.gen.h` | A compiled X-macro table. Key order is the `config:v1` hash order. No runtime key or parameter registration. |
| Smoke and telemetry | `luminumbra_server_app --smoke`, `--sim-budget`, `--populated-continuation` | Headless and deterministic; smoke runs twice and compares. This is the capture surface for #5. |

The installed SDK (`tools/sdk`, d-addison/luminumbra#74, closed) exports
`ModuleRegistry`, `PhaseScheduler`, `SimulationClock`, `CommandRegistry` and the
C ABI. It does not export `GameSession`, the ECS registry, world simulation,
persistence, replay or networking. A game module built against the installed
engine cannot yet do anything in a populated world.

## Ownership map

Game ownership follows `GAME_PATTERNS` in
`tools/ci/test_engine_game_boundary.py`, which matches 107 files (about 33,000
lines). The tables say what moves, what stays as engine API and which seam each
move needs. Where the engine keeps a facility, it stays game-free and the game
supplies the meaning.

### Common simulation (authoritative)

| Engine module today | Target | Stays in the engine as API | Seam needed |
|---|---|---|---|
| `ai/Creature*` (brain, genome, coarse tiers, body intent, species registry, tick admission, telemetry, persistence), `ai/Evolution.h`, `ai/MateSpatialIndex.h`, `ai/EcologyHash.h`, `ai/EcologyTuningConfig.h` | Game creature module | Perception, `InstinctPlanner`, `UtilityAI`, spatial grids, steering consumer, A* grid, flocking | Scheduling (engine#73); component and serializer registration (engine#75); behaviour building blocks (engine#105) |
| `ai/{Circadian,Decomposition,Foraging,HerdAlarm,Lifespan,Migration,PredatorPack,Scavenging,ScentDeposit,ScentSteering,Territory,Thirst,WildlifeFoliage}System.h` | Game ecology rules | Resource meters, timers, lifecycle and decision facilities | engine#73, engine#105 |
| `components/{Alarm,Circadian,Creature,CropLifecycle,Decay,Disease,Foraging,Grazeable,Irrigation,Migratory,Mortal,PackHunter,Plant,Pollination,Scavenger,Soil,Territory,Thirst}*` | Game components | `CoreComponents`, transform, audio and lighting components | Typed component registration with stable IDs (engine#75) |
| `systems/{PlantGrowth,PlantDisease,Pollination,SoilNutrient,Irrigation,CropLifecycle,Farming,PlantCoarse,PlantProcgen,CreatureProcgen}*`, `persistence/PlantPersistence.h` | Game plant and farming module | Foliage registry stage, regional elapsed ticks, consumer gates | engine#73, engine#75 |
| `systems/AetherFieldSystem.*` and the aether state in `GameSession` | Game aether module on an engine field service | `fields/` storage, sampling, diffusion and decay | Channel-neutral field service (engine#104) |
| `game/` photography, codex, objectives, difficulty, species codex, light tools, plant snapshot and projection | Game progression module | None | Registered queries and commands with authority (engine#73, engine#75) |
| `game/BodyCustody.*`, `game/BodyEffects.*`, `game/BodyItemProfile.*`, `game/ItemCatalogue.*` | Game items and body effects | Body controller features (`luminumbra/body/Feature.h`) | Wait until the body controller lanes settle |
| `world/GameSession.*` (9,643 + 1,327 lines) | Split: the game composition moves; a generic session host stays | World, streaming, physics barrier, water, weather, wind, persistence and replay orchestration | All of the above. This is the last slice, not the first. |
| `world/PlayerAvatar.*` | Game avatar policy | Character movement and the body controller | Neutral physics commands at declared phases (engine#73) |

### Client presentation

| Engine module today | Target | Seam needed |
|---|---|---|
| `luminumbra_client/app/{MenuScreens,GameAssets,PhotoEnvironment,ProcgenPalettes,FarmSpeciesCache,BushFoliage,CaveFlourishes,CreatureBodyAttachment}*`, `luminumbra_client/WorldDressing.*` | Game presentation module | Render and asset adapters with safe lifetimes (engine#75); content packaging is game #8 |
| `luminumbra_client/ui/components/game/WorldList.*` | Game UI | Registered UI (game #10) |
| `luminumbra_client/audio/EnvironmentalAudio*` | Game soundscape | Audio adapters (engine#75, game #8) |
| `luminumbra_client/player/PlayerController.*` | Game input policy over the engine controller | Owned by the body controller lanes; out of scope until they settle |

### Content in the engine tree

`data/common/creatures/species/*.json`, `data/common/items`, `data/common/foliage`,
`data/common/archetypes`, `data/common/scenario`, `data/common/biomes.json` and the
authored presets are game content. `GameSession::PresetContentHash()` hashes the
resolved preset, its biome and structure dependencies and every species file.
Those bytes are part of network admission and replay identity, so moving them
needs a registered content root (engine#75) that reproduces the same hash input.
Packaging and distribution are game #8 and #34.

## Save, hash, checkpoint, replay and network seams

Today each game contribution has a fixed slot. This table records the slots so
that registration can reproduce them exactly.

| Contribution | Current slot | Owner after extraction |
|---|---|---|
| World hash | `ComposeWorldHash` (`persistence/WorldPersistenceRoundtrip.cpp`), append-only order `chunk`, `wind`, `weather`, `aether`, `scents`, `ecology`, `plants` | The engine composes. The game contributes `aether`, `scents`, `ecology` and `plants`. |
| Smoke sub-hashes | `WorldStreamingStateSubHashes`: `terrain`, `mesh`, `water`, `entities`, `wind`, `weather`, `aether`, `aether_state` | Engine: `terrain`, `mesh`, `water`, `wind`, `weather`. Game: `aether`, `aether_state`. `entities` covers both. |
| Replay checkpoints | `HashCheckpoint`, every 30 ticks: `world_hash`, `terrain`, `water`, `entities` | Engine format. Game registration must not change checkpoint bytes. |
| Configuration identity | `SystemConfig::ComputeConfigSubHash` (`config:v1`): enabled sim keys and their parameters in X-macro order; render keys are never hashed | Game sim keys: `plant_growth`, `ecology`, `wildlife_foliage`, `thirst`, `scavenging`, `reproduction`, `foraging`, `aether_state`. Engine sim keys: `erosion`, `hydrology_weather`, `weather_events`, `water_high_res`, `active_regions`. Registration must reproduce the same order and bytes. |
| Authority metadata | `AuthorityContributorRegistry` with module-bound metadata contributors | Already the target shape. Game contributors join it once engine#75 opens it to modules. |
| Creature and plant saves | `ai/CreaturePersistence.cpp`, `persistence/PlantPersistence.h`, inside the world save transaction | Game serializers behind registered contributors, with byte-identical output |
| Network admission | TCP Hello, the lockstep handshake and replay playback compare `PresetContentHash()` and the effective configuration identity | Engine mechanism. The game supplies its content-root identity and required module identities. Missing or incompatible game identity must refuse before restore. |

## Order of work

1. **#5 fixtures (now).** Capture deterministic headless fixtures from a pinned
   engine build: smoke hashes and sub-hashes for empty, default-off, populated,
   wet and moving worlds; the ordered `sim_budget` work trace, which includes
   outer `server_physics`, streaming and water; populated save and continuation;
   and configuration positions from `ConfigSchema.json`. The tooling and format
   are described in `docs/engine-compat-fixtures.md`, added with the #5 tooling.
2. **engine#73.** Turn the full `TickSimulation` order into an explicit
   `PhaseScheduler` schedule that game modules can join, with the #5 work trace
   as its oracle.
3. **engine#75.** Open `AuthorityContributorRegistry`, configuration keys, content
   roots and serializers to registered modules, keeping slot order and bytes.
4. **#7.** Register the game's configuration keys, contributors and content roots
   through those interfaces. The fixtures must match byte for byte.
5. **#6.** Move mechanics in slices, smallest first: plant ecology (already on
   the scheduler), then farming, creature ecology, aether, progression, and the
   `GameSession` composition last. Each slice ends with the fixtures unchanged
   and the include baseline smaller.

## What blocks #6 and #7

These engine capabilities are missing. Each is part of an existing engine issue
or a candidate for a new one.

1. **Session scheduling for modules (engine#73).** Apart from the two ecology
   tasks, no registered module can add or order a task in
   `GameSession::TickSimulation`.
2. **Module registration of authority state (engine#75).** Each
   `AuthorityContributorRegistry` is private to one adapter. A module cannot join
   a session-level registry, and the header is not installed.
3. **Runtime configuration registration (engine#75).** `config:v1` positions come
   from a compiled X-macro table. A module cannot register a key or parameter at
   a fixed position.
4. **Component and serializer registration (engine#75).** Game components are
   compiled EnTT types. There is no stable component ID registry or serializer
   hook for saves, snapshots or replication.
5. **Content roots (engine#75).** Species, biome and preset paths are fixed under
   `data/common`, and `PresetContentHash()` reads them directly.
6. **Installed session host (follow-up to engine#74).** The SDK exports no session,
   ECS registry, world or persistence, so a game module built against the
   installed engine cannot run in a populated world.
7. **Sub-stage order trace (engine#73 evidence).** `sim_budget` records ordered
   stage counts, but nothing records the call order inside the `creatures` and
   `crops` stages. The #5 fixtures cannot pin that finer order yet.

## Remaining owner-window work

Native client captures, Windows runs and packaged acceptance are not part of
these fixtures. They stay listed on #6 and #7 until they are done in an owner
window.
