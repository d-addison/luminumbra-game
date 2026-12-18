# Motion-history fixtures and reset triggers

The engine's v0.6.0 motion-history contract (engine `docs/motion-history.md`,
`RenderHistory.h` and `MotionFixtures.h`) defines previous-frame history,
the ten reasons that reset it, and seven-frame headless fixtures with a reset
at frame 3. This page describes the game-owned data that extends those
fixtures to the game's avatar, wildlife and items, and the catalogue that
maps gameplay events to engine reset reasons.

Nothing here renders. The engine's shipping passes do not consume the history
contract yet, so every entry is pending the owner's native capture window.

## Files

```
content/motion/
  motion_fixtures.json          luminumbra.game.motion-fixtures.v1
  history_reset_triggers.json   luminumbra.game.history-reset-triggers.v1
tools/validators/motion.py      validator for both documents
tools/motion_history_plan.py    prints the expanded plan as deterministic JSON
```

Both documents pin `engine_revision`. The validator holds the engine's reason
order, fixture names, `kFrameCount` (7) and `kResetFrame` (3) for that
revision; `motion_history_plan.py --engine-root` re-reads them from an engine
checkout and fails on drift.

## Fixtures

Each fixture has a full `base` state and seven `frames`. A frame is a delta:
it lists only the fields that change, and its state is the previous state with
the delta applied. All values are integers, booleans or short ids, so the
expansion is exact on every host.

| Field | Meaning |
| --- | --- |
| `subject` | `{kind, id}`; `wildlife` ids must be creatures in the pinned engine inventory, `rigid` ids must be items in `content/items/items.json` |
| `entity` | render instance slot; a change means the slot was reused |
| `mesh`, `skeleton` | mesh and rig ids; rigid motion has a null skeleton |
| `visible` | whether the instance is drawn this frame |
| `root_mm`, `yaw_mdeg` | root position in millimetres and yaw in millidegrees |
| `pose` | `{clip, phase_permille}` for skinned motion, null for rigid |
| `camera`, `world` | camera id and loaded world id |
| `render_size`, `output_size` | internal and output resolution |
| `window_mode`, `device_epoch` | display mode and device generation |

`issue` 20 fixtures are continuous motion: they must move the root, yaw or
pose, must not reset, and name a non-reset engine scene (`gait`, `run_cycle`,
`quads`, ...) as `engine_reference`. Motion fixtures must cover the avatar,
wildlife and a rigid item.

`issue` 21 fixtures are transitions: they reset at frame 3 only, and their
`engine_reference` is one of the reasons on that frame.

`expect_gameplay_hash_change` is always false: history is presentation state
and must never change the gameplay hash (engine #2456 checks this with history
on and off).

### Derived resets

`resets` lists the reasons expected on each frame, in engine `HistoryReset`
order. The validator derives them from the scripted change and requires an
exact match:

| Change from the previous frame | Reason | Scope |
| --- | --- | --- |
| `visible` false to true | `first_visibility` | set |
| `entity` | `reuse` | set |
| `mesh` | `mesh_change` | set |
| `skeleton` | `skeleton_change` | set |
| root moves more than `teleport_threshold_mm`, or `world` changes | `teleport` | set |
| `camera`, or `world` changes | `camera_cut` | all |
| `output_size` | `resize` | all |
| `render_size` with the same `output_size` | `render_scale_change` | all |
| `window_mode` | `window_mode_change` | all |
| `device_epoch` | `device_reset` | all |

"set" reasons reset only the affected instance's history; "all" reasons
invalidate every history resource. Hiding an instance resets nothing; showing
it again does.

`teleport_threshold_mm` (2000) is a game proposal. The engine signals teleport
from gameplay and has no distance rule; the threshold only lets the fixtures
state when a jump is large enough that history must not be reused.

## Reset trigger catalogue

Each row maps one gameplay event to engine reasons:

- `reasons` in engine order, and `scope` (`all` when any reason is view-wide,
  otherwise `set`);
- `fixture`, whose reset reasons must equal the row's reasons exactly;
- `engine_gap`, null or one line describing what the engine lacks;
- `native_status` `pending-owner-window` and `native_evidence` null.

Every engine reason must be covered by at least one row. Pending rows are
refused without `--allow-pending` and always in `--release`, like other
pending content.

`world-replacement` is the one gap: the engine has no reason for replacing the
loaded world. The game maps it to `camera_cut` plus `teleport` until the
engine decides whether a dedicated reason is needed.

## Remaining work outside this repository

- Engine wiring of previous transforms and bone palettes into the live renderer,
  per-resource validity and disocclusion, and the reset matrix on native
  hardware (engine v0.6.0 issues).
- Generated animated avatars (game #14) to replace the reference avatar ids.
- Owner native captures for every catalogue row; only then may a later schema
  version record native evidence.

## Checks

```
python3 -I -B -m unittest discover -s tests -v
python3 -I -B tools/validate_content.py --root . --allow-pending
python3 -I -B tools/motion_history_plan.py --root .
```
