"""MIDI file analysis: extract note timings, pitches, and beat structure."""

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple


@dataclass
class NoteEvent:
    track: int
    midi_note: int  # MIDI note number (0-127)
    start_tick: int
    end_tick: int
    start_sec: float
    end_sec: float
    velocity: int


@dataclass
class MIDIAnalysis:
    ticks_per_beat: int
    tempo_bpm: float
    total_duration_sec: float
    notes: List[NoteEvent]
    track_names: List[str]


def _parse_variable_length(data: bytes, offset: int) -> Tuple[int, int]:
    """Parse MIDI variable-length quantity."""
    result = 0
    while True:
        byte = data[offset]
        result = (result << 7) | (byte & 0x7F)
        offset += 1
        if not (byte & 0x80):
            break
    return result, offset


def analyze_midi(midi_path: str, max_sec: float = None) -> MIDIAnalysis:
    """Parse a MIDI file and extract all note events with absolute timing.

    Uses pure Python parsing (no external dependencies beyond stdlib).
    """
    path = Path(midi_path)
    data = path.read_bytes()

    # Parse header
    assert data[:4] == b"MThd", "Not a valid MIDI file"
    header_len = struct.unpack(">I", data[4:8])[0]
    fmt, num_tracks, tpb = struct.unpack(">HHH", data[8:14])
    ticks_per_beat = tpb

    offset = 8 + header_len

    # Parse all tracks
    tracks_raw = []
    for _ in range(num_tracks):
        assert data[offset : offset + 4] == b"MTrk"
        track_len = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        track_data = data[offset + 8 : offset + 8 + track_len]
        tracks_raw.append(track_data)
        offset += 8 + track_len

    # Extract events from each track
    tempo = 500000  # default 120 BPM
    tempo_bpm = 120.0
    track_names = []
    all_notes = []

    for ti, track_data in enumerate(tracks_raw):
        pos = 0
        abs_tick = 0
        running_status = 0
        active_notes = {}
        track_name = ""

        while pos < len(track_data):
            delta, pos = _parse_variable_length(track_data, pos)
            abs_tick += delta

            byte = track_data[pos]
            if byte & 0x80:
                status = byte
                pos += 1
            else:
                status = running_status

            msg_type = status & 0xF0

            if msg_type in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                running_status = status
                d1 = track_data[pos]
                d2 = track_data[pos + 1]
                pos += 2

                if msg_type == 0x90 and d2 > 0:
                    active_notes[d1] = (abs_tick, d2)
                elif msg_type == 0x80 or (msg_type == 0x90 and d2 == 0):
                    if d1 in active_notes:
                        start_tick, vel = active_notes.pop(d1)
                        all_notes.append(
                            NoteEvent(
                                track=ti,
                                midi_note=d1,
                                start_tick=start_tick,
                                end_tick=abs_tick,
                                start_sec=0,
                                end_sec=0,
                                velocity=vel,
                            )
                        )
            elif msg_type in (0xC0, 0xD0):
                running_status = status
                pos += 1
            elif status == 0xFF:
                meta_type = track_data[pos]
                pos += 1
                meta_len, pos = _parse_variable_length(track_data, pos)
                meta_data = track_data[pos : pos + meta_len]
                pos += meta_len

                if meta_type == 0x51:
                    tempo = (meta_data[0] << 16) | (meta_data[1] << 8) | meta_data[2]
                    tempo_bpm = 60_000_000 / tempo
                elif meta_type == 0x03:
                    track_name = meta_data.decode("latin-1", errors="replace")
            elif status == 0xF0 or status == 0xF7:
                sysex_len, pos = _parse_variable_length(track_data, pos)
                pos += sysex_len
            else:
                pos += 1

        track_names.append(track_name)

    # Convert ticks to seconds
    sec_per_tick = tempo / (ticks_per_beat * 1_000_000)
    for note in all_notes:
        note.start_sec = round(note.start_tick * sec_per_tick, 6)
        note.end_sec = round(note.end_tick * sec_per_tick, 6)

    # Filter by max duration if specified
    if max_sec is not None:
        all_notes = [n for n in all_notes if n.start_sec <= max_sec]

    all_notes.sort(key=lambda n: (n.start_sec, n.midi_note))
    total_dur = max(n.end_sec for n in all_notes) if all_notes else 0

    return MIDIAnalysis(
        ticks_per_beat=ticks_per_beat,
        tempo_bpm=tempo_bpm,
        total_duration_sec=total_dur,
        notes=all_notes,
        track_names=track_names,
    )


def notes_to_json(analysis: MIDIAnalysis) -> str:
    """Serialize note events to JSON for Blender script consumption."""
    notes_data = [
        {
            "track": n.track,
            "midi_note": n.midi_note,
            "start_sec": n.start_sec,
            "end_sec": n.end_sec,
            "velocity": n.velocity,
        }
        for n in analysis.notes
    ]
    return json.dumps(
        {
            "tempo_bpm": analysis.tempo_bpm,
            "ticks_per_beat": analysis.ticks_per_beat,
            "total_duration_sec": analysis.total_duration_sec,
            "track_names": analysis.track_names,
            "notes": notes_data,
        },
        indent=2,
    )
