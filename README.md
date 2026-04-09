# MelodyViz

**Music-to-3D-Animation**: Input any music file, automatically generate a Blender animation of glowing balls bouncing on musical notes.

## How It Works

MelodyViz uses a **two-phase pipeline**:

```
Phase 1: Preprocessing (System Python)
  Audio/MIDI file
    ├─ MIDI → pretty_midi → NoteEvent list
    └─ Audio → librosa onset_detect + CQT pitch → NoteEvent list
                          ↓
                  Animation Planner
                          ↓
                animation_data.json

Phase 2: Blender Building (bpy)
  animation_data.json
    → Staff Lines + Bar Lines (Grand Staff layout)
    → Note Markers (head + stem, instanced)
    → Ball Animation (keyframed + emission)
    → Camera Follow (tracks ball X)
    → Audio Import (Sequencer + AUDIO_SYNC)
    → Compositor Bloom (Glare node)
```

### Coordinate System

```
X = time (left → right)
Z = pitch (down → up, staff stands vertical like a wall)
Y = depth (camera at -Y, looking toward +Y)

Grand Staff:
  Treble staff: Z = 6..10 (upper)
  Gap:          Z = 4..6  (Middle C area)
  Bass staff:   Z = 0..4  (lower)
  Y separation: treble Y=0, bass Y=1.5
```

### Visual Style

- Dark navy/black background
- Glowing balls with bloom halos (Compositor Glare)
- Pink-purple for treble, orange-gold for bass
- Ball emission strength dynamically keyframed (brighter on note contact)
- Staff lines with subtle metallic emission
- Note heads with slight emission (visible in dark scene)
- Camera follows ball movement along X axis

## Quick Start

### 1. Install dependencies

```bash
cd MelodyViz
pip install -e .
```

### 2. Process your music file

```bash
python -m melody_viz "/path/to/music.wav" -o /tmp/animation_data.json
python -m melody_viz "/path/to/music.mid" -o /tmp/animation_data.json
```

### 3. Build the Blender scene

**Via Blender MCP**:
```python
exec(open('/path/to/MelodyViz/blender/scene_builder.py').read())
# Then call: build_scene('/tmp/animation_data.json')
```

**Command line**:
```bash
blender --background --python blender/scene_builder.py -- /tmp/animation_data.json
```

The audio file is automatically imported into Blender's Sequencer with `AUDIO_SYNC` mode, so playback stays perfectly synced with the animation.

## Audio Processing

| Input | Method | Accuracy |
|-------|--------|----------|
| MIDI (.mid) | Direct parse via `pretty_midi` | Frame-perfect |
| Audio (WAV/MP3/FLAC) | `librosa.onset.onset_detect` + CQT spectral peaks | ±1 frame (±42ms @24fps) |

Onset detection parameters tuned for musical accuracy:
- `aggregate=median` for robustness against noise
- `backtrack=True` to find true onset start
- `delta=0.07` to capture softer notes
- Polyphonic pitch via CQT peak picking (up to 4 simultaneous notes)

## Project Structure

```
MelodyViz/
├── melody_viz/               # Phase 1: Python preprocessing
│   ├── cli.py                # CLI entry point
│   ├── audio_processor.py    # Audio → NoteEvents (onset + pitch)
│   ├── midi_parser.py        # MIDI → NoteEvents (pretty_midi)
│   ├── animation_planner.py  # NoteEvents → AnimationData JSON
│   └── utils.py              # Music theory, coordinates, trajectory
├── blender/                  # Phase 2: Blender scene builder
│   └── scene_builder.py      # JSON → 3D scene (bpy only)
├── docs/
│   ├── PRD.md                # Product requirements
│   ├── TD.md                 # Technical design
│   └── design-spec.html      # Interactive design spec
├── requirements.txt
├── setup.py
└── README.md
```

## Dependencies

### Phase 1 (System Python)
- `librosa` — onset detection, CQT, pitch tracking
- `pretty_midi` — MIDI parsing
- `numpy`, `soundfile` — audio I/O

### Phase 2 (Blender Python)
- `bpy` (built-in) — no external dependencies

## License

MIT
