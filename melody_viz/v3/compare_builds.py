"""Compare review-ball driven builds between Blender B and Blender C."""

from __future__ import annotations

import argparse
from typing import Any

from .blender_conn import BlenderConnection
from .pipeline import DEFAULT_FPS, DEFAULT_MIDI
from .validator import _expected_frames, _load_remote_summary, _sync_check

VALUE_TOLERANCE = 1e-4


def _channel(action: dict[str, Any] | None, name: str) -> list[dict[str, Any]]:
    if not action:
        return []
    return action.get("channels", {}).get(name, [])


def _index_by_name(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["name"]: item for item in items}


def _contact_frames(instances: list[dict[str, Any]]) -> list[int]:
    frames: list[int] = []
    for instance in instances:
        action = instance.get("action")
        z_points = {int(round(p["frame"])): float(p["value"]) for p in _channel(action, "location[2]")}
        scale_points = {int(round(p["frame"])): float(p["value"]) for p in _channel(action, "scale[0]")}
        for frame, z_value in z_points.items():
            if abs(z_value) <= 1e-6 and scale_points.get(frame, 0.0) >= 0.23:
                frames.append(frame)
    return sorted(frames)


def _compare_instance_channels(
    left_items: list[dict[str, Any]],
    right_items: list[dict[str, Any]],
) -> dict[str, Any]:
    left_map = _index_by_name(left_items)
    right_map = _index_by_name(right_items)
    names = sorted(set(left_map) | set(right_map))
    per_object: dict[str, Any] = {}

    for name in names:
        left = left_map.get(name)
        right = right_map.get(name)
        if not left or not right:
            per_object[name] = {"exists_on_both": False}
            continue

        channels: dict[str, Any] = {}
        exact_match = True
        for channel_name in ("location[0]", "location[1]", "location[2]", "scale[0]"):
            left_points = _channel(left.get("action"), channel_name)
            right_points = _channel(right.get("action"), channel_name)
            left_frames = [int(round(p["frame"])) for p in left_points]
            right_frames = [int(round(p["frame"])) for p in right_points]
            frames_match = left_frames == right_frames
            max_delta = None
            values_match = False
            if frames_match and left_points and right_points:
                deltas = [
                    abs(float(lp["value"]) - float(rp["value"]))
                    for lp, rp in zip(left_points, right_points, strict=True)
                ]
                max_delta = max(deltas) if deltas else 0.0
                values_match = max_delta <= VALUE_TOLERANCE
            elif frames_match and not left_points and not right_points:
                values_match = True
                max_delta = 0.0

            channels[channel_name] = {
                "frames_match": frames_match,
                "keyframe_count_b": len(left_points),
                "keyframe_count_c": len(right_points),
                "max_value_delta": max_delta,
                "values_match": values_match,
            }
            exact_match = exact_match and frames_match and values_match

        per_object[name] = {"exists_on_both": True, "exact_match": exact_match, "channels": channels}

    return {
        "names_b": sorted(left_map),
        "names_c": sorted(right_map),
        "same_object_names": sorted(left_map) == sorted(right_map),
        "per_object": per_object,
    }


def build_report(
    summary_b: dict[str, Any],
    summary_c: dict[str, Any],
    midi_path: str = DEFAULT_MIDI,
    fps: int = DEFAULT_FPS,
) -> dict[str, Any]:
    treble_b = summary_b["review_ball_instances"]["treble"]
    treble_c = summary_c["review_ball_instances"]["treble"]
    bass_b = summary_b["review_ball_instances"]["bass"]
    bass_c = summary_c["review_ball_instances"]["bass"]

    actual_head_b = _contact_frames(treble_b)
    actual_head_c = _contact_frames(treble_c)
    actual_bottom_b = _contact_frames(bass_b)
    actual_bottom_c = _contact_frames(bass_c)

    expected_head = _expected_frames(midi_path, track=0, count=len(actual_head_c), fps=fps)
    expected_bottom = _expected_frames(midi_path, track=1, count=len(actual_bottom_c), fps=fps)

    return {
        "ui": {
            "b_has_sequencer": "SEQUENCE_EDITOR" in summary_b["scene"]["areas"],
            "c_has_sequencer": "SEQUENCE_EDITOR" in summary_c["scene"]["areas"],
            "b_audio_strips": summary_b["scene"]["sequences"],
            "c_audio_strips": summary_c["scene"]["sequences"],
        },
        "scene_parity": {
            "frame_range_matches": (
                summary_b["scene"]["frame_start"] == summary_c["scene"]["frame_start"]
                and summary_b["scene"]["frame_end"] == summary_c["scene"]["frame_end"]
            ),
            "fps_matches": summary_b["scene"]["fps"] == summary_c["scene"]["fps"],
            "sync_mode_matches": summary_b["scene"]["sync_mode"] == summary_c["scene"]["sync_mode"],
            "noteheads_match": (
                int(summary_b["scene"]["collections"].get("NoteHeads", 0))
                == int(summary_c["scene"]["collections"].get("NoteHeads", 0))
            ),
            "review_balls_match": (
                int(summary_b["scene"]["collections"].get("ReviewBalls", 0))
                == int(summary_c["scene"]["collections"].get("ReviewBalls", 0))
            ),
        },
        "ball_parity": {
            "treble": _compare_instance_channels(treble_b, treble_c),
            "bass": _compare_instance_channels(bass_b, bass_c),
        },
        "beat_sync": {
            "ball_head_b_vs_expected": _sync_check(actual_head_b, expected_head).__dict__,
            "ball_head_c_vs_expected": _sync_check(actual_head_c, expected_head).__dict__,
            "ball_bottom_b_vs_expected": _sync_check(actual_bottom_b, expected_bottom).__dict__,
            "ball_bottom_c_vs_expected": _sync_check(actual_bottom_c, expected_bottom).__dict__,
            "head_frames_b_eq_c": actual_head_b == actual_head_c,
            "bottom_frames_b_eq_c": actual_bottom_b == actual_bottom_c,
        },
    }


def report_to_markdown(report: dict[str, Any]) -> str:
    ui = report["ui"]
    scene = report["scene_parity"]
    balls = report["ball_parity"]
    sync = report["beat_sync"]

    lines = [
        "# Blender B vs C Review-Ball Report",
        "",
        "## UI / Scene",
        f"- Blender B sequencer visible: `{ui['b_has_sequencer']}`",
        f"- Blender C sequencer visible: `{ui['c_has_sequencer']}`",
        f"- Blender B audio strips: `{len(ui['b_audio_strips'])}`",
        f"- Blender C audio strips: `{len(ui['c_audio_strips'])}`",
        f"- Frame range matches: `{scene['frame_range_matches']}`",
        f"- FPS matches: `{scene['fps_matches']}`",
        f"- Sync mode matches: `{scene['sync_mode_matches']}`",
        f"- NoteHead collection count matches: `{scene['noteheads_match']}`",
        f"- ReviewBalls collection count matches: `{scene['review_balls_match']}`",
        "",
        "## Ball Parity",
    ]

    for staff_name, label in (("treble", "Treble"), ("bass", "Bass")):
        item = balls[staff_name]
        lines.append(f"- {label} object names match: `{item['same_object_names']}` ({item['names_b']} vs {item['names_c']})")
        for object_name, detail in item["per_object"].items():
            if not detail["exists_on_both"]:
                lines.append(f"- {object_name}: missing on one side")
                continue
            lines.append(f"- {object_name}: exact keyframe parity `{detail['exact_match']}`")

    lines.extend(
        [
            "",
            "## Beat Sync",
            f"- BallHead B vs expected within ±1 frame: `{sync['ball_head_b_vs_expected']['within_tolerance']}`",
            f"- BallHead C vs expected within ±1 frame: `{sync['ball_head_c_vs_expected']['within_tolerance']}`",
            f"- BallBottom B vs expected within ±1 frame: `{sync['ball_bottom_b_vs_expected']['within_tolerance']}`",
            f"- BallBottom C vs expected within ±1 frame: `{sync['ball_bottom_c_vs_expected']['within_tolerance']}`",
            f"- BallHead contact frames B == C: `{sync['head_frames_b_eq_c']}`",
            f"- BallBottom contact frames B == C: `{sync['bottom_frames_b_eq_c']}`",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Blender B and C review-ball builds")
    parser.add_argument("--left-port", type=int, default=9877, help="Blender B port")
    parser.add_argument("--right-port", type=int, default=9878, help="Blender C port")
    parser.add_argument("--midi", default=DEFAULT_MIDI, help="Path to MIDI file")
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS, help="Frame rate")
    parser.add_argument("--format", choices=("markdown", "text"), default="text")
    args = parser.parse_args()

    left = BlenderConnection(port=args.left_port, label="ProjectB")
    right = BlenderConnection(port=args.right_port, label="ProjectC")

    if not left.ping():
        raise SystemExit(f"Cannot connect to Blender B on port {args.left_port}")
    if not right.ping():
        raise SystemExit(f"Cannot connect to Blender C on port {args.right_port}")

    report = build_report(
        _load_remote_summary(left),
        _load_remote_summary(right),
        midi_path=args.midi,
        fps=args.fps,
    )
    text = report_to_markdown(report)
    print(text if args.format == "markdown" else text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
