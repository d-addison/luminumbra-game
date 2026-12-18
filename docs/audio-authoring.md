# Environmental audio authoring

The game owns its soundscape intent, its per-biome acoustic tuning and the
coverage matrix for environmental audio. Three documents in `content/audio/`
hold them. No audio payload lives in this repository: private recordings and
impulse responses are supplied separately, and the public tree guard refuses
audio file types.

The engine does not load these files yet. Engine issue
d-addison/luminumbra#2439 adds engine-side audio authoring schemas (acoustic
profiles, ambient layers, weather loop sets, thunder profiles and bank
manifests). When it lands, an exporter maps these documents onto it. Until
then they record the tuning and coverage in a form that CI can check.

## Owner decisions this data follows

Engine v0.5.0 targets a Steam-Audio-class acoustics library with convolution
reverb from authored impulse responses, a stylised and cinematic mix, full HRTF
and voice chat. For the game data that means:

- every acoustic profile has a reserved `impulse_response` slot from v1, so
  convolution can be added without a schema break;
- authored per-biome profiles are overrides, which win over the engine's
  future enclosure estimate (engine issue #2437);
- mix presets, voice limits and the limiter belong to the engine (engine issue
  #2438). The peak bound below is provisional until that limiter exists.

Ordinary client startup now has audio on, and `--no-audio` selects the null
backend (engine `docs/audio-release-policy.md`). This replaces the earlier
default-off requirement for v0.3.

## Documents

All three carry `engine_revision`, which must equal the revision of the pinned
bank inventory `tools/lumlib/engine_audio_inventory.json`. Every event name must
be in that inventory, except pending placeholders (below) and coverage rows that
record an event as missing from the bank.

### `content/audio/soundscape.json` (`luminumbra.game.soundscape.v1`)

- `pack`: id, integer version and `tuning_state`. `engine-baseline` means the
  values copy the engine's current hard-coded behaviour; they are not an
  accepted art direction. `authored` marks values chosen in a listening
  session.
- `ambient_layers`: looping beds on the `ambient` bus with a gate (`always`,
  `day`, `night`, `near-water`, `near-waterfall`). Day and night beds come as a
  pair with one crossfade time constant. An optional `wind_modulation` scales
  the bed from `calm_gain` to `full_gain` at `full_at_m_s`.
- `weather_loops`: loops driven by an input level with hysteresis.
  `stop_below` must be lower than `start_above`, so a loop cannot flutter at a
  storm-cell edge. The inputs come from the engine weather sample at the
  listener (category, precipitation and storm intensity), as
  `weather_inputs` in `tools/lumlib/audio_model.py` maps them:
  - `precipitation` and `storm`: the clamped intensities, in every category.
    This is the engine baseline, so the rain loop also passes its threshold in
    snowfall.
  - `snow`: the precipitation intensity in the snow category, otherwise 0.
  - `fog`: the weather fog layer density in the fog category (0.4 in the
    engine), otherwise 0.

  `select_weather_loops` in `tools/validators/audio.py` returns the loops that
  play for a set of input levels and the loops already playing. The pack has
  `rain` (`ambient_rain`), `snow` (`ambient_snow`) and `fog` (`ambient_fog`).
- `thunder`: the cue fires from the simulation strike schedule after
  distance divided by `speed_of_sound_m_s`. Gain is magnitude divided by
  `1 + distance / half_gain_distance_m`. `fallback` is the timer used when the
  live-weather bridge is off.
- `transitions`: dawn and dusk stings on the `events` bus with the music they
  switch to. `sun_elevation` must sit off the horizon so a crossing fires once.

#### Pending placeholder cues

A weather loop may name an event that the pinned bank does not have yet, such
as `ambient_snow` and `ambient_fog`. The name must still be a valid event name;
a path or file name is refused, and no audio payload is added. Placeholders are
pending entries: the soundscape is refused without `--allow-pending` and in
`--release` mode while any loop names one. The coverage row for the loop is the
sentinel: it must reference the loop and record the event as
`missing-from-bank` with `native_status: pending-owner-window`. A placeholder
becomes an ordinary cue when the engine bank adds the event and the inventory
pin is refreshed; the row then changes to `present`. Ambient layers, thunder
and transitions must still name bank events.

### `content/audio/acoustic_profiles.json` (`luminumbra.game.acoustic-profiles.v1`)

One profile per biome in the pinned engine inventory, sorted by biome, with
`preset`, `wet`, `dry` and `decay_s` (0.3 to 3.0 s). `impulse_response` is null
or an identity of a privately supplied file: `id`, `sha256`, `sample_rate_hz`
(44100 or 48000), `seconds` and `supply: "private"`. A path is never accepted.

Each profile's worst-case coherent peak gain must not exceed
`max_coherent_peak_gain` (1 to 4). The engine's current reverb is a single 90 ms
feedback delay line with feedback `min(0.85, decay / (decay + 1.2))`. When the
input repeats at the delay period every echo adds in phase, so the peak is
`dry + wet / (1 - feedback)`. The bound keeps authored tails stable and limits
clipping headroom before a limiter exists.

### `content/audio/event_coverage.json` (`luminumbra.game.audio-event-coverage.v1`)

The matrix for music, UI, ambience, weather, thunder, footstep and transition
events. Each row records the event, its bank status, the soundscape entry it
covers, a one-line trigger, the offline status with engine test references, and
the native status.

- `bank_status`: `present`, `missing-from-bank` (the engine names an event its
  bank lacks), `not-implemented` (no cue exists) or `no-event` (a lifecycle
  behaviour such as teardown).
- `offline_status`: `engine-headless-test` requires engine test paths in
  `offline_refs`; `untested` and `not-implemented` require none.
- `native_status`: `pending-owner-window` or `not-implemented`.
  `native_evidence` must be null. v1 has no accepted state, so this file cannot
  claim device, listening or packaged acceptance. Pending rows are refused
  without `--allow-pending` and in `--release` mode.

Every soundscape entry needs at least one coverage row, and every category
needs at least one row.

## Offline measurements

```
python3 -I -B tools/audio_tuning_report.py --root .
python3 -I -B tools/audio_tuning_report.py --root . --engine-root ENGINE_CHECKOUT
```

The report prints, per biome, the proxy feedback, the -60 dB tail time and the
coherent peak gain, and the thunder delay and gain at 0, 343, 1000 and 3000 m.
`--engine-root` also checks the pinned bank hashes and event sets against an
engine checkout at the pinned revision. The formulas live in
`tools/lumlib/audio_model.py` and copy the engine's.

Findings on the engine baseline:

- Every biome profile exceeds unity coherent peak gain (desert 1.08 to wetland
  1.63). The baseline is within the provisional 2.0 bound.
- Every authored decay is the engine default of 1.0 s, but the proxy's actual
  -60 dB tail is 0.79 s.
- The environmental audio material map names `footstep_metal` and
  `footstep_wood`, which the bank lacks.
- Snow and fog now have weather loops, but their events are placeholders the
  bank lacks (`ambient_snow`, `ambient_fog`), so they make no sound yet.

## Remaining work

- Art direction and target values come from the owner's listening session;
  until then `tuning_state` stays `engine-baseline`.
- Engine runtime loading of game soundscape data (engine issue #2439, with
  reload without rebuilding C++).
- Recordings and bank events for `ambient_snow` and `ambient_fog`, supplied
  privately, then an inventory pin refresh. The snow and fog thresholds are
  provisional until the listening session.
- Owner-window work: audible packaged output on two devices with captured
  process output (engine issue #2443), the full event matrix above, repeated
  world switching and teardown, and listening comparisons. None of it is
  claimed here.
