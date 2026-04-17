"""V3 Pipeline: Automated Music Visualization from MIDI to Blender Animation.

Usage:
    python -m melody_viz.v3.pipeline --midi assets/midi/TheDawn.mid --wav /path/to/TheDawn.wav

Architecture:
    MIDI file -> note timing + pitch extraction
    SVG files -> Blender import (NoteHeads, NoteSymbles, NoteLines)
    Note positions + timing -> bounce curves + keyframes
    Materials + lighting + camera -> complete scene
"""

import json
import logging
import subprocess
import sys
import time
import wave
from collections import defaultdict
from pathlib import Path

from .blender_conn import BlenderConnection
from .midi_analyzer import analyze_midi
from . import scene_scripts as S

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("V3Pipeline")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ASSETS_DIR = BASE_DIR / "assets"
SVG_DIR = ASSETS_DIR / "svg"
MIDI_DIR = ASSETS_DIR / "midi"
REF_DIR = ASSETS_DIR / "reference_data"

DEFAULT_WAV = "/Users/diwang/Documents/MIDI/TheDawn.wav"
DEFAULT_MIDI = str(MIDI_DIR / "TheDawn.mid")
DEFAULT_FPS = 60
AUDIO_FRAME_OFFSET = -83
X_CLUSTER_TOLERANCE = 0.02
MAX_PROJECTILES_PER_STAFF = 4
CURVE_APPROACH_FRAMES = 30
CURVE_EXIT_FRAMES = 45
BALL_ENTRY_OFFSET_X = 1.0
TREBLE_Y_RANGE = (1.18, 1.48)
BASS_Y_RANGE = (0.72, 0.98)
NOTEHEAD_RADIUS = 0.055
NOTEHEAD_SCALE_X = 1.28
NOTEHEAD_SCALE_Y = 0.84
NOTEHEAD_ROTATION = -0.42
LAYOUT_X_START = 2.55
LAYOUT_X_STEP = 0.18


class V3Pipeline:
    """Orchestrates the full music visualization build."""

    def __init__(
        self,
        blender: BlenderConnection,
        midi_path: str = DEFAULT_MIDI,
        wav_path: str = DEFAULT_WAV,
        fps: int = DEFAULT_FPS,
        noteheads_svg: str = None,
        rest_svg: str = None,
        animation_mode: str = "hybrid",
    ):
        self.blender = blender
        self.midi_path = midi_path
        self.wav_path = wav_path
        self.fps = fps
        self.noteheads_svg = noteheads_svg or str(SVG_DIR / "TheDawn_NoteHeads.svg")
        self.rest_svg = rest_svg or str(SVG_DIR / "TheDawn_Rest.svg")
        self.animation_mode = animation_mode
        self.audio_duration_sec = self._read_audio_duration(self.wav_path)
        self.midi_analysis = analyze_midi(self.midi_path, max_sec=self.audio_duration_sec)
        self.frame_end = max(
            1900,
            int(
                AUDIO_FRAME_OFFSET
                + max(self.midi_analysis.total_duration_sec, self.audio_duration_sec or 0.0) * self.fps
                + CURVE_EXIT_FRAMES
                + 120
            ),
        )
        self.log_entries = []

    @staticmethod
    def _read_audio_duration(wav_path: str) -> float | None:
        path = Path(wav_path)
        if not path.exists() or path.suffix.lower() != ".wav":
            return None
        try:
            with wave.open(str(path), "rb") as handle:
                frame_count = handle.getnframes()
                frame_rate = handle.getframerate()
                if frame_rate <= 0:
                    return None
                return frame_count / float(frame_rate)
        except Exception:
            try:
                result = subprocess.run(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "default=nk=1:nw=1",
                        str(path),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                return float(result.stdout.strip())
            except Exception:
                return None

    def _exec(self, code: str, label: str = "") -> str:
        """Execute code on the Blender instance and log the result."""
        logger.info(f"[EXEC] {label}...")
        t0 = time.time()
        result = self.blender.execute_and_print(code)
        elapsed = time.time() - t0
        logger.info(f"[DONE] {label} ({elapsed:.1f}s): {result[:200]}")
        self.log_entries.append({"step": label, "elapsed": round(elapsed, 2), "output": result})
        return result

    def step_01_clear(self):
        """Clear the Blender scene for a fresh start."""
        self._exec(S.script_clear_scene(), "01_clear_scene")

    def step_02_render_settings(self):
        """Set up render engine, resolution, frame range, FPS."""
        self._exec(S.script_setup_render(frame_end=self.frame_end, fps=self.fps), "02_render_settings")

    def step_03_import_svgs(self):
        """Import NoteHeads and Rest SVGs into Blender with correct scaling."""
        if self.animation_mode == "ball_only":
            layout = self._build_dynamic_layout_spec()
            self._exec(S.script_create_dynamic_score_layout(layout), "03_dynamic_layout")
            return
        self._exec(S.script_import_noteheads_svg(self.noteheads_svg), "03a_import_noteheads")
        self._exec(S.script_import_rest_svg(self.rest_svg), "03b_import_rest")

    def step_04_materials(self):
        """Create and assign all materials."""
        self._exec(S.script_create_materials(), "04a_create_materials")
        self._exec(S.script_assign_materials(), "04b_assign_materials")

    def step_05_scene_objects(self):
        """Create Camera, Plane, Lights, CameraController."""
        self._exec(S.script_create_scene_objects(), "05_scene_objects")

    def step_06_projectiles(self):
        """Create ProjectileHead, ProjectileBottom, Taper."""
        self._exec(S.script_create_projectiles(), "06_projectiles")

    def step_07_read_positions(self) -> list:
        """Read note head positions from the imported SVG curves."""
        output = self._exec(S.script_get_notehead_positions(), "07_read_positions")
        data = json.loads(output)
        if "error" in data:
            raise RuntimeError(f"Failed to read positions: {data['error']}")
        logger.info(f"Read {data['count']} note head positions")
        return data["noteheads"]

    @staticmethod
    def _cluster_noteheads_by_staff(positions: list[dict]) -> dict[str, list[dict]]:
        """Group noteheads into treble/bass columns keyed by near-identical X positions."""
        y_values = [p["y"] for p in positions]
        y_mid = (min(y_values) + max(y_values)) / 2
        grouped: dict[str, list[dict]] = {"treble": [], "bass": []}

        for staff_name, staff_positions in {
            "treble": [p for p in positions if p["y"] >= y_mid],
            "bass": [p for p in positions if p["y"] < y_mid],
        }.items():
            staff_positions = sorted(staff_positions, key=lambda p: (p["x"], -p["y"]))
            columns: list[dict] = []
            current: list[dict] = []
            for pos in staff_positions:
                if not current or abs(pos["x"] - current[-1]["x"]) <= X_CLUSTER_TOLERANCE:
                    current.append(pos)
                    continue
                columns.append(
                    {
                        "x": round(sum(item["x"] for item in current) / len(current), 4),
                        "ys": sorted((round(item["y"], 4) for item in current), reverse=True),
                    }
                )
                current = [pos]
            if current:
                columns.append(
                    {
                        "x": round(sum(item["x"] for item in current) / len(current), 4),
                        "ys": sorted((round(item["y"], 4) for item in current), reverse=True),
                    }
                )
            grouped[staff_name] = columns

        return grouped

    def _group_midi_events(self) -> dict[str, list[dict]]:
        """Group MIDI notes into frame-accurate events for treble and bass staffs."""
        midi = self.midi_analysis
        logger.info(
            "MIDI: %.1f BPM, %s notes, %.1fs%s",
            midi.tempo_bpm,
            len(midi.notes),
            midi.total_duration_sec,
            f" (audio cap {self.audio_duration_sec:.1f}s)" if self.audio_duration_sec else "",
        )

        grouped_events: dict[str, list[dict]] = {"treble": [], "bass": []}
        for staff_name, track_id in (("treble", 0), ("bass", 1)):
            events_map: dict[int, list] = defaultdict(list)
            for note in sorted(
                (n for n in midi.notes if n.track == track_id),
                key=lambda n: (n.start_sec, -n.midi_note),
            ):
                frame = max(1, int(AUDIO_FRAME_OFFSET + note.start_sec * self.fps))
                events_map[frame].append(note)

            for frame in sorted(events_map):
                notes = sorted(events_map[frame], key=lambda n: n.midi_note, reverse=True)
                grouped_events[staff_name].append(
                    {
                        "frame": frame,
                        "notes": notes,
                        "count": len(notes),
                    }
                )

        return grouped_events

    def _build_dynamic_layout_spec(self) -> dict:
        """Create a procedural score layout driven directly by MIDI events."""
        grouped_events = self._group_midi_events()
        noteheads: list[dict] = []
        x_end = LAYOUT_X_START
        staff_lines = []

        for staff_name, y_range in (("treble", TREBLE_Y_RANGE), ("bass", BASS_Y_RANGE)):
            events = grouped_events[staff_name]
            if not events:
                continue

            midi_values = [note.midi_note for event in events for note in event["notes"]]
            min_note = min(midi_values)
            max_note = max(midi_values)
            note_span = max(1, max_note - min_note)
            low_y, high_y = y_range

            def map_note(note_value: int) -> float:
                normalized = (note_value - min_note) / note_span
                return round(low_y + normalized * (high_y - low_y), 4)

            line_gap = round((high_y - low_y) / 4, 4)
            staff_line_ys = [round(low_y + idx * line_gap, 4) for idx in range(5)]
            staff_lines.append(
                {
                    "staff": staff_name,
                    "ys": staff_line_ys,
                    "x_start": round(LAYOUT_X_START - 1.4, 4),
                    "x_end": round(LAYOUT_X_START + max(1, len(events) - 1) * LAYOUT_X_STEP + 1.8, 4),
                }
            )

            for idx, event in enumerate(events):
                x = round(LAYOUT_X_START + idx * LAYOUT_X_STEP, 4)
                x_end = max(x_end, x)
                notes = sorted(event["notes"], key=lambda n: n.midi_note, reverse=True)
                for lane_idx, note in enumerate(notes[:MAX_PROJECTILES_PER_STAFF]):
                    noteheads.append(
                        {
                            "name": f"{staff_name}_NH_{idx}_{lane_idx}",
                            "x": x,
                            "y": map_note(note.midi_note),
                            "radius": NOTEHEAD_RADIUS,
                            "scale_x": NOTEHEAD_SCALE_X,
                            "scale_y": NOTEHEAD_SCALE_Y,
                            "rotation": NOTEHEAD_ROTATION,
                        }
                    )

        return {
            "x_start": round(LAYOUT_X_START - 1.4, 4),
            "x_end": round(x_end + 1.8, 4),
            "staff_lines": staff_lines,
            "noteheads": noteheads,
        }

    @staticmethod
    def _build_lane_curve_points(events: list[dict]) -> list[dict]:
        """Create a smooth bounce curve spec from ordered touchdown events."""
        if not events:
            return []

        points: list[dict] = []
        first = events[0]
        first_x = first["x"]
        first_y = first["y"]
        points.extend(
            [
                {"co": [round(first_x - 2.2, 4), round(first_y, 4), 0.5], "handle_type": "AUTO"},
                {"co": [round(first_x - 1.0, 4), round(first_y, 4), 0.5], "handle_type": "AUTO"},
                {"co": [round(first_x - 0.3, 4), round(first_y, 4), 0.3], "handle_type": "AUTO"},
                {"co": [round(first_x, 4), round(first_y, 4), 0.0], "handle_type": "VECTOR"},
            ]
        )

        for idx in range(len(events) - 1):
            current = events[idx]
            nxt = events[idx + 1]
            dist = max(0.08, nxt["x"] - current["x"])
            crest_x = round((current["x"] + nxt["x"]) / 2, 4)
            crest_y = round((current["y"] + nxt["y"]) / 2, 4)
            crest_z = round(min(0.5, max(0.06, dist * 0.32)), 4)
            points.append({"co": [crest_x, crest_y, crest_z], "handle_type": "AUTO"})
            points.append(
                {
                    "co": [round(nxt["x"], 4), round(nxt["y"], 4), 0.0],
                    "handle_type": "VECTOR",
                }
            )

        last = events[-1]
        points.extend(
            [
                {"co": [round(last["x"] + 0.4, 4), round(last["y"], 4), 0.3], "handle_type": "AUTO"},
                {"co": [round(last["x"] + 1.3, 4), round(last["y"], 4), 0.3], "handle_type": "AUTO"},
            ]
        )
        return points

    @staticmethod
    def _event_positions(events: list[dict], columns: list[dict]) -> list[dict]:
        """Map grouped MIDI events onto grouped notehead columns."""
        event_count = min(len(events), len(columns))
        mapped: list[dict] = []
        for idx in range(event_count):
            column = columns[idx]
            event = events[idx]
            lane_count = min(len(column["ys"]), event["count"], MAX_PROJECTILES_PER_STAFF)
            mapped.append(
                {
                    "frame": event["frame"],
                    "x": column["x"],
                    "ys": column["ys"][:lane_count],
                    "count": lane_count,
                    "midi_notes": [note.midi_note for note in event["notes"][:lane_count]],
                }
            )
        return mapped

    @staticmethod
    def _build_lane_ball_keyframes(events: list[dict]) -> list[dict]:
        """Create direct ball keyframes for review and precise visual beat checking."""
        if not events:
            return []

        keyframes = [
            {
                "frame": max(1, events[0]["frame"] - CURVE_APPROACH_FRAMES),
                "x": round(events[0]["x"] - 1.0, 4),
                "y": round(events[0]["y"], 4),
                "z": 0.5,
                "scale": 0.22,
            }
        ]

        for idx, event in enumerate(events):
            keyframes.append(
                {
                    "frame": event["frame"],
                    "x": round(event["x"], 4),
                    "y": round(event["y"], 4),
                    "z": 0.0,
                    "scale": 0.24,
                }
            )
            if idx < len(events) - 1:
                nxt = events[idx + 1]
                mid_frame = max(event["frame"] + 1, (event["frame"] + nxt["frame"]) // 2)
                crest_z = round(min(0.5, max(0.08, (nxt["x"] - event["x"]) * 0.32)), 4)
                keyframes.append(
                    {
                        "frame": mid_frame,
                        "x": round((event["x"] + nxt["x"]) / 2, 4),
                        "y": round((event["y"] + nxt["y"]) / 2, 4),
                        "z": crest_z,
                        "scale": 0.2,
                    }
                )

        keyframes.append(
            {
                "frame": min(1900, events[-1]["frame"] + CURVE_EXIT_FRAMES),
                "x": round(events[-1]["x"] + 0.9, 4),
                "y": round(events[-1]["y"], 4),
                "z": 0.3,
                "scale": 0.18,
            }
        )
        return keyframes

    @staticmethod
    def _distribute_evenly(total: int, groups: int) -> list[int]:
        base = total // groups
        remainder = total % groups
        return [base + (1 if idx < remainder else 0) for idx in range(groups)]

    @staticmethod
    def _append_or_replace_keyframe(track: dict, frame: int, x: float, y: float, z: float, scale: float):
        keyframes = track["keyframes"]
        payload = {
            "frame": int(frame),
            "x": round(x, 4),
            "y": round(y, 4),
            "z": round(z, 4),
            "scale": round(scale, 4),
        }
        if keyframes and keyframes[-1]["frame"] == payload["frame"]:
            keyframes[-1] = payload
        else:
            keyframes.append(payload)

    def _append_ball_segment(
        self,
        track: dict,
        start_frame: int,
        end_frame: int,
        start_x: float,
        end_x: float,
        start_y: float,
        end_y: float,
    ):
        self._append_or_replace_keyframe(track, start_frame, start_x, start_y, 0.0, 0.24)
        if end_frame > start_frame:
            mid_frame = max(start_frame + 1, (start_frame + end_frame) // 2)
            crest_z = round(min(0.5, max(0.08, (end_x - start_x) * 0.32)), 4)
            self._append_or_replace_keyframe(
                track,
                mid_frame,
                (start_x + end_x) / 2,
                (start_y + end_y) / 2,
                crest_z,
                0.2,
            )
        self._append_or_replace_keyframe(track, end_frame, end_x, end_y, 0.0, 0.24)

    def _build_review_balls_for_staff(
        self,
        staff_name: str,
        mapped_events: list[dict],
        base_name: str,
    ) -> list[dict]:
        """Build event-driven review balls where split/merge happens on note contact frames."""
        if not mapped_events:
            return []

        tracks: list[dict] = []
        track_counter = 0

        first_event = mapped_events[0]
        active_tracks: list[dict] = []
        for lane_idx in range(first_event["count"]):
            name = base_name if lane_idx == 0 else f"{base_name}_P{lane_idx}"
            track = {
                "name": name,
                "staff": staff_name,
                "spawn_frame": max(1, first_event["frame"] - CURVE_APPROACH_FRAMES),
                "despawn_frame": min(self.frame_end, first_event["frame"] + CURVE_EXIT_FRAMES),
                "keyframes": [],
            }
            self._append_or_replace_keyframe(
                track,
                track["spawn_frame"],
                first_event["x"] - BALL_ENTRY_OFFSET_X,
                first_event["ys"][lane_idx],
                0.5,
                0.22,
            )
            self._append_or_replace_keyframe(
                track,
                first_event["frame"],
                first_event["x"],
                first_event["ys"][lane_idx],
                0.0,
                0.24,
            )
            tracks.append(track)
            active_tracks.append(track)
            track_counter += 1

        for event_idx in range(len(mapped_events) - 1):
            current_event = mapped_events[event_idx]
            next_event = mapped_events[event_idx + 1]
            current_count = len(active_tracks)
            next_count = next_event["count"]

            if next_count >= current_count:
                split_counts = self._distribute_evenly(next_count, current_count)
                outgoing_tracks: list[dict] = []
                target_idx = 0
                for source_idx, source_track in enumerate(active_tracks):
                    source_y = current_event["ys"][min(source_idx, current_event["count"] - 1)]
                    for rep in range(split_counts[source_idx]):
                        if rep == 0:
                            track = source_track
                        else:
                            name = f"{base_name}_P{track_counter}"
                            track_counter += 1
                            track = {
                                "name": name,
                                "staff": staff_name,
                                "spawn_frame": current_event["frame"],
                                "despawn_frame": min(self.frame_end, next_event["frame"] + CURVE_EXIT_FRAMES),
                                "keyframes": [],
                            }
                            self._append_or_replace_keyframe(
                                track,
                                current_event["frame"],
                                current_event["x"],
                                source_y,
                                0.0,
                                0.24,
                            )
                            tracks.append(track)

                        target_y = next_event["ys"][target_idx]
                        self._append_ball_segment(
                            track,
                            current_event["frame"],
                            next_event["frame"],
                            current_event["x"],
                            next_event["x"],
                            source_y,
                            target_y,
                        )
                        track["despawn_frame"] = min(self.frame_end, next_event["frame"] + CURVE_EXIT_FRAMES)
                        outgoing_tracks.append(track)
                        target_idx += 1

                active_tracks = outgoing_tracks
            else:
                merge_group_sizes = self._distribute_evenly(current_count, next_count)
                next_tracks: list[dict] = []
                idx = 0
                for target_idx, group_size in enumerate(merge_group_sizes):
                    group = active_tracks[idx : idx + group_size]
                    idx += group_size
                    target_y = next_event["ys"][target_idx]
                    for group_idx, track in enumerate(group):
                        source_y = current_event["ys"][min(idx - group_size + group_idx, current_event["count"] - 1)]
                        self._append_ball_segment(
                            track,
                            current_event["frame"],
                            next_event["frame"],
                            current_event["x"],
                            next_event["x"],
                            source_y,
                            target_y,
                        )
                        if group_idx > 0:
                            self._append_or_replace_keyframe(
                                track,
                                next_event["frame"] + 1,
                                next_event["x"],
                                target_y,
                                0.0,
                                0.0001,
                            )
                            track["despawn_frame"] = next_event["frame"] + 1
                        else:
                            track["despawn_frame"] = min(self.frame_end, next_event["frame"] + CURVE_EXIT_FRAMES)
                    next_tracks.append(group[0])

                active_tracks = next_tracks

        last_event = mapped_events[-1]
        for lane_idx, track in enumerate(active_tracks):
            last_y = last_event["ys"][min(lane_idx, last_event["count"] - 1)]
            self._append_or_replace_keyframe(
                track,
                min(self.frame_end, last_event["frame"] + CURVE_EXIT_FRAMES),
                last_event["x"] + 0.9,
                last_y,
                0.3,
                0.18,
            )
            track["despawn_frame"] = min(self.frame_end, last_event["frame"] + CURVE_EXIT_FRAMES)

        for track in tracks:
            track["keyframes"].sort(key=lambda item: item["frame"])
        return tracks

    def _build_projectile_specs(self, positions: list[dict]) -> dict:
        """Build per-staff, per-lane projectile specs from MIDI timing and notehead layout."""
        grouped_columns = self._cluster_noteheads_by_staff(positions)
        midi_events = self._group_midi_events()

        projectile_specs = {"projectiles": [], "review_balls": []}
        for staff_name, base_name, curve_name in (
            ("treble", "ProjectileHead", "SimpleBounceCurveObject.005"),
            ("bass", "ProjectileBottom", "SimpleBounceCurveObject.006"),
        ):
            ball_base_name = "BallHead" if staff_name == "treble" else "BallBottom"
            mapped_events = self._event_positions(midi_events[staff_name], grouped_columns[staff_name])
            if not mapped_events:
                continue

            projectile_specs["review_balls"].extend(
                self._build_review_balls_for_staff(staff_name, mapped_events, ball_base_name)
            )

            if self.animation_mode == "ball_only":
                logger.info(
                    "%s: %s MIDI event groups mapped to %s note columns, ball-only mode active",
                    staff_name,
                    len(mapped_events),
                    len(grouped_columns[staff_name]),
                )
                continue

            max_lanes = min(max(event["count"] for event in mapped_events), MAX_PROJECTILES_PER_STAFF)
            for lane_idx in range(max_lanes):
                lane_events = []
                for event in mapped_events:
                    if lane_idx < event["count"]:
                        lane_events.append(
                            {
                                "frame": event["frame"],
                                "x": event["x"],
                                "y": event["ys"][lane_idx],
                            }
                        )
                if not lane_events:
                    continue

                obj_name = base_name if lane_idx == 0 else f"{base_name}_P{lane_idx}"
                lane_curve_name = curve_name if lane_idx == 0 else f"{curve_name}_P{lane_idx}"
                motion_frames = [
                    {
                        "frame": max(1, lane_events[0]["frame"] - CURVE_APPROACH_FRAMES),
                        "x": round(lane_events[0]["x"] - 1.0, 4),
                    }
                ]
                motion_frames.extend(
                    {"frame": event["frame"], "x": round(event["x"], 4)} for event in lane_events
                )
                motion_frames.append(
                    {
                        "frame": min(self.frame_end, lane_events[-1]["frame"] + CURVE_EXIT_FRAMES),
                        "x": round(lane_events[-1]["x"] + 0.9, 4),
                    }
                )

                projectile_specs["projectiles"].append(
                    {
                        "staff": staff_name,
                        "lane": lane_idx,
                        "object_name": obj_name,
                        "base_object": base_name,
                        "curve_name": lane_curve_name,
                        "curve_points": self._build_lane_curve_points(lane_events),
                        "motion_frames": motion_frames,
                        "spawn_frame": max(1, lane_events[0]["frame"] - CURVE_APPROACH_FRAMES),
                        "despawn_frame": min(self.frame_end, lane_events[-1]["frame"] + CURVE_EXIT_FRAMES),
                        "touchdown_frames": [event["frame"] for event in lane_events],
                    }
                )

            logger.info(
                "%s: %s MIDI event groups mapped to %s note columns, max lanes=%s",
                staff_name,
                len(mapped_events),
                len(grouped_columns[staff_name]),
                max_lanes,
            )

        return projectile_specs

    def step_08_bounce_and_animate(self, positions: list):
        """Generate curve-driven projectile animation specs from MIDI timing and notehead layout."""
        projectile_specs = self._build_projectile_specs(positions)
        logger.info(
            "Animation specs built: %s projectile objects, %s review balls",
            len(projectile_specs["projectiles"]),
            len(projectile_specs["review_balls"]),
        )
        self._exec(S.script_build_projectile_system(projectile_specs), "08_bounce_and_animate")

    def step_10_camera(self, positions: list):
        """Animate camera to follow the score progression."""
        all_x = sorted(set(p["x"] for p in positions))
        x_min, x_max = all_x[0], all_x[-1]
        total_frames = self.frame_end

        camera_kf = []
        num_kf = 12
        for i in range(num_kf):
            frac = i / (num_kf - 1)
            frame = int(1 + frac * (total_frames - 1))
            x = x_min + frac * (x_max - x_min)
            camera_kf.append({"frame": frame, "x": round(x, 3), "y": 0, "z": 0.641})

        self._exec(S.script_animate_camera(camera_kf), "10_camera")

    def step_11_audio(self):
        """Import the audio file into Blender's Sequencer."""
        self._exec(S.script_import_audio(self.wav_path), "11_audio")

    def step_12_review_layout(self):
        """Expose the sequencer waveform view for manual timing review."""
        self._exec(S.script_setup_review_layout(), "12_review_layout")

    def run_all(self):
        """Execute the complete pipeline."""
        logger.info("=" * 60)
        logger.info("V3 Pipeline: Starting full build")
        logger.info("=" * 60)

        self.step_01_clear()
        self.step_02_render_settings()
        self.step_03_import_svgs()
        self._exec(S.script_fix_curve_settings(), "03c_fix_curves")
        self.step_04_materials()
        self.step_05_scene_objects()
        if self.animation_mode != "ball_only":
            self.step_06_projectiles()
        self._exec(S.script_setup_world(), "06b_world")
        self._exec(S.script_setup_compositor_bloom(), "06c_bloom")
        positions = self.step_07_read_positions()
        x_values = [p["x"] for p in positions]
        self._exec(S.script_fit_scene_span(min(x_values), max(x_values)), "07b_fit_scene_span")
        self.step_08_bounce_and_animate(positions)
        self.step_10_camera(positions)
        self.step_11_audio()
        self.step_12_review_layout()

        logger.info("=" * 60)
        logger.info("V3 Pipeline: BUILD COMPLETE")
        logger.info("=" * 60)

        self._save_log()
        return positions

    def _save_log(self):
        log_path = BASE_DIR / "docs" / "v3_build_log.json"
        with open(log_path, "w") as f:
            json.dump(self.log_entries, f, indent=2)
        logger.info(f"Build log saved to {log_path}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="MelodyViz V3 Pipeline")
    parser.add_argument("--midi", default=DEFAULT_MIDI, help="Path to MIDI file")
    parser.add_argument("--wav", default=DEFAULT_WAV, help="Path to WAV audio file")
    parser.add_argument("--port", type=int, default=9877, help="Blender MCP port")
    parser.add_argument("--fps", type=int, default=60, help="Frame rate")
    parser.add_argument(
        "--mode",
        choices=("hybrid", "ball_only"),
        default="hybrid",
        help="Animation build mode",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=0,
        help="Run only a specific step (0=all)",
    )
    args = parser.parse_args()

    blender = BlenderConnection(port=args.port, label="ProjectB")
    if not blender.ping():
        logger.error(f"Cannot connect to Blender on port {args.port}")
        sys.exit(1)

    pipeline = V3Pipeline(
        blender=blender,
        midi_path=args.midi,
        wav_path=args.wav,
        fps=args.fps,
        animation_mode=args.mode,
    )
    pipeline.run_all()


if __name__ == "__main__":
    main()
