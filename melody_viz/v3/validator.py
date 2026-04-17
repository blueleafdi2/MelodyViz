"""Validation utilities for comparing Project A and Project B MelodyViz scenes.

This module connects to the two Blender instances used by the project and
produces a structured report focused on:
1. UI/layout parity (for the waveform / sequencer panel)
2. Scene structure parity
3. Projectile animation model parity
4. Beat-sync checks against parsed MIDI note-on timing
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .blender_conn import BlenderConnection, project_a, project_b
from .midi_analyzer import analyze_midi
from .pipeline import AUDIO_FRAME_OFFSET, DEFAULT_FPS, DEFAULT_MIDI

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REF_ANIMATION_JSON = BASE_DIR / "assets" / "reference_data" / "project_a_animation.json"
REF_NOTEHEADS_JSON = BASE_DIR / "assets" / "reference_data" / "project_b_noteheads.json"
SYNC_TOLERANCE_FRAMES = 1


SCENE_SUMMARY_CODE = r"""
import bpy, json

scene = bpy.context.scene

def collect_action(obj):
    if not obj or not obj.animation_data or not obj.animation_data.action:
        return None
    action = obj.animation_data.action
    channels = {}
    for fc in action.fcurves:
        key = f"{fc.data_path}[{fc.array_index}]"
        channels[key] = [
            {
                "frame": round(float(k.co[0]), 4),
                "value": round(float(k.co[1]), 6),
                "interpolation": k.interpolation,
            }
            for k in fc.keyframe_points
        ]
    return {"name": action.name, "channels": channels}

def collect_object(name):
    obj = bpy.data.objects.get(name)
    if not obj:
        return None
    return {
        "name": obj.name,
        "type": obj.type,
        "location": [round(float(v), 4) for v in obj.location],
        "scale": [round(float(v), 4) for v in obj.scale],
        "modifiers": [
            {
                "name": m.name,
                "type": m.type,
                "object": getattr(getattr(m, "object", None), "name", None),
            }
            for m in obj.modifiers
        ],
        "action": collect_action(obj),
    }

def collect_curve(name):
    obj = bpy.data.objects.get(name)
    if not obj or obj.type != "CURVE" or not obj.data.splines:
        return None
    spline = obj.data.splines[0]
    pts = list(getattr(spline, "bezier_points", []))
    return {
        "name": name,
        "point_count": len(pts),
        "first_points": [
            [round(float(p.co.x), 4), round(float(p.co.y), 4), round(float(p.co.z), 4)]
            for p in pts[:6]
        ],
        "last_points": [
            [round(float(p.co.x), 4), round(float(p.co.y), 4), round(float(p.co.z), 4)]
            for p in pts[-6:]
        ],
    }

def collect_projectiles(prefix):
    items = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if not obj.name.startswith(prefix):
            continue
        items.append(
            {
                "name": obj.name,
                "type": obj.type,
                "modifiers": [
                    {
                        "name": m.name,
                        "type": m.type,
                        "object": getattr(getattr(m, "object", None), "name", None),
                    }
                    for m in obj.modifiers
                ],
                "action": collect_action(obj),
            }
        )
    return items

collections = {}
for coll in bpy.data.collections:
    collections[coll.name] = len(coll.objects)

sequences = []
if scene.sequence_editor:
    seqs = getattr(scene.sequence_editor, "sequences_all", scene.sequence_editor.sequences)
    for seq in seqs:
        sequences.append(
            {
                "name": seq.name,
                "type": seq.type,
                "frame_start": int(seq.frame_start),
                "frame_final_start": int(seq.frame_final_start),
                "frame_final_end": int(seq.frame_final_end),
                "channel": int(seq.channel),
            }
        )

out = {
    "scene": {
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps,
        "sync_mode": scene.sync_mode,
        "engine": scene.render.engine,
        "areas": [area.type for area in bpy.context.screen.areas],
        "object_count": len(bpy.data.objects),
        "materials_count": len(bpy.data.materials),
        "collections": collections,
        "sequences": sequences,
    },
    "objects": {
        "ProjectileHead": collect_object("ProjectileHead"),
        "ProjectileBottom": collect_object("ProjectileBottom"),
        "CameraController": collect_object("CameraController"),
    },
    "projectile_instances": {
        "treble": collect_projectiles("ProjectileHead"),
        "bass": collect_projectiles("ProjectileBottom"),
    },
    "review_ball_instances": {
        "treble": collect_projectiles("BallHead"),
        "bass": collect_projectiles("BallBottom"),
    },
    "curves": {
        "SimpleBounceCurveObject.005": collect_curve("SimpleBounceCurveObject.005"),
        "SimpleBounceCurveObject.006": collect_curve("SimpleBounceCurveObject.006"),
    },
}

print(json.dumps(out))
"""


@dataclass
class SyncCheck:
    actual_touchdowns: int
    expected_touchdowns: int
    matched_touchdowns: int
    missing_touchdowns: int
    unexpected_touchdowns: int
    max_abs_delta: int | None
    mean_abs_delta: float | None
    within_tolerance: bool
    trailing_expected_frames: list[int]
    missing_frame_counts: dict[int, int]
    unexpected_frame_counts: dict[int, int]
    expected_polyphonic_frames: dict[int, int]
    actual_polyphonic_frames: dict[int, int]


def _load_remote_summary(blender: BlenderConnection) -> dict[str, Any]:
    last_error = None
    for _ in range(3):
        try:
            raw = blender.execute_and_print(SCENE_SUMMARY_CODE)
            return json.loads(raw)
        except Exception as exc:  # noqa: BLE001 - we want a resilient validation pass
            last_error = exc
    raise RuntimeError(f"Failed to query {blender.label}: {last_error}") from last_error


def _load_reference_animation() -> dict[str, Any]:
    return json.loads(REF_ANIMATION_JSON.read_text())


def _load_reference_noteheads() -> list[dict[str, Any]]:
    return json.loads(REF_NOTEHEADS_JSON.read_text())


def _touchdown_frames(action: dict[str, Any] | None) -> list[int]:
    if not action:
        return []
    z_channel = action["channels"].get("location[2]", [])
    return [int(round(point["frame"])) for point in z_channel if abs(point["value"]) <= 1e-6]


def _curve_touchdown_frames(projectile_instances: list[dict[str, Any]]) -> list[int]:
    """Collect touch frames for curve-driven projectile objects.

    In the curve-driven model we insert `location[0]` keys for:
    1. approach
    2. every true note hit
    3. exit
    So the real touchdowns are the interior X keyframes.
    """
    frames: list[int] = []
    for instance in projectile_instances:
        action = instance.get("action")
        if not action:
            continue
        x_channel = action["channels"].get("location[0]", [])
        if len(x_channel) >= 3:
            frames.extend(int(round(point["frame"])) for point in x_channel[1:-1])
        elif len(x_channel) > 0:
            frames.extend(int(round(point["frame"])) for point in x_channel)
    return sorted(frames)


def _expected_frames(midi_path: str, track: int, count: int, fps: int) -> list[int]:
    analysis = analyze_midi(midi_path)
    notes = [note for note in analysis.notes if note.track == track]
    frames = [max(1, int(AUDIO_FRAME_OFFSET + note.start_sec * fps)) for note in notes]
    return frames[:count]


def _sync_check(actual: list[int], expected: list[int]) -> SyncCheck:
    actual_counter = Counter(actual)
    expected_counter = Counter(expected)
    matched_touchdowns = sum(
        min(actual_counter[frame], expected_counter[frame])
        for frame in sorted(set(actual_counter) | set(expected_counter))
    )
    missing_frame_counts = {
        frame: expected_counter[frame] - actual_counter.get(frame, 0)
        for frame in sorted(expected_counter)
        if expected_counter[frame] > actual_counter.get(frame, 0)
    }
    unexpected_frame_counts = {
        frame: actual_counter[frame] - expected_counter.get(frame, 0)
        for frame in sorted(actual_counter)
        if actual_counter[frame] > expected_counter.get(frame, 0)
    }
    expected_polyphonic_frames = {
        frame: count for frame, count in sorted(expected_counter.items()) if count > 1
    }
    actual_polyphonic_frames = {
        frame: count for frame, count in sorted(actual_counter.items()) if count > 1
    }
    pair_count = min(len(actual), len(expected))
    if pair_count == 0:
        return SyncCheck(
            actual_touchdowns=len(actual),
            expected_touchdowns=len(expected),
            matched_touchdowns=matched_touchdowns,
            missing_touchdowns=max(0, len(expected) - matched_touchdowns),
            unexpected_touchdowns=max(0, len(actual) - matched_touchdowns),
            max_abs_delta=None,
            mean_abs_delta=None,
            within_tolerance=False,
            trailing_expected_frames=expected,
            missing_frame_counts=missing_frame_counts,
            unexpected_frame_counts=unexpected_frame_counts,
            expected_polyphonic_frames=expected_polyphonic_frames,
            actual_polyphonic_frames=actual_polyphonic_frames,
        )
    deltas = [actual[i] - expected[i] for i in range(pair_count)]
    abs_deltas = [abs(delta) for delta in deltas]
    return SyncCheck(
        actual_touchdowns=len(actual),
        expected_touchdowns=len(expected),
        matched_touchdowns=matched_touchdowns,
        missing_touchdowns=max(0, len(expected) - matched_touchdowns),
        unexpected_touchdowns=max(0, len(actual) - matched_touchdowns),
        max_abs_delta=max(abs_deltas),
        mean_abs_delta=round(sum(abs_deltas) / len(abs_deltas), 3),
        within_tolerance=(
            max(abs_deltas) <= SYNC_TOLERANCE_FRAMES
            and len(missing_frame_counts) == 0
            and len(unexpected_frame_counts) == 0
        ),
        trailing_expected_frames=expected[pair_count:],
        missing_frame_counts=missing_frame_counts,
        unexpected_frame_counts=unexpected_frame_counts,
        expected_polyphonic_frames=expected_polyphonic_frames,
        actual_polyphonic_frames=actual_polyphonic_frames,
    )


def _channel_count(action: dict[str, Any] | None, channel: str) -> int:
    if not action:
        return 0
    return len(action["channels"].get(channel, []))


def _collection_count(summary: dict[str, Any], name: str) -> int:
    return int(summary["scene"]["collections"].get(name, 0))


def _notehead_position_delta(summary_b: dict[str, Any]) -> dict[str, Any]:
    ref = _load_reference_noteheads()
    count = _collection_count(summary_b, "NoteHeads")
    return {
        "reference_count": len(ref),
        "scene_count": count,
        "count_matches": count == len(ref),
    }


def build_report(
    summary_a: dict[str, Any],
    summary_b: dict[str, Any],
    midi_path: str = DEFAULT_MIDI,
    fps: int = DEFAULT_FPS,
) -> dict[str, Any]:
    ref_animation = _load_reference_animation()
    head_obj_a = summary_a["objects"].get("ProjectileHead") or {}
    bottom_obj_a = summary_a["objects"].get("ProjectileBottom") or {}
    head_obj_b = summary_b["objects"].get("ProjectileHead") or {}
    bottom_obj_b = summary_b["objects"].get("ProjectileBottom") or {}

    head_action_a = head_obj_a.get("action")
    bottom_action_a = bottom_obj_a.get("action")
    head_action_b = head_obj_b.get("action")
    bottom_action_b = bottom_obj_b.get("action")

    head_instances_b = summary_b["projectile_instances"]["treble"]
    bottom_instances_b = summary_b["projectile_instances"]["bass"]

    if any(instance["modifiers"] for instance in head_instances_b):
        head_touchdowns = _curve_touchdown_frames(head_instances_b)
    else:
        head_touchdowns = _touchdown_frames(head_action_b)

    if any(instance["modifiers"] for instance in bottom_instances_b):
        bottom_touchdowns = _curve_touchdown_frames(bottom_instances_b)
    else:
        bottom_touchdowns = _touchdown_frames(bottom_action_b)

    expected_head = _expected_frames(midi_path, track=0, count=len(head_touchdowns), fps=fps)
    expected_bottom = _expected_frames(midi_path, track=1, count=len(bottom_touchdowns), fps=fps)

    return {
        "ui": {
            "project_a_has_sequencer_area": "SEQUENCE_EDITOR" in summary_a["scene"]["areas"],
            "project_b_has_sequencer_area": "SEQUENCE_EDITOR" in summary_b["scene"]["areas"],
            "project_a_audio_strips": summary_a["scene"]["sequences"],
            "project_b_audio_strips": summary_b["scene"]["sequences"],
        },
        "scene_parity": {
            "frame_range_matches": (
                summary_a["scene"]["frame_start"] == summary_b["scene"]["frame_start"]
                and summary_a["scene"]["frame_end"] == summary_b["scene"]["frame_end"]
            ),
            "fps_matches": summary_a["scene"]["fps"] == summary_b["scene"]["fps"],
            "sync_mode_matches": summary_a["scene"]["sync_mode"] == summary_b["scene"]["sync_mode"],
            "noteheads": _notehead_position_delta(summary_b),
        },
        "projectile_model": {
            "project_a_curve_modifiers": {
                "ProjectileHead": head_obj_a.get("modifiers", []),
                "ProjectileBottom": bottom_obj_a.get("modifiers", []),
            },
            "project_b_curve_modifiers": {
                "ProjectileHead": head_obj_b.get("modifiers", []),
                "ProjectileBottom": bottom_obj_b.get("modifiers", []),
            },
            "project_b_instance_counts": {
                "ProjectileHead": len(head_instances_b),
                "ProjectileBottom": len(bottom_instances_b),
            },
            "project_a_bounce_curves_present": {
                "head": summary_a["curves"]["SimpleBounceCurveObject.005"] is not None,
                "bottom": summary_a["curves"]["SimpleBounceCurveObject.006"] is not None,
            },
            "project_b_bounce_curves_present": {
                "head": summary_b["curves"]["SimpleBounceCurveObject.005"] is not None,
                "bottom": summary_b["curves"]["SimpleBounceCurveObject.006"] is not None,
            },
            "project_a_location_x_keyframes": {
                "ProjectileHead": _channel_count(head_action_a, "location[0]"),
                "ProjectileBottom": _channel_count(bottom_action_a, "location[0]"),
            },
            "project_b_location_x_keyframes": {
                "ProjectileHead": _channel_count(head_action_b, "location[0]"),
                "ProjectileBottom": _channel_count(bottom_action_b, "location[0]"),
            },
            "reference_animation_location_x_keyframes": {
                "ProjectileHead": len(ref_animation["ProjectileHead_keyframes"]["location[0]"]),
                "ProjectileBottom": len(ref_animation["ProjectileBottom_keyframes"]["location[0]"]),
            },
        },
        "beat_sync": {
            "ProjectileHead": _sync_check(head_touchdowns, expected_head).__dict__,
            "ProjectileBottom": _sync_check(bottom_touchdowns, expected_bottom).__dict__,
        },
    }


def report_to_markdown(report: dict[str, Any]) -> str:
    ui = report["ui"]
    parity = report["scene_parity"]
    projectile = report["projectile_model"]
    sync = report["beat_sync"]

    lines = [
        "# MelodyViz Validation Report",
        "",
        "## UI / Sequencer",
        f"- Project A sequencer panel visible: `{ui['project_a_has_sequencer_area']}`",
        f"- Project B sequencer panel visible: `{ui['project_b_has_sequencer_area']}`",
        f"- Project A audio strips: `{len(ui['project_a_audio_strips'])}`",
        f"- Project B audio strips: `{len(ui['project_b_audio_strips'])}`",
        "",
        "## Scene Parity",
        f"- Frame range matches: `{parity['frame_range_matches']}`",
        f"- FPS matches: `{parity['fps_matches']}`",
        f"- Sync mode matches: `{parity['sync_mode_matches']}`",
        f"- NoteHead count matches reference: `{parity['noteheads']['count_matches']}` "
        f"({parity['noteheads']['scene_count']} vs {parity['noteheads']['reference_count']})",
        "",
        "## Projectile Model",
        f"- Project A uses curve modifiers: `{bool(projectile['project_a_curve_modifiers']['ProjectileHead'])}` / "
        f"`{bool(projectile['project_a_curve_modifiers']['ProjectileBottom'])}`",
        f"- Project B uses curve modifiers: `{bool(projectile['project_b_curve_modifiers']['ProjectileHead'])}` / "
        f"`{bool(projectile['project_b_curve_modifiers']['ProjectileBottom'])}`",
        f"- Project A bounce curves present: `{projectile['project_a_bounce_curves_present']}`",
        f"- Project B bounce curves present: `{projectile['project_b_bounce_curves_present']}`",
        f"- Project B projectile instance counts: `{projectile['project_b_instance_counts']}`",
        f"- ProjectileHead location X keyframes: `A={projectile['project_a_location_x_keyframes']['ProjectileHead']}` "
        f"`B={projectile['project_b_location_x_keyframes']['ProjectileHead']}`",
        f"- ProjectileBottom location X keyframes: `A={projectile['project_a_location_x_keyframes']['ProjectileBottom']}` "
        f"`B={projectile['project_b_location_x_keyframes']['ProjectileBottom']}`",
        "",
        "## Beat Sync",
    ]

    for name in ("ProjectileHead", "ProjectileBottom"):
        item = sync[name]
        lines.extend(
            [
                f"- {name}: actual touchdowns `{item['actual_touchdowns']}`, expected `{item['expected_touchdowns']}`, "
                f"matched `{item['matched_touchdowns']}`, missing `{item['missing_touchdowns']}`, "
                f"unexpected `{item['unexpected_touchdowns']}`, max delta `{item['max_abs_delta']}`, mean delta `{item['mean_abs_delta']}`, "
                f"within ±{SYNC_TOLERANCE_FRAMES} frame: `{item['within_tolerance']}`",
            ]
        )
        if item["expected_polyphonic_frames"]:
            lines.append(
                f"- {name} expected polyphonic frames: `{item['expected_polyphonic_frames']}`; "
                f"actual polyphonic frames: `{item['actual_polyphonic_frames']}`"
            )
        if item["missing_frame_counts"]:
            lines.append(f"- {name} missing frame counts: `{item['missing_frame_counts']}`")
        if item["unexpected_frame_counts"]:
            lines.append(f"- {name} unexpected frame counts: `{item['unexpected_frame_counts']}`")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate MelodyViz Project A/B parity.")
    parser.add_argument("--midi", default=DEFAULT_MIDI, help="Path to MIDI file used for timing checks.")
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS, help="Frames per second for timing checks.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()

    summary_a = _load_remote_summary(project_a)
    summary_b = _load_remote_summary(project_b)
    report = build_report(summary_a, summary_b, midi_path=args.midi, fps=args.fps)

    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(report_to_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
