# MelodyViz 🎵→🎬

**Music-to-3D-Animation**: Input any music file, automatically generate a Blender animation of glowing balls bouncing on musical notes.

![Architecture](docs/architecture.png)

## How It Works

MelodyViz uses a **two-phase pipeline**:

```
┌──────────────────────── Phase 1: Preprocessing (System Python) ────────────────────────┐
│                                                                                          │
│  ┌─────────┐     ┌───────────┐     ┌───────────┐     ┌────────────┐     ┌───────────┐  │
│  │  Audio   │────▶│basic-pitch│────▶│   MIDI    │────▶│ pretty_midi│────▶│ NoteEvent │  │
│  │WAV/MP3/…│     │  (Spotify)│     │ (temp file)│    │  parsing   │     │   list    │  │
│  └─────────┘     └───────────┘     └───────────┘     └────────────┘     └─────┬─────┘  │
│       │                                                                         │        │
│       │  (if already MIDI, skip basic-pitch)                                   ▼        │
│  ┌─────────┐                                                          ┌────────────┐    │
│  │  MIDI   │─────────────────────────────────────────────────────────▶│ Animation  │    │
│  │ .mid    │                                                          │  Planner   │    │
│  └─────────┘                                                          └──────┬─────┘    │
│                                                                               │          │
│                                                                    animation_data.json   │
└───────────────────────────────────────────────────────────────────────────────┼──────────┘
                                                                                │
┌──────────────────────── Phase 2: Blender Building (bpy) ─────────────────────┼──────────┐
│                                                                               │          │
│  ┌───────────────┐     ┌────────────┐     ┌────────────┐     ┌────────────┐  │          │
│  │ Read JSON     │────▶│Build Staff │────▶│Build Notes │────▶│Build Balls │  │          │
│  │               │     │Lines/Bars  │     │ Markers    │     │+ Keyframes │  │          │
│  └───────────────┘     └────────────┘     └────────────┘     └──────┬─────┘  │          │
│                                                                      │        │          │
│                                                               ┌──────▼─────┐  │          │
│                                                               │  Camera +  │  │          │
│                                                               │  Lighting  │  │          │
│                                                               │  + World   │  │          │
│                                                               └────────────┘  │          │
└───────────────────────────────────────────────────────────────────────────────┘          │
```

### Visual Concept

- **Night sky** background with bloom/glow effects
- **Grand Staff**: treble (top) + bass (bottom), each with 5 staff lines
- **Glowing balls**: pink-purple for treble, orange-gold for bass
- Balls **split** on chords, **merge** when notes reduce
- All balls stay **X-axis synchronized** (move in time together)
- Touch notes = solid ball + ripple; rest = hollow ring floating

## Quick Start

### 1. Install preprocessing dependencies

```bash
cd MelodyViz
pip install -e .
```

### 2. Process your music file

```bash
# From any audio file (WAV, MP3, FLAC, etc.)
python -m melody_viz "/path/to/your/music.wav" -o /tmp/animation_data.json

# From a MIDI file (skips audio-to-MIDI conversion)
python -m melody_viz "/path/to/your/music.mid" -o /tmp/animation_data.json
```

### 3. Build the Blender scene

**Option A: Via Blender MCP** (if using Cursor + Blender MCP):
```python
# Execute in Blender via MCP:
import json, sys, os
sys.path.insert(0, '/path/to/MelodyViz/blender')
os.environ['MELODYVIZ_JSON'] = '/tmp/animation_data.json'
exec(open('/path/to/MelodyViz/blender/scene_builder.py').read())
```

**Option B: Command line**:
```bash
blender --background --python blender/scene_builder.py -- /tmp/animation_data.json
```

## Project Structure

```
MelodyViz/
├── melody_viz/                  # Phase 1: Python preprocessing package
│   ├── __init__.py
│   ├── __main__.py              # python -m melody_viz entry
│   ├── cli.py                   # CLI argument parsing
│   ├── audio_processor.py       # Audio → MIDI (basic-pitch)
│   ├── midi_parser.py           # MIDI → NoteEvent list
│   ├── animation_planner.py     # NoteEvent → AnimationData JSON
│   └── utils.py                 # Music theory, trajectory math
├── blender/                     # Phase 2: Blender scene builder
│   └── scene_builder.py         # JSON → 3D scene (bpy only, no ext deps)
├── docs/                        # Documentation
│   ├── PRD.md                   # Product requirements
│   ├── TD.md                    # Technical design
│   ├── TestCases.md             # Test cases
│   └── design-spec.html         # Interactive design specification
├── requirements.txt
├── setup.py
└── README.md
```

## Supported Input Formats

| Format | Extension | Processing |
|--------|-----------|------------|
| WAV    | .wav      | basic-pitch → MIDI → parse |
| MP3    | .mp3      | basic-pitch → MIDI → parse |
| FLAC   | .flac     | basic-pitch → MIDI → parse |
| OGG    | .ogg      | basic-pitch → MIDI → parse |
| MIDI   | .mid/.midi| Direct parse (no conversion) |

## Dependencies

### Phase 1 (System Python)
- `basic-pitch` — Spotify's neural audio-to-MIDI converter
- `pretty_midi` — MIDI file parsing
- `numpy`, `librosa`, `soundfile` — Audio processing

### Phase 2 (Blender Python)
- `bpy` (built-in) — Blender Python API
- `json`, `math` (stdlib) — No external dependencies needed

## Figma Design Spec

Interactive design specification: https://www.figma.com/design/qg8IJ70n4fUWcNZpyJWtfy

## License

MIT
