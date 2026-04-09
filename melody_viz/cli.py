"""Command-line interface for MelodyViz preprocessing.

Usage:
    python -m melody_viz <input_file> [--output animation_data.json] [--fps 24] [--x-speed 4.0]

This runs Phase 1 of the pipeline:
    Audio/MIDI → ParsedMusic → AnimationData → JSON file

The output JSON can then be loaded by the Blender scene builder (Phase 2).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="melody-viz",
        description="MelodyViz: Convert music files into Blender animation data.",
    )
    parser.add_argument(
        "input", type=str,
        help="Path to input music file (WAV, MP3, MIDI, etc.)",
    )
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Output JSON path (default: <input_stem>_animation.json)",
    )
    parser.add_argument("--fps", type=int, default=24, help="Animation FPS (default: 24)")
    parser.add_argument("--x-speed", type=float, default=4.0, help="X-axis speed in Blender units/sec")

    args = parser.parse_args(argv)

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    output_path = args.output
    if output_path is None:
        output_path = str(input_path.parent / f"{input_path.stem}_animation.json")

    print(f"[MelodyViz] Input:  {input_path}")
    print(f"[MelodyViz] Output: {output_path}")
    print(f"[MelodyViz] FPS:    {args.fps}")
    print()

    from .audio_processor import process_music_file
    from .animation_planner import plan_animation

    print("=" * 60)
    print("Phase 1: Music Parsing")
    print("=" * 60)
    music = process_music_file(str(input_path))
    print(f"  Notes found: {len(music.notes)}")
    print(f"  Duration:    {music.duration:.1f}s")
    print(f"  BPM:         {music.estimated_bpm}")
    print(f"  Time sig:    {music.time_signature}")
    treble = sum(1 for n in music.notes if n.staff == "treble")
    bass = sum(1 for n in music.notes if n.staff == "bass")
    print(f"  Treble:      {treble} notes")
    print(f"  Bass:        {bass} notes")
    print()

    print("=" * 60)
    print("Phase 2: Animation Planning")
    print("=" * 60)
    anim = plan_animation(music, fps=args.fps, x_speed=args.x_speed)
    print(f"  Total frames:  {anim.total_frames}")
    print(f"  Ball tracks:   {len(anim.ball_tracks)}")
    for t in anim.ball_tracks:
        print(f"    {t.ball_id}: {len(t.keyframes)} keyframes")
    print(f"  Note markers:  {len(anim.note_markers)}")
    print(f"  Staff length:  {anim.staff_length:.1f} units")
    print()

    anim.save(output_path)
    print(f"\n[MelodyViz] Done! Load '{output_path}' in Blender to build the scene.")


if __name__ == "__main__":
    main()
