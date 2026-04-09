"""Convert ParsedMusic into animation keyframe data for Blender.

Coordinate convention (matches utils.py):
  X = time (left → right)
  Z = pitch (up = higher notes)
  Y = depth (treble at Y=0, bass at Y=BASS_Y)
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
    TREBLE_Y,
    BASS_Y,
)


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
    ball_id: str
    staff: str
    color: str
    keyframes: List[Keyframe] = field(default_factory=list)


@dataclass
class NoteMarker:
    pitch: int
    staff: str
    x: float
    z: float
    y: float
    duration_sec: float
    velocity: int


@dataclass
class AnimationData:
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
    audio_path: str = ""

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
            "audio_path": self.audio_path,
        }

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
        print(f"[MelodyViz] Animation data saved: {path}")


@dataclass
class _BeatSlice:
    time: float
    treble: List[NoteEvent]
    bass: List[NoteEvent]


def _group_into_slices(
    notes: List[NoteEvent], tolerance: float = 0.04
) -> List[_BeatSlice]:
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


_IDLE_Z_ABOVE = 6.0
_ENTRY_SECS = 1.5
_EXIT_SECS = 2.0


def plan_animation(
    music: ParsedMusic,
    fps: int = 24,
    x_speed: float = 4.0,
    audio_path: str = "",
) -> AnimationData:
    slices = _group_into_slices(music.notes)
    if not slices:
        raise ValueError("No notes found in music data")

    bpm = music.estimated_bpm

    first_time = slices[0].time
    last_time = max(n.end_time for n in music.notes)
    entry_start = max(0, first_time - _ENTRY_SECS)
    exit_end = last_time + _EXIT_SECS
    total_duration = exit_end - entry_start
    total_frames = int(total_duration * fps) + 1
    staff_length = total_duration * x_speed + 10

    note_markers: List[NoteMarker] = []
    for note in music.notes:
        z = pitch_to_z(note.pitch, note.staff)
        staff_y = TREBLE_Y if note.staff == "treble" else BASS_Y
        note_markers.append(NoteMarker(
            pitch=note.pitch,
            staff=note.staff,
            x=time_to_x(note.start_time - entry_start, x_speed),
            z=z,
            y=staff_y,
            duration_sec=note.duration,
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
        treble_y=TREBLE_Y,
        bass_y=BASS_Y,
        audio_path=audio_path,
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
    color = staff
    staff_y = TREBLE_Y if staff == "treble" else BASS_Y

    relevant_slices = []
    for s in slices:
        notes = s.treble if staff == "treble" else s.bass
        if notes:
            relevant_slices.append((s.time, notes))

    if not relevant_slices:
        track = BallTrack(ball_id=f"{staff}_0", staff=staff, color=color)
        _add_idle_through(track, start_time, end_time, fps, x_speed, start_time, staff_y)
        return [track]

    max_simultaneous = max(len(ns) for _, ns in relevant_slices)
    max_simultaneous = min(max_simultaneous, 4)

    tracks: List[BallTrack] = []
    for i in range(max_simultaneous):
        tracks.append(BallTrack(ball_id=f"{staff}_{i}", staff=staff, color=color))

    first_note_time = relevant_slices[0][0]
    for track in tracks:
        _add_entry(track, start_time, first_note_time, fps, x_speed, start_time, staff_y)

    prev_slice_time = first_note_time
    prev_notes: List[NoteEvent] = []

    for slice_time, notes in relevant_slices:
        n_needed = min(len(notes), max_simultaneous)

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
                        z_prev, z_target, fps, x_speed, start_time, staff_y
                    )

                frame = int((slice_time - start_time) * fps)
                track.keyframes.append(Keyframe(
                    frame=frame, x=x_at, y=staff_y,
                    z=z_target, scale=radius / 0.35,
                    emission=em, state="active",
                ))
            else:
                if prev_slice_time < slice_time:
                    _add_idle_segment(
                        track, prev_slice_time, slice_time,
                        fps, x_speed, start_time, staff_y
                    )

        prev_slice_time = slice_time
        prev_notes = notes

    last_note_time = relevant_slices[-1][0]
    for track in tracks:
        _add_exit(track, last_note_time, end_time, fps, x_speed, start_time, staff_y)

    active_tracks = [t for t in tracks if t.keyframes]
    return active_tracks if active_tracks else tracks[:1]


def _get_prev_z(idx: int, prev_notes: List[NoteEvent], staff: str) -> float:
    if idx < len(prev_notes):
        return pitch_to_z(prev_notes[idx].pitch, staff)
    return _IDLE_Z_ABOVE


def _add_entry(
    track: BallTrack, start: float, first_note: float,
    fps: int, x_speed: float, time_offset: float, staff_y: float
) -> None:
    entry_time = max(start, first_note - 1.5)
    f0 = int((entry_time - time_offset) * fps)
    f1 = int((first_note - time_offset) * fps) - 2
    if f1 <= f0:
        return
    x0 = time_to_x(entry_time - time_offset, x_speed)
    x1 = time_to_x(first_note - time_offset, x_speed)

    track.keyframes.append(Keyframe(
        frame=f0, x=x0, y=staff_y, z=_IDLE_Z_ABOVE + 3,
        scale=0.01, emission=0.0, state="entry",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=x1, y=staff_y, z=_IDLE_Z_ABOVE,
        scale=1.0, emission=5.0, state="entry",
    ))


def _add_exit(
    track: BallTrack, last_note: float, end: float,
    fps: int, x_speed: float, time_offset: float, staff_y: float
) -> None:
    exit_start = last_note + 0.5
    exit_end = min(end, last_note + 2.0)
    f0 = int((exit_start - time_offset) * fps)
    f1 = int((exit_end - time_offset) * fps)
    if f1 <= f0:
        return
    x0 = time_to_x(exit_start - time_offset, x_speed)
    x1 = time_to_x(exit_end - time_offset, x_speed)

    track.keyframes.append(Keyframe(
        frame=f0, x=x0, y=staff_y, z=_IDLE_Z_ABOVE,
        scale=1.0, emission=5.0, state="exit",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=x1, y=staff_y, z=_IDLE_Z_ABOVE + 3,
        scale=0.01, emission=0.0, state="exit",
    ))


def _add_arc(
    track: BallTrack, t_start: float, t_end: float,
    z_start: float, z_end: float,
    fps: int, x_speed: float, time_offset: float, staff_y: float,
    steps: int = 6,
) -> None:
    apex = max(z_start, z_end) + 2.5

    for i in range(1, steps):
        frac = i / steps
        t = t_start + (t_end - t_start) * frac
        frame = int((t - time_offset) * fps)
        x = time_to_x(t - time_offset, x_speed)
        z = parabolic_z(t, t_start, t_end, z_start, z_end, apex)
        track.keyframes.append(Keyframe(
            frame=frame, x=x, y=staff_y, z=z,
            scale=0.85, emission=4.0, state="active",
        ))


def _add_idle_segment(
    track: BallTrack, t_start: float, t_end: float,
    fps: int, x_speed: float, time_offset: float, staff_y: float,
) -> None:
    f0 = int((t_start - time_offset) * fps) + 1
    f1 = int((t_end - time_offset) * fps) - 1
    if f1 <= f0:
        return
    track.keyframes.append(Keyframe(
        frame=f0,
        x=time_to_x(t_start - time_offset, x_speed),
        y=staff_y, z=_IDLE_Z_ABOVE, scale=0.6, emission=2.0, state="idle",
    ))
    track.keyframes.append(Keyframe(
        frame=f1,
        x=time_to_x(t_end - time_offset, x_speed),
        y=staff_y, z=_IDLE_Z_ABOVE, scale=0.6, emission=2.0, state="idle",
    ))


def _add_idle_through(
    track: BallTrack, t_start: float, t_end: float,
    fps: int, x_speed: float, time_offset: float, staff_y: float,
) -> None:
    f0 = int((t_start - time_offset) * fps)
    f1 = int((t_end - time_offset) * fps)
    track.keyframes.append(Keyframe(
        frame=f0, x=time_to_x(0, x_speed),
        y=staff_y, z=_IDLE_Z_ABOVE, scale=0.6, emission=2.0, state="idle",
    ))
    track.keyframes.append(Keyframe(
        frame=f1, x=time_to_x(t_end - t_start, x_speed),
        y=staff_y, z=_IDLE_Z_ABOVE, scale=0.6, emission=2.0, state="idle",
    ))
