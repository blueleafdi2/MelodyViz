"""Convert ParsedMusic into animation keyframe data for Blender.

This module implements the core ball-splitting/merging logic and
trajectory computation described in the PRD.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, asdict, field
from typing import Dict, List, Optional, Tuple

from .midi_parser import NoteEvent, ParsedMusic
from .utils import (
    pitch_to_z,
    velocity_to_emission,
    velocity_to_radius,
    time_to_x,
    parabolic_z,
    STAFF_LINE_GAP,
)


# ---------------------------------------------------------------------------
# Output data structures
# ---------------------------------------------------------------------------

@dataclass
class Keyframe:
    frame: int
    x: float
    y: float
    z: float
    scale: float
    emission: float
    state: str  # 'entry','active','idle','split','merge','exit'


@dataclass
class BallTrack:
    """Complete animation track for one ball."""
    ball_id: str
    staff: str
    color: str  # 'treble' or 'bass'
    keyframes: List[Keyframe] = field(default_factory=list)


@dataclass
class NoteMarker:
    """A note to be rendered on the staff."""
    pitch: int
    staff: str
    x: float
    z: float
    duration_frames: int
    velocity: int


@dataclass
class AnimationData:
    """Complete data needed to build the Blender scene."""
    fps: int
    total_frames: int
    duration: float
    bpm: float
    time_signature: List[int]
    x_speed: float
    ball_tracks: List[BallTrack]
    note_markers: List[NoteMarker]
    staff_length: float
    treble_y: float
    bass_y: float

    def to_dict(self) -> dict:
        return {
            "fps": self.fps,
            "total_frames": self.total_frames,
            "duration": self.duration,
            "bpm": self.bpm,
            "time_signature": self.time_signature,
            "x_speed": self.x_speed,
            "ball_tracks": [
                {"ball_id": t.ball_id, "staff": t.staff, "color": t.color,
                 "keyframes": [asdict(k) for k in t.keyframes]}
                for t in self.ball_tracks
            ],
            "note_markers": [asdict(m) for m in self.note_markers],
            "staff_length": self.staff_length,
            "treble_y": self.treble_y,
            "bass_y": self.bass_y,
        }

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
        print(f"[MelodyViz] Animation data saved: {path}")


# ---------------------------------------------------------------------------
# BeatSlice: group simultaneous notes
# ---------------------------------------------------------------------------

@dataclass
class _BeatSlice:
    time: float
    treble: List[NoteEvent]
    bass: List[NoteEvent]


def _group_into_slices(
    notes: List[NoteEvent], tolerance: float = 0.03
) -> List[_BeatSlice]:
    """Group notes that start within *tolerance* seconds into slices."""
    if not notes:
        return []

    sorted_notes = sorted(notes, key=lambda n: n.start_time)
    slices: List[_BeatSlice] = []
    current_time = sorted_notes[0].start_time
    current_treble: List[NoteEvent] = []
    current_bass: List[NoteEvent] = []

    for note in sorted_notes:
        if note.start_time - current_time > tolerance:
            if current_treble or current_bass:
                slices.append(_BeatSlice(
                    time=current_time,
                    treble=sorted(current_treble, key=lambda n: n.pitch, reverse=True),
                    bass=sorted(current_bass, key=lambda n: n.pitch, reverse=True),
                ))
            current_time = note.start_time
            current_treble = []
            current_bass = []

        if note.staff == "treble":
            current_treble.append(note)
        else:
            current_bass.append(note)

    if current_treble or current_bass:
        slices.append(_BeatSlice(
            time=current_time,
            treble=sorted(current_treble, key=lambda n: n.pitch, reverse=True),
            bass=sorted(current_bass, key=lambda n: n.pitch, reverse=True),
        ))

    return slices


# ---------------------------------------------------------------------------
# Core planner
# ---------------------------------------------------------------------------

_TREBLE_Y = 0.0
_BASS_Y = -6.0
_IDLE_Z = 5.0
_ENTRY_BEATS = 2.0  # seconds before first note for entry animation
_EXIT_BEATS = 2.0


def plan_animation(
    music: ParsedMusic,
    fps: int = 24,
    x_speed: float = 4.0,
) -> AnimationData:
    """Plan the full animation from parsed music data.

    Returns an AnimationData object ready to be consumed by the Blender builder.
    """
    slices = _group_into_slices(music.notes)
    if not slices:
        raise ValueError("No notes found in music data")

    bpm = music.estimated_bpm
    beat_duration = 60.0 / bpm

    first_time = slices[0].time
    last_time = max(n.end_time for n in music.notes)
    entry_start = max(0, first_time - _ENTRY_BEATS)
    exit_end = last_time + _EXIT_BEATS
    total_duration = exit_end - entry_start
    total_frames = int(total_duration * fps) + 1
    staff_length = total_duration * x_speed + 10

    note_markers: List[NoteMarker] = []
    for note in music.notes:
        z = pitch_to_z(note.pitch, note.staff)
        note_markers.append(NoteMarker(
            pitch=note.pitch,
            staff=note.staff,
            x=time_to_x(note.start_time - entry_start, x_speed),
            z=z,
            duration_frames=max(1, int(note.duration * fps)),
            velocity=note.velocity,
        ))

    treble_tracks = _plan_staff_balls(
        slices, "treble", fps, x_speed, entry_start, exit_end, bpm
    )
    bass_tracks = _plan_staff_balls(
        slices, "bass", fps, x_speed, entry_start, exit_end, bpm
    )

    return AnimationData(
        fps=fps,
        total_frames=total_frames,
        duration=total_duration,
        bpm=bpm,
        time_signature=list(music.time_signature),
        x_speed=x_speed,
        ball_tracks=treble_tracks + bass_tracks,
        note_markers=note_markers,
        staff_length=staff_length,
        treble_y=_TREBLE_Y,
        bass_y=_BASS_Y,
    )


def _plan_staff_balls(
    slices: List[_BeatSlice],
    staff: str,
    fps: int,
    x_speed: float,
    start_time: float,
    end_time: float,
    bpm: float,
) -> List[BallTrack]:
    """Plan ball tracks for one staff (treble or bass)."""
    color = staff
    staff_y = _TREBLE_Y if staff == "treble" else _BASS_Y

    relevant_slices = []
    for s in slices:
        notes = s.treble if staff == "treble" else s.bass
        if notes:
            relevant_slices.append((s.time, notes))

    if not relevant_slices:
        track = BallTrack(ball_id=f"{staff}_0", staff=staff, color=color)
        _add_idle_through(track, start_time, end_time, fps, x_speed, start_time)
        return [track]

    max_simultaneous = max(len(ns) for _, ns in relevant_slices)
    max_simultaneous = min(max_simultaneous, 4)  # cap at 4

    tracks: List[BallTrack] = []
    for i in range(max_simultaneous):
        tracks.append(BallTrack(
            ball_id=f"{staff}_{i}", staff=staff, color=color
        ))

    first_note_time = relevant_slices[0][0]

    for track in tracks:
        _add_entry(track, start_time, first_note_time, fps, x_speed, start_time)

    prev_slice_time = first_note_time
    prev_notes: List[NoteEvent] = []

    for slice_time, notes in relevant_slices:
        n_needed = len(notes)
        n_needed = min(n_needed, max_simultaneous)

        for i in range(max_simultaneous):
            track = tracks[i]
            x_at = time_to_x(slice_time - start_time, x_speed)

            if i < n_needed:
                note = notes[i]
                z_target = pitch_to_z(note.pitch, staff)
                em = velocity_to_emission(note.velocity)
                radius = velocity_to_radius(note.velocity)

                if prev_notes and prev_slice_time < slice_time:
                    z_prev = _get_prev_z(i, prev_notes, staff)
                    _add_arc(
                        track, prev_slice_time, slice_time,
                        z_prev, z_target, fps, x_speed, start_time
                    )

                frame = int((slice_time - start_time) * fps)
                track.keyframes.append(Keyframe(
                    frame=frame, x=x_at, y=staff_y,
                    z=z_target, scale=radius / 0.35,
                    emission=em,
                    state="active",
                ))
            else:
                if prev_slice_time < slice_time:
                    _add_idle_segment(
                        track, prev_slice_time, slice_time,
                        fps, x_speed, start_time
                    )

        prev_slice_time = slice_time
        prev_notes = notes

    last_note_time = relevant_slices[-1][0]
    for track in tracks:
        _add_exit(track, last_note_time, end_time, fps, x_speed, start_time)

    active_tracks = [t for t in tracks if t.keyframes]
    return active_tracks if active_tracks else tracks[:1]


def _get_prev_z(idx: int, prev_notes: List[NoteEvent], staff: str) -> float:
    if idx < len(prev_notes):
        return pitch_to_z(prev_notes[idx].pitch, staff)
    return _IDLE_Z


def _add_entry(
    track: BallTrack, start: float, first_note: float,
    fps: int, x_speed: float, time_offset: float
) -> None:
    entry_time = max(start, first_note - 1.5)
    f0 = int((entry_time - time_offset) * fps)
    f1 = int((first_note - time_offset) * fps) - 2
    if f1 <= f0:
        return
    x0 = time_to_x(entry_time - time_offset, x_speed)
    x1 = time_to_x(first_note - time_offset, x_speed)
    staff_y = _TREBLE_Y if track.staff == "treble" else _BASS_Y

    track.keyframes.append(Keyframe(
        frame=f0, x=x0, y=staff_y, z=_IDLE_Z,
        scale=0.01, emission=0.0, state="entry",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=x1, y=staff_y, z=_IDLE_Z,
        scale=1.0, emission=5.0, state="entry",
    ))


def _add_exit(
    track: BallTrack, last_note: float, end: float,
    fps: int, x_speed: float, time_offset: float
) -> None:
    exit_start = last_note + 0.5
    exit_end = min(end, last_note + 2.0)
    f0 = int((exit_start - time_offset) * fps)
    f1 = int((exit_end - time_offset) * fps)
    if f1 <= f0:
        return
    x0 = time_to_x(exit_start - time_offset, x_speed)
    x1 = time_to_x(exit_end - time_offset, x_speed)
    staff_y = _TREBLE_Y if track.staff == "treble" else _BASS_Y

    track.keyframes.append(Keyframe(
        frame=f0, x=x0, y=staff_y, z=_IDLE_Z,
        scale=1.0, emission=5.0, state="exit",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=x1, y=staff_y, z=_IDLE_Z,
        scale=0.01, emission=0.0, state="exit",
    ))


def _add_arc(
    track: BallTrack, t_start: float, t_end: float,
    z_start: float, z_end: float,
    fps: int, x_speed: float, time_offset: float,
    steps: int = 6,
) -> None:
    """Insert intermediate keyframes for a parabolic arc between two notes."""
    staff_y = _TREBLE_Y if track.staff == "treble" else _BASS_Y
    apex = max(z_start, z_end) + 2.0

    for i in range(1, steps):
        frac = i / steps
        t = t_start + (t_end - t_start) * frac
        frame = int((t - time_offset) * fps)
        x = time_to_x(t - time_offset, x_speed)
        z = parabolic_z(t, t_start, t_end, z_start, z_end, apex_height=apex)
        track.keyframes.append(Keyframe(
            frame=frame, x=x, y=staff_y, z=z,
            scale=0.85, emission=4.0, state="active",
        ))


def _add_idle_segment(
    track: BallTrack, t_start: float, t_end: float,
    fps: int, x_speed: float, time_offset: float,
) -> None:
    staff_y = _TREBLE_Y if track.staff == "treble" else _BASS_Y
    f0 = int((t_start - time_offset) * fps) + 1
    f1 = int((t_end - time_offset) * fps) - 1
    if f1 <= f0:
        return
    track.keyframes.append(Keyframe(
        frame=f0,
        x=time_to_x(t_start - time_offset, x_speed),
        y=staff_y, z=_IDLE_Z, scale=0.6, emission=2.0, state="idle",
    ))
    track.keyframes.append(Keyframe(
        frame=f1,
        x=time_to_x(t_end - time_offset, x_speed),
        y=staff_y, z=_IDLE_Z, scale=0.6, emission=2.0, state="idle",
    ))


def _add_idle_through(
    track: BallTrack, t_start: float, t_end: float,
    fps: int, x_speed: float, time_offset: float,
) -> None:
    staff_y = _TREBLE_Y if track.staff == "treble" else _BASS_Y
    f0 = int((t_start - time_offset) * fps)
    f1 = int((t_end - time_offset) * fps)
    track.keyframes.append(Keyframe(
        frame=f0, x=time_to_x(0, x_speed),
        y=staff_y, z=_IDLE_Z, scale=0.6, emission=2.0, state="idle",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=time_to_x(t_end - t_start, x_speed),
        y=staff_y, z=_IDLE_Z, scale=0.6, emission=2.0, state="idle",
    ))
