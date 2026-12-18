"""Offline mirror of the engine's environmental audio math.

The constants and formulas copy the engine at the revision pinned in
tools/lumlib/engine_audio_inventory.json:

- src/luminumbra_client/audio/EnvironmentalAudioModel.h: the reverb proxy is a
  single feedback delay line (90 ms) whose feedback is
  min(0.85, decay / (decay + 1.2)).
- src/luminumbra_client/audio/IAudioManager.h: ThunderCueGain is
  clamp(magnitude, 0, 1) / (1 + distance / 600).
- src/luminumbra_client/app/FrameAudio.cpp: a scheduled thunder cue fires
  after distance / 343 seconds.
- src/luminumbra_common/systems/WeatherSystem.h and
  src/luminumbra_client/rendering/WeatherRenderBridge.h: a weather sample has a
  category (clear, overcast, rain, snow, fog), a precipitation intensity and a
  storm intensity. Precipitation in the snow category is snowfall, and the fog
  category adds a weather fog layer of density 0.4.

These functions measure authored data offline. They do not play audio and do
not show what a device outputs.
"""

import math

PROXY_DELAY_S = 0.09
PROXY_MAX_FEEDBACK = 0.85
PROXY_DECAY_HALF_S = 1.2
THUNDER_HALF_GAIN_M = 600.0
SPEED_OF_SOUND_M_S = 343.0
MINUS_60_DB = 1.0e-3
WEATHER_CATEGORIES = ("clear", "overcast", "rain", "snow", "fog")
FOG_LAYER_DENSITY = 0.4


def _clamp01(value):
    return min(1.0, max(0.0, value))


def proxy_feedback(decay_s):
    """Feedback gain of the engine's delay-line reverb proxy for an authored decay."""
    d = max(0.0, float(decay_s))
    return min(PROXY_MAX_FEEDBACK, d / (d + PROXY_DECAY_HALF_S))


def proxy_t60_s(decay_s):
    """Seconds until the proxy's echo train falls by 60 dB (0 when feedback is 0)."""
    feedback = proxy_feedback(decay_s)
    if feedback <= 0.0:
        return 0.0
    repeats = math.log(MINUS_60_DB) / math.log(feedback)
    return repeats * PROXY_DELAY_S


def coherent_peak_gain(wet, dry, decay_s):
    """Worst-case steady gain when the input repeats at the delay period.

    Every echo then adds in phase, so the wet path sums to wet / (1 - feedback).
    A value above 1 can clip a full-scale input before any limiter.
    """
    feedback = proxy_feedback(decay_s)
    return _clamp01(float(dry)) + _clamp01(float(wet)) / (1.0 - feedback)


def thunder_gain(magnitude, distance_m, half_gain_m=THUNDER_HALF_GAIN_M):
    """Engine ThunderCueGain with an authored half-gain distance."""
    return _clamp01(float(magnitude)) / (1.0 + max(float(distance_m), 0.0) / float(half_gain_m))


def thunder_delay_s(distance_m, speed_m_s=SPEED_OF_SOUND_M_S):
    """Seconds between a strike and its cue at the listener."""
    return max(float(distance_m), 0.0) / float(speed_m_s)


def weather_inputs(category, precip_intensity, storm_intensity):
    """Levels of the soundscape weather loop inputs for one weather sample at the listener.

    precipitation and storm are the sample's clamped intensities in every
    category, as the engine's rain ambience uses them today. snow is the
    precipitation intensity only in the snow category, and fog is the weather
    fog layer density only in the fog category.
    """
    if category not in WEATHER_CATEGORIES:
        raise ValueError("unknown weather category: %r" % (category,))
    precip = _clamp01(float(precip_intensity))
    return {
        "precipitation": precip,
        "storm": _clamp01(float(storm_intensity)),
        "snow": precip if category == "snow" else 0.0,
        "fog": FOG_LAYER_DENSITY if category == "fog" else 0.0,
    }
