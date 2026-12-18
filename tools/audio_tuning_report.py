#!/usr/bin/env python3
"""Print offline measurements of the authored environmental audio tuning.

The report validates content/audio/acoustic_profiles.json and
content/audio/soundscape.json, then prints JSON with, for each biome profile,
the engine reverb proxy's feedback, its -60 dB tail time and its worst-case
coherent peak gain, plus the thunder delay and gain at fixed distances.

These are measurements of authored numbers through a copy of the engine's
formulas. They are not recordings and say nothing about device output.

Usage:
  python3 -I -B tools/audio_tuning_report.py --root .
  python3 -I -B tools/audio_tuning_report.py --root . --engine-root ENGINE_CHECKOUT

--engine-root also checks the pinned bank hashes and event sets against an
engine checkout that the caller has placed at the pinned revision.

Exit codes: 0 ok, 1 validation failed, 2 usage error.
"""

import argparse
import json
import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from lumlib import audio_model  # noqa: E402
from lumlib.diagnostics import SingleLineParser, printable  # noqa: E402
from lumlib.schema import SchemaError  # noqa: E402
from validators import audio  # noqa: E402

THUNDER_DISTANCES_M = (0, 343, 1000, 3000)


def build_report(root, engine_root=None):
    inventory = audio.load_inventory(root)
    if engine_root is not None:
        audio.verify_engine_sources(inventory, engine_root)
    profiles = audio.check_profiles(audio._load(root, audio.PROFILES_PATH), inventory, audio._biomes(root))
    soundscape = audio._load(root, audio.SOUNDSCAPE_PATH)
    audio.check_soundscape(soundscape, inventory)
    thunder = soundscape["thunder"]
    rows = []
    if thunder is not None:
        for distance in THUNDER_DISTANCES_M:
            rows.append({
                "distance_m": distance,
                "delay_s": round(audio_model.thunder_delay_s(distance, thunder["speed_of_sound_m_s"]), 3),
                "gain_at_full_magnitude": round(
                    audio_model.thunder_gain(1, distance, thunder["half_gain_distance_m"]), 4),
            })
    return {
        "engine_revision": inventory["engine_revision"],
        "tuning_state": profiles["tuning_state"],
        "max_coherent_peak_gain": float(profiles["max_coherent_peak_gain"]),
        "profiles": audio.measure_profiles(profiles),
        "thunder": rows,
    }


def main(argv=None):
    parser = SingleLineParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True)
    parser.add_argument("--engine-root")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root) or (args.engine_root and not os.path.isdir(args.engine_root)):
        print("usage error: --root and --engine-root must be directories", file=sys.stderr)
        return 2
    try:
        report = build_report(args.root, args.engine_root)
    except (SchemaError, OSError, ValueError) as exc:
        print(printable(str(exc)), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
