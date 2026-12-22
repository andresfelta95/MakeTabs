"""
Transcribed parts (stem_transcriber) → chiptune_data.

  melody   square    the sung line (or the lead line of an instrumental)
  harmony  sawtooth  the chords of the guitar / keys stems
  bass     triangle  the bass line
  drums    noise     kick / snare / hi-hat hits

Every note keeps its measured start (`t`) and length (`len`) in seconds and a
loudness (`vel`); drum hits keep `t` and `vel` too. Playback follows the
recording's real timing. The beat grid only fills the legacy measure/slot
fields used for display and older clients.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from app.services.stem_transcriber import Note

logger = logging.getLogger(__name__)

_MEASURES_PER_SECTION = 4
SR = 22050
HOP = 256
FPS = SR / HOP
_REF_LO = 24     # C1, lowest pitch in the self-check spectrum
_REF_SEMIS = 84


@dataclass
class MixReference:
    """The full recording, seen per semitone and per pitch class, for the self-check."""
    salience_db: np.ndarray   # (_REF_SEMIS, frames), dB vs the song's loudest moment
    chroma: np.ndarray        # (12, frames)


def mix_reference(audio_path: str, tuning: float) -> MixReference:
    import librosa
    y, _ = librosa.load(audio_path, sr=SR, mono=True)
    y_h = librosa.effects.harmonic(y, margin=2.0)
    fmin = librosa.midi_to_hz(_REF_LO + tuning - 1.0 / 3)
    C = np.abs(librosa.cqt(y_h, sr=SR, hop_length=HOP, fmin=fmin, n_bins=_REF_SEMIS * 3,
                           bins_per_octave=36, filter_scale=0.6))
    S = C.reshape(_REF_SEMIS, 3, -1).max(axis=1)
    S_db = librosa.amplitude_to_db(S, ref=float(S.max()) or 1.0, top_db=100.0)
    chroma = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP, tuning=tuning)
    return MixReference(S_db, chroma)


def _sections(notes: list[Note], grid) -> list[dict]:
    total = grid.total_measures
    per_measure: list[list[dict]] = [[] for _ in range(total)]
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        m_idx, slot = grid.slot(n.start)
        per_measure[m_idx].append({
            "pitch": n.pitch,
            "beat": slot,
            "dur": round(max(0.25, grid.duration_slots(n.start, n.end)), 2),
            "t": n.start,
            "len": round(n.end - n.start, 4),
            "vel": n.vel,
        })
    sections = []
    for i in range(0, total, _MEASURES_PER_SECTION):
        sections.append({
            "name": f"Section {len(sections) + 1}",
            "measures": [{"notes": m} for m in per_measure[i:i + _MEASURES_PER_SECTION]],
        })
    return sections or [{"name": "Section 1", "measures": [{"notes": []}]}]


def _drum_patterns(hits: list[dict], grid) -> list[dict]:
    out = []
    for h in hits:
        m_idx, slot = grid.slot(h["t"])
        out.append({"measure": m_idx, "beat": slot, "type": h["type"], "t": h["t"], "vel": h["vel"]})
    return out


def self_check(notes: list[Note], ref: MixReference) -> dict:
    """How well the output matches the recording, measured on the recording.

    supported: share of note-time where the note's pitch class is among the
               recording's 3 strongest at that moment (octave-free: stems and
               the mix can put the same note in different octaves).
    coverage:  share of clearly tonal moments where the strongest pitch class
               in the recording is being played by some note.
    """
    chroma = ref.chroma
    n_frames = chroma.shape[1]
    top3 = np.argsort(chroma, axis=0)[-3:]
    playing = np.zeros((12, n_frames), dtype=bool)
    sup = tot = 0
    for n in notes:
        f0 = min(int(n.start * FPS), n_frames - 1)
        f1 = min(max(f0 + 1, int(n.end * FPS)), n_frames)
        pc = n.pitch % 12
        sup += int(np.sum(np.any(top3[:, f0:f1] == pc, axis=0)))
        tot += f1 - f0
        playing[pc, f0:f1] = True
    frame_max = ref.salience_db.max(axis=0)[:n_frames]
    tonal = (frame_max > -40.0) & (chroma.max(axis=0) > 0.5)
    covered = playing[chroma.argmax(axis=0), np.arange(n_frames)] & tonal
    return {
        "supported": round(sup / tot, 3) if tot else 0.0,
        "coverage": round(float(covered.sum()) / max(1, int(tonal.sum())), 3),
    }


def build_chiptune_data(parts, grid, ref: MixReference) -> dict:
    played = parts.melody + parts.harmony + parts.bass
    accuracy = self_check(played, ref)
    accuracy.update({
        "notes": len(played),
        "drum_hits": len(parts.drums),
        "melody_source": parts.melody_source,
        "tuning": round(parts.tuning, 3),
    })
    logger.info(
        "Chiptune: melody=%d harmony=%d bass=%d notes, drums=%d; self-check %s",
        len(parts.melody), len(parts.harmony), len(parts.bass), len(parts.drums), accuracy,
    )
    return {
        "bpm": round(grid.bpm, 1),
        "source": "transcribed",
        "accuracy": accuracy,
        "tracks": {
            "melody": {"waveform": "square", "sections": _sections(parts.melody, grid)},
            "harmony": {"waveform": "sawtooth", "sections": _sections(parts.harmony, grid)},
            "bass": {"waveform": "triangle", "sections": _sections(parts.bass, grid)},
            "drums": {"waveform": "noise", "patterns": _drum_patterns(parts.drums, grid)},
        },
    }
