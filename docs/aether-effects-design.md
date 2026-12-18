# Aether motes, currents and crystals: proposed design

Status: **proposed**. Nothing here is approved. The owner approves the art, the
field mapping, the accessibility rules and the budgets. Captures and costs come
later from an owner window and the engine's v0.8.0 measurements.

The data lives in `content/rendering/aether-effects.json`
(`luminumbra.game.aether-effects.v1`). It is checked by
`tools/validators/lighting_effects.py` and `tests/test_lighting_effects.py`.

## Goal

Show where aether gathers and where it flows. The issue's rules:

- concentration reads through **density and motion**;
- no blanket whitening of the world;
- no flicker that could harm players;
- natural material colour is kept;
- effects never change authority or any hash;
- the engine stays independent of aether.

## What the engine can do today (engine devel c5285042)

This design is limited to these engine features.

**Particles (`ParticlePass`).**

- Limits: 65,536 instances in a shared ring and 256 concurrent emitters.
- Each emitter is a data file (`luminumbra.particle_emitter.v1`) with:
  - a shape selector;
  - spawn rate and lifetime;
  - a spawn box;
  - a base velocity with jitter;
  - five-point size and RGBA curves over a particle's life;
  - an atlas layer;
  - additive or alpha blending;
  - wind response;
  - a velocity-aligned streak (aspect up to 16).
- Emitters are render only. Their descriptors are fixed-size and seeded from
  world state, so they never feed the world hash.
- The engine loads emitters by fixed names (ambient motes, rain, snow, splash,
  waterfall spray, fixture sparkle). The game cannot add its own emitters or
  drive spawn rate from a field yet.
- The engine content plan gives ambient particles at most 4,096 instances per
  visible biome.

**Surface glow tap (lighting pass).**

- The client can upload a world-XZ field grid, either one energy channel or
  energy plus a Lumin to Umbra polarity channel.
- The lighting pass adds a glow from it, but only on surfaces with an emissive
  material value (`response = clamp(emissiveIntensity)`). The engine comment
  explains why: lighting every surface washed the streamed region white.
- Polarity tints the glow towards a warm Lumin pole or a violet Umbra pole.

**Emissive material modulation.**

- The crystal glow of emissive materials can be scaled by
  `1 + field * modulation`.
- The `LuminCrystal` material has emissive intensity 3.
- With modulation 0 the output is pixel-identical.

**Volumetrics.** The froxel pass injects only sun and ambient light. There is no
local density injection, so this proposal has no aether haze.

The surface glow tap and material modulation are **named for aether inside the
engine**. Engine issue luminumbra#103 replaces them with a generic
field-to-render interface, and luminumbra#2474 adds a sample effect that is not
aether and a source scan that refuses aether identifiers. So every effect here
targets `field-to-render`. The engine paths that exist today are listed only as
an `interim_adapter` for mock-ups; they can never be the final adapter.

## Field mapping

| Field input | Meaning (game owned) | Drives |
| --- | --- | --- |
| energy, 0 to 1 | aether concentration | particle density, crystal emissive gain |
| polarity, -1 to 1 | Lumin to Umbra balance | hue tint only |
| flow (derived from the energy gradient) | where aether moves | mote drift, current streak direction and length |

Each effect has a five-point response curve, matching the engine's curve size.
The curve starts at 0, so a cell with no aether shows nothing and the frame is
unchanged. It never decreases, so more aether never looks like less.

## Effects

**Aether motes** (particles, up to 16 emitters and 2,048 instances).

- Concentration sets spawn density; flow sets a slow drift.
- Round additive points, slightly violet blue, at most 35 % opacity.
- A gentle 0.5 Hz breathing on opacity.

**Aether currents** (particles, up to 24 emitters and 1,536 instances).

- Where flow is strong, short velocity-aligned streaks (aspect up to 6) trace the
  direction of the gradient.
- Concentration sets how many streaks there are.
- No pulsing.

**Aether crystals** (emissive materials, no particles).

- Concentration raises crystal emissive gain by at most 2 times the authored
  value.
- A 0.25 Hz pulse.
- Only emissive materials respond, so rock, soil and foliage keep their natural
  colour.

Altogether the effects use 40 of the game's 64 emitters and 3,584 of its 4,096
instances. That share keeps at least half of the engine's emitters free for
weather and spray, and stays within the per-biome ambient cap.

## Accessibility

- Nothing pulses faster than 3 Hz, the general flash threshold. The proposed
  rates are 0.5 Hz and below.
- The player always has an effect intensity setting and a reduced motion
  setting.
- Reduced motion slows drift to at most a quarter, stops all pulsing and draws
  streaks as round points.
- Colours keep their weakest channel at least 0.3 below the strongest and lean
  blue-violet. This makes it impossible to express concentration by whitening.
- Non-emissive surface colour is never changed.

## Authority

The effects are presentation only. Every qualification scene compares the field
off against field levels and records a hash report. Simulation, replay and
lockstep hashes must be identical with effects on and off. That check is the
engine's luminumbra#2475 contract applied to game content.

## Scenes for qualification

- **Cave concentration ramp:** the cave walk workload, with the field off, low
  and high.
- **Surface crystal field:** the surface flight workload, with the field off, low
  and high.
- **Emitter determinism:** the engine's particle emitter determinism scenario,
  with the field off and high.

Each scene needs before and after images, a temporal capture and a hash on/off
report.

## Decisions for the owner

1. Art: the base colours, opacity and pulse rates, and whether polarity tints
   towards the engine's current Lumin and Umbra poles.
2. Field mapping: energy to density and emissive gain, and flow to drift and
   streaks.
3. Accessibility: the 3 Hz ceiling, the reduced motion behaviour and the
   intensity setting.
4. Budgets: the game share of 64 emitters and 4,096 instances, and its split
   across the three effects.

## Remaining work

- **Engine:**
  - the generic field-to-render interface (luminumbra#103);
  - the sample effect that is not aether (luminumbra#2474);
  - effect budgets, quotas and reproducibility (luminumbra#2475).
- **Game:** lighting tiers (luminumbra-game#27), because effect colour is judged
  on every lighting tier.
- **Owner:** approval of the decisions above.
- **Owner window:** before and after captures and the hash on/off reports.
- **Engine v0.8.0:** measured particle, frame and memory costs (`costs` stays
  null until then).
