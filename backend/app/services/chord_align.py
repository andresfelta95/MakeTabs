"""
Put a chord sheet's chords on the recording's beats.

A chord sheet says *which* chords a song uses and in what order, but not *when*.
Recognising chords from audio alone is unreliable; recognising them when you
already know the song's chord vocabulary is much easier. So:

  1. Beat-synchronous chroma of the recording's harmonic part (one 12-bin
     pitch-class profile per beat, from the shared BeatGrid).
  2. The sheet may be written in another key (capo, or the transcriber's own
     key): try all 12 transpositions and keep the one whose chords explain
     the audio best. Only switch away from the written key on a clear margin.
  3. Viterbi over beats with the sheet's chords as the only states (+ "no
     chord"). Emissions: cosine similarity between the beat's chroma and each
     chord's template. Transitions: staying is likely; changing follows the
     chord-to-chord moves that actually occur in the sheet, with a little
     smoothing so a sheet that omits a repeat doesn't lock the path.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from app.services.chordsheet import Chord

logger = logging.getLogger(__name__)

_SR = 22050
_HOP = 512
_STAY = 0.82  # per-beat probability of keeping the chord (≈ 5-beat average)
_SMOOTH = 0.15  # added to every sheet bigram count
_BETA = 18.0  # sharpness of emission softmax
_NO_CHORD_SIM = 0.35  # similarity floor credited to "no chord"
_KEEP_WRITTEN_KEY_MARGIN = 0.015


@dataclass
class Alignment:
    labels: list[Chord | None]  # one per beat, already transposed to the recording's key
    transpose: int  # semitones added to the sheet's chords
    confidence: float  # mean best-template similarity, 0–1


def _template(chord: Chord) -> np.ndarray:
    t = np.zeros(12)
    for i, pc in enumerate(chord.tones):
        t[pc] = 1.0 if i == 0 else (0.8 if i < 3 else 0.5)
    if chord.bass is not None:
        t[chord.bass] = max(t[chord.bass], 0.6)
    return t / np.linalg.norm(t)


def beat_chroma(y: np.ndarray, sr: int, beat_times: np.ndarray) -> np.ndarray:
    """(n_beats, 12) chroma, one row per beat interval [b_i, b_{i+1})."""
    import librosa

    harmonic = librosa.effects.harmonic(y)
    chroma = librosa.feature.chroma_cqt(y=harmonic, sr=sr, hop_length=_HOP)
    n_frames = chroma.shape[1]
    frames = librosa.time_to_frames(np.asarray(beat_times), sr=sr, hop_length=_HOP)
    frames = np.clip(frames, 0, n_frames - 1)
    # One segment per beat, [f_i, f_{i+1}) — built explicitly: librosa.util.sync
    # de-duplicates a beat at frame 0, which shifts every segment by one beat.
    per_beat = np.zeros((len(frames), 12))
    for i, start in enumerate(frames):
        end = frames[i + 1] if i + 1 < len(frames) else n_frames
        if end > start:
            per_beat[i] = np.median(chroma[:, start:end], axis=1)
        else:
            per_beat[i] = chroma[:, min(start, n_frames - 1)]
    norms = np.linalg.norm(per_beat, axis=1, keepdims=True)
    return per_beat / np.maximum(norms, 1e-9)


def _similarity(chroma: np.ndarray, vocab: list[Chord]) -> np.ndarray:
    T = np.stack([_template(c) for c in vocab])  # (n_chords, 12)
    return chroma @ T.T  # (n_beats, n_chords)


def best_transposition(chroma: np.ndarray, vocab: list[Chord]) -> tuple[int, float]:
    scores = []
    for s in range(12):
        sim = _similarity(chroma, [c.transposed(s) for c in vocab])
        scores.append(float(np.mean(np.max(sim, axis=1))))
    best = int(np.argmax(scores))
    if scores[best] - scores[0] < _KEEP_WRITTEN_KEY_MARGIN:
        best = 0
    return best, scores[best]


def _transition_matrix(sequence: list[Chord], vocab: list[Chord]) -> np.ndarray:
    idx = {c.key: i for i, c in enumerate(vocab)}
    n = len(vocab)
    counts = np.full((n, n), _SMOOTH)
    for a, b in zip(sequence, sequence[1:]):
        if a.key != b.key:
            counts[idx[a.key], idx[b.key]] += 1.0
    np.fill_diagonal(counts, 0.0)
    # chord states + one "no chord" state (index n)
    A = np.zeros((n + 1, n + 1))
    for i in range(n):
        row = counts[i] / counts[i].sum() if counts[i].sum() > 0 else np.full(n, 1.0 / max(1, n - 1))
        A[i, :n] = (1 - _STAY - 0.02) * row
        A[i, i] = _STAY
        A[i, n] = 0.02
    A[n, :n] = 0.3 / n
    A[n, n] = 0.7
    return A / A.sum(axis=1, keepdims=True)


def align(chroma: np.ndarray, sheet_sequence: list[Chord]) -> Alignment:
    """Label every beat with one of the sheet's chords (or None)."""
    import librosa

    vocab: list[Chord] = []
    seen: set[str] = set()
    for c in sheet_sequence:
        if c.key not in seen:
            seen.add(c.key)
            vocab.append(c)
    if not vocab or len(chroma) == 0:
        return Alignment([None] * len(chroma), 0, 0.0)

    shift, conf = best_transposition(chroma, vocab)
    vocab_t = [c.transposed(shift) for c in vocab]
    seq_t = [c.transposed(shift) for c in sheet_sequence]

    sim = _similarity(chroma, vocab_t)  # (beats, n)
    sim = np.concatenate([sim, np.full((len(sim), 1), _NO_CHORD_SIM)], axis=1)
    # Near-silent beats (chroma of noise is flat-ish) lean to "no chord".
    flatness = 1.0 - (np.max(chroma, axis=1) - np.mean(chroma, axis=1))
    sim[:, -1] += 0.25 * np.clip(flatness - 0.6, 0, None)
    probs = np.exp(_BETA * (sim - sim.max(axis=1, keepdims=True)))
    probs /= probs.sum(axis=1, keepdims=True)

    A = _transition_matrix(seq_t, vocab_t)
    p_init = np.full(len(vocab_t) + 1, 1.0 / (len(vocab_t) + 1))
    path = librosa.sequence.viterbi(probs.T, A, p_init=p_init)

    labels = [vocab_t[i] if i < len(vocab_t) else None for i in path]
    logger.info(
        "Chord alignment: %d beats, %d chords in vocab, transpose %+d, confidence %.2f",
        len(labels), len(vocab_t), shift if shift <= 6 else shift - 12, conf,
    )
    return Alignment(labels, shift, conf)


def align_audio(audio_path: str, beat_times: np.ndarray, sheet_sequence: list[Chord]) -> Alignment:
    import librosa

    y, sr = librosa.load(audio_path, sr=_SR, mono=True)
    return align(beat_chroma(y, sr, beat_times), sheet_sequence)


def downbeat_offset(labels: list[Chord | None], beats_per_bar: int = 4) -> int:
    """Leading empty beats so chord changes land on bar starts as often as possible."""
    changes = [i for i in range(1, len(labels)) if labels[i] is not None and labels[i] != labels[i - 1]]
    if not changes:
        return 0
    return max(range(beats_per_bar), key=lambda k: sum((i + k) % beats_per_bar == 0 for i in changes))
