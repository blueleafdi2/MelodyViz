"""Music theory constants and trajectory math.

Coordinate system:
  X = time (left → right, ball forward direction)
  Z = pitch (down → up, staff vertical direction)
  Y = depth (camera at -Y, looking toward +Y)

Treble staff at Y=0, Bass staff at Y=Y_BASS_OFFSET (positive Y, behind treble).
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Coordinate system constants
# ---------------------------------------------------------------------------

STAFF_LINE_GAP = 1.0       # Blender units between adjacent staff lines
TREBLE_Y = 0.0             # Treble staff Y position
BASS_Y = 3.0               # Bass staff Y position (behind treble)

# Treble bottom line = E4(64), Bass bottom line = G2(43)
TREBLE_BOTTOM_Z = 0.0      # Z coordinate of treble staff bottom line
BASS_BOTTOM_Z = 0.0        # Z coordinate of bass staff bottom line

MIDDLE_C = 60               # MIDI C4

# ---------------------------------------------------------------------------
# Pitch mapping
# ---------------------------------------------------------------------------

_PITCH_CLASS_POSITION = {
    0: 0, 1: 0,   # C, C#
    2: 1, 3: 1,   # D, D#
    4: 2,          # E
    5: 3, 6: 3,   # F, F#
    7: 4, 8: 4,   # G, G#
    9: 5, 10: 5,  # A, A#
    11: 6,         # B
}
_STEPS_PER_OCTAVE = 7

# Reference positions for staff placement
_TREBLE_REF = 64  # E4 = treble bottom line
_BASS_REF = 43    # G2 = bass bottom line


def pitch_to_staff(pitch: int) -> str:
    return "treble" if pitch >= MIDDLE_C else "bass"


def pitch_to_z(pitch: int, staff: str) -> float:
    """Map MIDI pitch to Z coordinate on the given staff.

    Z=0 is the bottom line of that staff.
    Each staff line gap = STAFF_LINE_GAP.
    """
    octave = pitch // 12 - 1
    pc = pitch % 12
    abs_pos = octave * _STEPS_PER_OCTAVE + _PITCH_CLASS_POSITION[pc]

    ref = _TREBLE_REF if staff == "treble" else _BASS_REF
    ref_oct = ref // 12 - 1
    ref_pc = ref % 12
    ref_pos = ref_oct * _STEPS_PER_OCTAVE + _PITCH_CLASS_POSITION[ref_pc]

    steps = abs_pos - ref_pos
    return steps * STAFF_LINE_GAP * 0.5


def velocity_to_radius(velocity: int) -> float:
    return 0.25 + (velocity / 127.0) * 0.25


def velocity_to_emission(velocity: int) -> float:
    return 3.0 + (velocity / 127.0) * 9.0


# ---------------------------------------------------------------------------
# Trajectory
# ---------------------------------------------------------------------------

def parabolic_z(t, t0, t1, z0, z1, apex=3.0) -> float:
    if t1 <= t0:
        return z0
    frac = max(0.0, min(1.0, (t - t0) / (t1 - t0)))
    linear = z0 + (z1 - z0) * frac
    arc = 4.0 * apex * frac * (1.0 - frac)
    return linear + arc


def time_to_x(t: float, x_speed: float = 4.0) -> float:
    return t * x_speed


# ---------------------------------------------------------------------------
# Note names
# ---------------------------------------------------------------------------

_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

def pitch_to_name(pitch: int) -> str:
    return f"{_NAMES[pitch % 12]}{pitch // 12 - 1}"
