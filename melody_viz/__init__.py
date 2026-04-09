"""MelodyViz — Music-to-3D-Animation Pipeline.

Two-phase architecture:
  Phase 1 (system Python): Audio/MIDI → animation_data.json
  Phase 2 (Blender Python): animation_data.json → 3D scene + animation
"""

__version__ = "0.1.0"
