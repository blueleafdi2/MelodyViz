"""Audio processing: precise onset detection + pitch estimation.

Strategy:
  1. librosa onset_detect for FRAME-ACCURATE onset timing
  2. Multi-resolution spectral analysis for pitch at each onset
  3. Polyphonic detection via harmonic peak picking
  4. Outputs onset-aligned NoteEvents with accurate timing

For MIDI input, skips all audio analysis and parses directly.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Tuple

import numpy as np

from .midi_parser import ParsedMusic, NoteEvent, TempoEvent, parse_midi

SUPPORTED_AUDIO = {".wav", ".mp3", ".ogg", ".flac", ".aac", ".m4a", ".wma"}
SUPPORTED_MIDI = {".mid", ".midi"}


def _detect_onsets(y: np.ndarray, sr: int) -> np.ndarray:
    """High-precision onset detection using multiple methods."""
    import librosa

    # Multiple onset detection methods for robustness
    onset_env = librosa.onset.onset_strength(
        y=y, sr=sr, hop_length=512,
        aggregate=np.median,  # more robust than default mean
    )

    onsets_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env, sr=sr, hop_length=512,
        backtrack=True,
        pre_max=3, post_max=3,
        pre_avg=3, post_avg=5,
        delta=0.07,  # lower threshold to catch softer notes
        wait=2,      # minimum frames between onsets
    )

    onset_times = librosa.frames_to_time(onsets_frames, sr=sr, hop_length=512)
    return onset_times


def _estimate_pitches_at_onsets(
    y: np.ndarray, sr: int, onset_times: np.ndarray
) -> List[List[Tuple[int, float]]]:
    """For each onset, estimate which pitches are active (polyphonic).

    Returns list of [(midi_pitch, confidence), ...] for each onset.
    """
    import librosa

    # Compute CQT for better frequency resolution in musical range
    C = np.abs(librosa.cqt(
        y, sr=sr, hop_length=512,
        fmin=librosa.note_to_hz('C2'),
        n_bins=72,  # 6 octaves from C2 to C8
        bins_per_octave=12,
    ))

    times = librosa.times_like(C, sr=sr, hop_length=512)

    result = []
    for onset_t in onset_times:
        # Find the CQT frame closest to onset time
        frame_idx = np.argmin(np.abs(times - onset_t))

        # Look at a small window around onset for stability
        start = max(0, frame_idx - 1)
        end = min(C.shape[1], frame_idx + 3)
        spectrum = np.mean(C[:, start:end], axis=1)

        # Normalize
        if spectrum.max() > 0:
            spectrum = spectrum / spectrum.max()

        # Peak picking: find bins above threshold
        threshold = 0.15
        peaks = []
        for i in range(1, len(spectrum) - 1):
            if (spectrum[i] > threshold and
                spectrum[i] >= spectrum[i - 1] and
                spectrum[i] >= spectrum[i + 1]):
                midi_note = 36 + i  # C2 = MIDI 36
                conf = float(spectrum[i])
                peaks.append((midi_note, conf))

        # Sort by confidence, take top N
        peaks.sort(key=lambda x: x[1], reverse=True)
        max_notes = 4  # cap at 4 simultaneous notes
        if peaks:
            result.append(peaks[:max_notes])
        else:
            # Fallback: use pyin for monophonic
            f0 = _pyin_at_onset(y, sr, onset_t)
            if f0 is not None:
                result.append([(f0, 0.5)])
            else:
                result.append([])

    return result


def _pyin_at_onset(y: np.ndarray, sr: int, onset_t: float) -> int | None:
    """Fallback: pyin pitch at a specific time."""
    import librosa

    start_sample = int(onset_t * sr)
    end_sample = min(len(y), start_sample + int(0.15 * sr))
    if end_sample <= start_sample:
        return None

    segment = y[start_sample:end_sample]
    f0, voiced, _ = librosa.pyin(
        segment,
        fmin=librosa.note_to_hz('C2'),
        fmax=librosa.note_to_hz('C7'),
        sr=sr, hop_length=256,
    )
    voiced_f0 = f0[voiced]
    if len(voiced_f0) == 0:
        return None

    median_hz = float(np.median(voiced_f0))
    if np.isnan(median_hz) or median_hz < 30:
        return None
    return int(round(librosa.hz_to_midi(median_hz)))


def _estimate_tempo(y: np.ndarray, sr: int) -> float:
    """Estimate BPM."""
    import librosa
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    if hasattr(tempo, '__len__'):
        return float(tempo[0])
    return float(tempo)


def _estimate_note_duration(
    onset_times: np.ndarray, idx: int, bpm: float
) -> float:
    """Estimate note duration based on next onset or beat length."""
    beat_dur = 60.0 / bpm
    if idx + 1 < len(onset_times):
        gap = onset_times[idx + 1] - onset_times[idx]
        return min(gap * 0.9, beat_dur * 2)
    return beat_dur


def process_audio_file(audio_path: str) -> ParsedMusic:
    """Process an audio file with high-precision onset + pitch detection."""
    import librosa

    audio_path = str(Path(audio_path).expanduser().resolve())
    print(f"[MelodyViz] Loading audio: {audio_path}")

    y, sr = librosa.load(audio_path, sr=22050, mono=True)
    duration = len(y) / sr
    print(f"[MelodyViz] Duration: {duration:.1f}s, SR: {sr}")

    # Step 1: Onset detection
    print("[MelodyViz] Step 1: Onset detection...")
    onset_times = _detect_onsets(y, sr)
    print(f"[MelodyViz]   Detected {len(onset_times)} onsets")

    # Step 2: Tempo estimation
    print("[MelodyViz] Step 2: Tempo estimation...")
    bpm = _estimate_tempo(y, sr)
    print(f"[MelodyViz]   Estimated BPM: {bpm:.1f}")

    # Step 3: Pitch estimation at each onset
    print("[MelodyViz] Step 3: Pitch estimation at each onset...")
    pitches_per_onset = _estimate_pitches_at_onsets(y, sr, onset_times)

    # Step 4: Build NoteEvents
    from .utils import pitch_to_staff
    notes: List[NoteEvent] = []

    for i, (onset_t, pitches) in enumerate(zip(onset_times, pitches_per_onset)):
        dur = _estimate_note_duration(onset_times, i, bpm)
        for midi_pitch, conf in pitches:
            midi_pitch = max(21, min(108, midi_pitch))
            staff = pitch_to_staff(midi_pitch)
            notes.append(NoteEvent(
                pitch=midi_pitch,
                start_time=round(float(onset_t), 4),
                end_time=round(float(onset_t + dur), 4),
                velocity=int(min(127, max(40, conf * 127))),
                staff=staff,
                channel=0 if staff == "treble" else 1,
            ))

    notes.sort(key=lambda n: (n.start_time, n.pitch))

    treble = sum(1 for n in notes if n.staff == "treble")
    bass = sum(1 for n in notes if n.staff == "bass")
    print(f"[MelodyViz]   Total notes: {len(notes)} (treble: {treble}, bass: {bass})")

    return ParsedMusic(
        notes=notes,
        tempo_changes=[TempoEvent(time=0.0, bpm=round(bpm, 2))],
        duration=round(duration, 4),
        time_signature=(4, 4),
        estimated_bpm=round(bpm, 2),
    )


def process_music_file(input_path: str) -> ParsedMusic:
    """Universal entry point: accepts any audio or MIDI file."""
    input_path = str(Path(input_path).expanduser().resolve())
    ext = Path(input_path).suffix.lower()

    if ext in SUPPORTED_MIDI:
        print(f"[MelodyViz] Direct MIDI parse: {input_path}")
        return parse_midi(input_path)

    if ext in SUPPORTED_AUDIO:
        return process_audio_file(input_path)

    raise ValueError(
        f"Unsupported file format: {ext}. "
        f"Supported: {SUPPORTED_AUDIO | SUPPORTED_MIDI}"
    )
