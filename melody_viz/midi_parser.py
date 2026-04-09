"""Parse MIDI files into structured NoteEvent lists."""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import List, Optional, Tuple

import pretty_midi

from .utils import pitch_to_staff


@dataclass
class NoteEvent:
    """A single note event extracted from MIDI."""
    pitch: int
    start_time: float
    end_time: float
    velocity: int
    staff: str
    channel: int = 0

    @property
    def duration(self) -> float:
        return self.end_time - self.start_time


@dataclass
class TempoEvent:
    time: float
    bpm: float


@dataclass
class ParsedMusic:
    """Complete parsed representation of a music piece."""
    notes: List[NoteEvent]
    tempo_changes: List[TempoEvent]
    duration: float
    time_signature: Tuple[int, int]
    estimated_bpm: float

    def to_dict(self) -> dict:
        return {
            "notes": [asdict(n) for n in self.notes],
            "tempo_changes": [asdict(t) for t in self.tempo_changes],
            "duration": self.duration,
            "time_signature": list(self.time_signature),
            "estimated_bpm": self.estimated_bpm,
        }

    def to_json(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "ParsedMusic":
        notes = [NoteEvent(**n) for n in d["notes"]]
        tempos = [TempoEvent(**t) for t in d["tempo_changes"]]
        return cls(
            notes=notes,
            tempo_changes=tempos,
            duration=d["duration"],
            time_signature=tuple(d["time_signature"]),
            estimated_bpm=d["estimated_bpm"],
        )

    @classmethod
    def from_json(cls, path: str) -> "ParsedMusic":
        with open(path) as f:
            return cls.from_dict(json.load(f))


def parse_midi(midi_path: str) -> ParsedMusic:
    """Parse a MIDI file into a ParsedMusic structure."""
    pm = pretty_midi.PrettyMIDI(midi_path)

    notes: List[NoteEvent] = []
    for i, instrument in enumerate(pm.instruments):
        if instrument.is_drum:
            continue
        for note in instrument.notes:
            staff = pitch_to_staff(note.pitch)
            notes.append(NoteEvent(
                pitch=note.pitch,
                start_time=round(note.start, 4),
                end_time=round(note.end, 4),
                velocity=note.velocity,
                staff=staff,
                channel=i,
            ))

    notes.sort(key=lambda n: (n.start_time, n.pitch))

    tempo_times, tempos = pm.get_tempo_changes()
    tempo_events = [
        TempoEvent(time=round(float(t), 4), bpm=round(float(b), 2))
        for t, b in zip(tempo_times, tempos)
    ]
    if not tempo_events:
        tempo_events = [TempoEvent(time=0.0, bpm=120.0)]

    ts = pm.time_signature_changes
    time_sig = (ts[0].numerator, ts[0].denominator) if ts else (4, 4)

    return ParsedMusic(
        notes=notes,
        tempo_changes=tempo_events,
        duration=round(pm.get_end_time(), 4),
        time_signature=time_sig,
        estimated_bpm=round(tempo_events[0].bpm, 2),
    )
