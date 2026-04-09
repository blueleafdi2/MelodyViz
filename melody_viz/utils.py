"""Music theory constants and trajectory math utilities."""

from __future__ import annotations

import math
from typing import Tuple

# ---------------------------------------------------------------------------
# Pitch → staff assignment
# ---------------------------------------------------------------------------
MIDDLE_C = 60  # MIDI note number for C4

def pitch_to_staff(pitch: int) -> str:
    """Assign a MIDI pitch to 'treble' or 'bass' staff.

    Convention: pitches >= C4 (60) → treble, < C4 → bass.
    """
    return "treble" if pitch >= MIDDLE_C else "bass"


# ---------------------------------------------------------------------------
# Pitch → Z coordinate  (vertical position on the staff)
# ---------------------------------------------------------------------------
STAFF_LINE_GAP = 1.0  # Blender units between adjacent staff lines

# Treble staff: bottom line = E4 (64), top line = F5 (77)
# Bass staff:   bottom line = G2 (43), top line = A3 (57)
_TREBLE_BOTTOM_PITCH = 64  # E4
_BASS_BOTTOM_PITCH = 43    # G2

# Semitone-to-staff-position table (within an octave).
# In standard notation each letter note occupies one "step" position,
# and sharps/flats share the same position as the natural note.
_PITCH_CLASS_POSITION = {
    0: 0,   # C
    1: 0,   # C#/Db
    2: 1,   # D
    3: 1,   # D#/Eb
    4: 2,   # E
    5: 3,   # F
    6: 3,   # F#/Gb
    7: 4,   # G
    8: 4,   # G#/Ab
    9: 5,   # A
    10: 5,  # A#/Bb
    11: 6,  # B
}
_STEPS_PER_OCTAVE = 7


def pitch_to_z(pitch: int, staff: str) -> float:
    """Map a MIDI pitch to a Z coordinate on the given staff.

    Returns the Z position in Blender units (STAFF_LINE_GAP based).
    The staff's bottom line is at Z = 0 for that staff; the caller
    offsets by the staff's world-space Y position.
    """
    octave = pitch // 12 - 1  # MIDI octave: C4=60 → octave 4
    pc = pitch % 12
    abs_position = octave * _STEPS_PER_OCTAVE + _PITCH_CLASS_POSITION[pc]

    if staff == "treble":
        ref_oct = _TREBLE_BOTTOM_PITCH // 12 - 1
        ref_pc = _TREBLE_BOTTOM_PITCH % 12
        ref_pos = ref_oct * _STEPS_PER_OCTAVE + _PITCH_CLASS_POSITION[ref_pc]
    else:
        ref_oct = _BASS_BOTTOM_PITCH // 12 - 1
        ref_pc = _BASS_BOTTOM_PITCH % 12
        ref_pos = ref_oct * _STEPS_PER_OCTAVE + _PITCH_CLASS_POSITION[ref_pc]

    steps = abs_position - ref_pos
    return steps * STAFF_LINE_GAP * 0.5  # half-step = half a line gap


# ---------------------------------------------------------------------------
# Velocity → visual parameters
# ---------------------------------------------------------------------------

def velocity_to_radius(velocity: int) -> float:
    """Map MIDI velocity (0-127) to ball radius."""
    return 0.25 + (velocity / 127.0) * 0.25  # range [0.25, 0.50]


def velocity_to_emission(velocity: int) -> float:
    """Map MIDI velocity (0-127) to emission strength."""
    return 2.0 + (velocity / 127.0) * 10.0  # range [2, 12]


# ---------------------------------------------------------------------------
# Parabolic trajectory
# ---------------------------------------------------------------------------

def parabolic_z(
    t: float,
    t_start: float,
    t_end: float,
    z_start: float,
    z_end: float,
    apex_height: float = 3.0,
) -> float:
    """Compute Z at time *t* for a parabolic arc from z_start to z_end.

    The arc peaks at apex_height above the midpoint Z.
    """
    if t_end <= t_start:
        return z_start
    frac = (t - t_start) / (t_end - t_start)
    frac = max(0.0, min(1.0, frac))
    linear = z_start + (z_end - z_start) * frac
    # parabola: 4*h*x*(1-x) peaks at x=0.5
    arc = 4.0 * apex_height * frac * (1.0 - frac)
    return linear + arc


def time_to_x(t: float, x_speed: float = 4.0) -> float:
    """Convert a time (seconds) to X coordinate on the staff."""
    return t * x_speed


# ---------------------------------------------------------------------------
# Note name for debug / labels
# ---------------------------------------------------------------------------

_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def pitch_to_name(pitch: int) -> str:
    octave = pitch // 12 - 1
    return f"{_NOTE_NAMES[pitch % 12]}{octave}"
