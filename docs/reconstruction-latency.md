# Reconstruction, resolution and latency choices

This is the game-side groundwork for the v0.8.0 reconstruction and latency
milestone. It describes which choices the game may offer the player and which
representative scenes those choices must be judged in. It does not measure
anything: every timing number, frame budget and latency bar belongs to the
engine's v0.8.0 profiling and optimization milestone, and the validator refuses
timing keys in these files.

## Files

| File | Schema | Purpose |
| --- | --- | --- |
| `content/rendering/reconstruction-latency.json` | `luminumbra.game.reconstruction-options.v1` | Every reconstruction, resolution and latency option, its engine state and what happens when it cannot be used |
| `content/rendering/visual-input-workloads.json` | `luminumbra.game.visual-input-workloads.v1` | Representative visual and input workloads, the option sets each is judged with, and what is measured |

`tools/validators/reconstruction.py` validates both. `tests/test_reconstruction.py`
checks the real files and a mutation for each rule.

## Option states

- `available`: the engine exposes the option today. Its values are the values
  the engine accepts (render scale 0.5 to 1.0, vsync, the engine frame caps).
- `engine-fixed`: the engine always applies it and offers no toggle. TAAU is in
  this state; option sets may not request it.
- `unavailable`: the engine has no implementation yet. The option is off-only,
  names its engine blockers, and names a live fallback. FSR, XeSS, DLSS super
  resolution, dynamic resolution, NVIDIA Reflex, AMD Anti-Lag and frame
  generation are here.

## Rules the validator enforces

- An unavailable option can only be off, has no engine source, names blockers in
  `owner/repo#N` form and falls back to an option that is not unavailable.
- An option never appears active while every prerequisite in one of its
  requirement groups is unavailable, and requirements may not form a cycle.
- Frame generation needs both a reconstruction group and a latency group, so it
  is never offered without a low-latency mode.
- The native baseline renders at full scale and only uses live options.
- Hardware or driver changes fall back explicitly and the player is always told.
- Each option set only requests valid values and satisfies its own requirements.
  A workload that uses a set requesting an unavailable option is
  `pending-engine` and carries that option's blockers.
- Every runnable workload measures the native set. Together the workloads
  cover every aspect the issue names: foliage, water, transparency, animation,
  occlusion, streaming, camera cuts and ui. Game workload references must exist
  under `content/workloads/`; engine references must be engine runtime
  scenarios.
- Measurements are owned by `engine-v0.8.0`. Base render rate, displayed rate,
  input response and resource budget are reported separately (the first three
  are required), and generated frames are flagged so they never count as
  simulated frames.
- Nothing is accepted without evidence.

## Remaining work

- Engine: upscalers (luminumbra#97), dynamic resolution (luminumbra#98),
  low-latency modes (luminumbra#99), frame generation (luminumbra#100) and the
  production backend that vendor libraries need (luminumbra#93).
- Owner window: native captures of each workload on the qualification hardware,
  recorded as evidence before any workload or option moves to `accepted`.
- Engine v0.8.0: the timing bars those captures are judged against.
