"""Run the MelodyViz build against Blender C in ball-only mode.

This entrypoint intentionally accepts only two user inputs:
1. MIDI path
2. Audio path
"""

from __future__ import annotations

import argparse
import sys

from .blender_conn import BlenderConnection
from .pipeline import DEFAULT_MIDI, DEFAULT_WAV, V3Pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MelodyViz on Blender C (port 9878)")
    parser.add_argument("--midi", default=DEFAULT_MIDI, help="Path to MIDI file")
    parser.add_argument("--wav", default=DEFAULT_WAV, help="Path to WAV audio file")
    args = parser.parse_args()

    blender = BlenderConnection(port=9878, label="ProjectC")
    if not blender.ping():
        print("Cannot connect to Blender C on port 9878")
        return 1

    pipeline = V3Pipeline(
        blender=blender,
        midi_path=args.midi,
        wav_path=args.wav,
        animation_mode="ball_only",
    )
    pipeline.run_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
