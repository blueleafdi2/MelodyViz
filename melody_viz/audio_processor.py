"""Convert audio files (WAV, MP3, etc.) to MIDI.

Supports two backends:
  1. basic-pitch (Spotify) — best quality, requires TensorFlow
  2. librosa pyin — lightweight fallback, no TF needed
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .midi_parser import ParsedMusic, parse_midi

SUPPORTED_AUDIO = {".wav", ".mp3", ".ogg", ".flac", ".aac", ".m4a", ".wma"}
SUPPORTED_MIDI = {".mid", ".midi"}


def is_midi(path: str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_MIDI


def is_audio(path: str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_AUDIO


def _audio_to_midi_basic_pitch(audio_path: str, output_midi: str) -> str:
    """Convert audio to MIDI using Spotify's basic-pitch (TF-based)."""
    from basic_pitch.inference import predict
    _, midi_data, _ = predict(audio_path)
    midi_data.write(output_midi)
    print(f"[MelodyViz] basic-pitch → {output_midi}")
    return output_midi


def _audio_to_midi_librosa(audio_path: str, output_midi: str) -> str:
    """Fallback: convert audio to MIDI using librosa onset + pyin pitch detection."""
    import librosa
    import numpy as np
    import pretty_midi

    print("[MelodyViz] Using librosa fallback (pyin pitch detection)...")

    y, sr = librosa.load(audio_path, sr=22050, mono=True)

    # Onset detection
    onset_frames = librosa.onset.onset_detect(y=y, sr=sr, units='frames',
                                               hop_length=512, backtrack=True)
    onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=512)

    # Pitch detection using pyin
    f0, voiced_flag, voiced_prob = librosa.pyin(
        y, fmin=librosa.note_to_hz('C2'), fmax=librosa.note_to_hz('C7'),
        sr=sr, hop_length=512,
    )
    times = librosa.times_like(f0, sr=sr, hop_length=512)

    # Build MIDI from detected pitches and onsets
    pm = pretty_midi.PrettyMIDI(initial_tempo=120.0)
    piano = pretty_midi.Instrument(program=0, name="Piano")

    for i, onset_t in enumerate(onset_times):
        if i + 1 < len(onset_times):
            end_t = min(onset_times[i + 1], onset_t + 2.0)
        else:
            end_t = min(onset_t + 1.0, len(y) / sr)

        # Find the dominant pitch around this onset
        mask = (times >= onset_t) & (times < onset_t + 0.2)
        if not mask.any():
            continue
        region_f0 = f0[mask]
        region_voiced = voiced_flag[mask]
        voiced_pitches = region_f0[region_voiced]
        if len(voiced_pitches) == 0:
            continue

        median_hz = np.median(voiced_pitches)
        if np.isnan(median_hz) or median_hz < 30:
            continue

        midi_note = int(round(librosa.hz_to_midi(median_hz)))
        midi_note = max(21, min(108, midi_note))

        note = pretty_midi.Note(
            velocity=80, pitch=midi_note,
            start=float(onset_t), end=float(end_t),
        )
        piano.notes.append(note)

    pm.instruments.append(piano)
    pm.write(output_midi)
    print(f"[MelodyViz] librosa pyin → {output_midi} ({len(piano.notes)} notes)")
    return output_midi


def _check_basic_pitch_available() -> bool:
    """Check if basic-pitch + TensorFlow are usable without crashing."""
    import subprocess, sys
    try:
        result = subprocess.run(
            [sys.executable, "-c", "import basic_pitch; print('ok')"],
            capture_output=True, text=True, timeout=30,
        )
        return result.returncode == 0 and "ok" in result.stdout
    except Exception:
        return False


def audio_to_midi(audio_path: str, output_midi: str | None = None) -> str:
    """Convert audio to MIDI, trying basic-pitch first, then librosa fallback."""
    audio_path = str(Path(audio_path).expanduser().resolve())
    if output_midi is None:
        output_midi = str(
            Path(tempfile.gettempdir()) / (Path(audio_path).stem + "_bp.mid")
        )

    if _check_basic_pitch_available():
        try:
            return _audio_to_midi_basic_pitch(audio_path, output_midi)
        except Exception as e:
            print(f"[MelodyViz] basic-pitch failed ({e}), falling back to librosa...")
    else:
        print("[MelodyViz] basic-pitch/TensorFlow not available, using librosa...")

    return _audio_to_midi_librosa(audio_path, output_midi)


def process_music_file(input_path: str) -> ParsedMusic:
    """Universal entry point: accepts any audio or MIDI file.

    Pipeline:
      Audio (WAV/MP3/...) → MIDI → pretty_midi → ParsedMusic
      MIDI → pretty_midi → ParsedMusic
    """
    input_path = str(Path(input_path).expanduser().resolve())
    ext = Path(input_path).suffix.lower()

    if ext in SUPPORTED_MIDI:
        print(f"[MelodyViz] Direct MIDI parse: {input_path}")
        return parse_midi(input_path)

    if ext in SUPPORTED_AUDIO:
        print(f"[MelodyViz] Audio detected ({ext}), converting to MIDI...")
        midi_path = audio_to_midi(input_path)
        return parse_midi(midi_path)

    raise ValueError(
        f"Unsupported file format: {ext}. "
        f"Supported: {SUPPORTED_AUDIO | SUPPORTED_MIDI}"
    )
