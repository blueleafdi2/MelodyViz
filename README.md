# MelodyViz V3 — Automated Music Visualization

Automated pipeline that converts MIDI music into Blender 3D animations with bouncing projectiles hitting sheet music notes in sync with the beat.

## Architecture

```
MIDI file + SVG files (NoteHeads + Rest)
         │
         ├─ midi_analyzer.py    Parse MIDI: timing, pitch, track
         │
         ├─ scene_scripts.py    Blender Python templates for each step
         │
         └─ pipeline.py         Orchestrator: 11-step build
               │
               ├─ Clear scene, setup render (1080×1920, 60fps, Cycles)
               ├─ Import SVGs → NoteHeads(91) + NoteSymbles + NoteLines
               ├─ Create materials (Engery Trail, NoteHeads, Note Assets, Ground Plane)
               ├─ Scene objects (Plane, Camera, CameraController, Lights)
               ├─ Projectiles (ProjectileHead, ProjectileBottom, Taper curves)
               ├─ Read note positions from imported SVGs
               ├─ Generate bounce keyframes (MIDI timing → parabolic arcs)
               ├─ Camera follow animation
               └─ Import audio to Sequencer
```

## Quick Start

### Prerequisites
- Blender 4.5+ with MCP addon enabled (port 9877)
- Python 3.10+
- MIDI file and pre-processed SVG files in `assets/`

### Run the full pipeline
```bash
python -m melody_viz.v3.pipeline --port 9877
```

### Run individual steps
```python
from melody_viz.v3.blender_conn import BlenderConnection
from melody_viz.v3 import scene_scripts as S

blender = BlenderConnection(port=9877)
blender.execute_and_print(S.script_clear_scene())
blender.execute_and_print(S.script_import_noteheads_svg("assets/svg/TheDawn_NoteHeads.svg"))
```

## Reference Project

Based on `TheDawn-complete-base.blend` (Project A), which uses:
- The Dawn by Dreamtale (piano arrangement, 70 BPM)
- SVG-imported sheet music scaled 20.88×
- CURVE-type projectiles with Taper and Emission material
- Cycles renderer with compositor bloom
- 1080×1920 portrait, 60fps, 1900 frames

## Files

```
assets/
├── midi/TheDawn.mid         MIDI file (2 tracks, 642 notes)
├── svg/
│   ├── TheDawn_NoteHeads.svg   91 note head paths
│   ├── TheDawn_Rest.svg        92 symbol/line paths
│   └── TheDawn_Full.svg        Complete sheet music
└── reference_data/
    ├── project_a_animation.json    Extracted Project A animation data
    └── project_b_noteheads.json    Note head positions from Project B

melody_viz/v3/
├── blender_conn.py      Direct TCP to Blender MCP addon
├── midi_analyzer.py     Pure-Python MIDI parser
├── scene_scripts.py     Blender code templates
└── pipeline.py          Main orchestrator

docs/
├── ANALYSIS.md          Project A structure analysis
└── V3_SUMMARY.md        Build results and verification
```
