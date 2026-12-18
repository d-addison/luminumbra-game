# Standalone launchers

Status: December 18, 2026. Skeleton only. This page describes how the game's
own launchers build against a pinned, installed engine SDK, what the SDK
provides today, and the CI job planned for them.

## What exists

- `config/engine-pin.json` (schema `luminumbra.game.engine-pin.v1`) names the
  reviewed engine commit on `d-addison/luminumbra`, its version, and the SDK
  package, version and components the launchers request.
- `launchers/` is a CMake project. It reads the pin, disables the user and
  system package registries, and calls
  `find_package(Luminumbra <sdk.version> EXACT CONFIG REQUIRED COMPONENTS ...)`.
  It never adds engine sources, include directories or fetched copies.
- `luminumbra_game_server` is a headless skeleton. It registers a game
  session module that depends on an engine clock service, compiles a
  two-phase schedule, steps the fixed simulation clock, and answers a
  `game.status` headless command. It reads no files and contains no game
  rules. Two CTest cases run it: eight ticks succeed, and zero ticks are refused.
- `tools/check_launchers.py` runs in the unit tests. It validates the pin and
  refuses launcher sources that include anything other than standard headers
  and the headers the installed SDK ships, CMake that reaches engine sources,
  and links to anything other than `Luminumbra::` targets.

## Building locally

```sh
# Engine SDK at the pinned commit, from a clean engine checkout.
cmake -S tools/sdk -B sdk-build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build sdk-build --parallel 2
cmake --install sdk-build --prefix <sdk-prefix> --component SDK

# Game launchers, from the game repository.
cmake -S launchers -B launcher-build -G Ninja -DCMAKE_PREFIX_PATH=<sdk-prefix>
cmake --build launcher-build --parallel 2
ctest --test-dir launcher-build --output-on-failure
```

## What the installed SDK provides

The engine's `tools/sdk` project (engine issue d-addison/luminumbra#74,
closed) installs `LuminumbraConfig.cmake` with `SameMinorVersion`
compatibility and these components:

| Component | Contents |
|---|---|
| `ABI` | C ABI headers for native modules |
| `ModuleContracts` | `ModuleRegistry.h`, `PhaseScheduler.h` declarations |
| `Runtime` | Lifecycle graph, module registry and phase scheduler archive |
| `SimulationClock` | Fixed-step clock archive |
| `Commands` | Command registry archive |

That is enough for a headless composition skeleton. It is not enough for a
real client or server.

## Missing engine pieces

Each of these is required before the launchers can replace the engine's own
`luminumbra_client_app` and server:

1. Installed targets for the subsystems a real host composes: voxel world
   storage, generation and streaming; physics and character movement;
   persistence, save and replay; networking; rendering, windowing, input,
   UI and audio for the client. Today these build only inside the engine tree
   and the shipping hosts are engine executables.
2. Registration of game configuration, content roots and authoritative state
   through engine interfaces (d-addison/luminumbra#75), so the game can supply
   its content instead of the engine reading `data/common/` paths.
3. An install identity in the package. The SDK records only the numeric
   version, so a consumer cannot confirm the engine commit it was built from;
   the commit in the pin is checked by review, not by `find_package`.
4. Game-free engine targets enforced in CI (d-addison/luminumbra#79).

On the game side, the launchers also depend on extracting mechanics,
components and composition (#6), registering configuration, save, hash and
replay state (#7), and moving authored content (#8).

## Planned CI job

Not added yet: the job needs no secrets or new permissions, but it builds C++
and so is a CI change for owner review. The design:

- Trigger: pull requests and pushes to `main` that touch `launchers/`,
  `config/engine-pin.json` or this page; Linux first, Windows once the SDK
  installs there in engine CI.
- Permissions: `contents: read`; checkout with `persist-credentials: false`.
- Steps: check out this repository; check out `d-addison/luminumbra` at the
  pinned `commit` (a public repository, read-only); configure, build and
  install `tools/sdk` with `--parallel 2`; configure `launchers/` with the
  install prefix; build; run `ctest`. Then run
  `python3 -I -B tools/check_launchers.py --root .`.
- Refusal: the job fails if the checked-out engine `VERSION` does not equal
  `engine_version` in the pin, if `find_package` cannot satisfy the exact
  version and components, or if any CTest case fails.
- Time: the SDK is three small archives, so the job stays within the existing
  15-minute job limit; it must not raise any timeout.

## Remaining for the issue

Moving the real client and server launchers, splitting simulation from
presentation for a headless link, and the issue's evidence (engine pin and
install identity, independent build and run logs, and the client, server and
replay compatibility suite) all wait on the pieces above.
