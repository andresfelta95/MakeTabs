"""
Transcribe a recording part by part, from Demucs stems.

Separation (htdemucs_6s, already used by the tab pipeline) gives one stem per
part. Each part is followed with the method that suits it:

  melody   vocals stem → pYIN pitch track → notes held for as long as they
           are sung, split where the singer re-attacks (new syllable).
           Instrumental song: the same on the accompaniment's lead line.
  bass     bass stem → pYIN → notes split on every pluck (onsets), so a
           driving eighth-note line stays a driving eighth-note line.
  harmony  guitar + piano + other stems → basic-pitch (a polyphonic
           transcriber), keeping notes it is confident about. On a stem with
           no drums, vocals or bass it is far more reliable than on the mix.
  drums    drums stem → onsets, each classified kick / snare / hi-hat by
           where its energy jumped (low / mid / high band).

Every note keeps its measured start and length in seconds. Nothing is
quantized, nothing is added that the stem does not contain.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class Note:
    start: float        # seconds, as heard in the recording
    end: float
    pitch: int          # MIDI
    vel: float          # 0..1, from the stem's measured level


SR = 22050
HOP = 256
FPS = SR / HOP

DEMUCS_MODEL = "htdemucs_6s"
STEMS = ("vocals", "drums", "bass", "guitar", "piano", "other")



@dataclass(frozen=True)
class LineParams:
    """How a pitch track is cut into notes. Melody and bass get their own."""
    voiced_prob: float = 0.0         # extra floor on pYIN voicing probability (its own HMM decision comes first)
    gate_db: float = -40.0           # stem level below this (vs its loud parts) = silence
    smooth_frames: int = 5           # median filter on the pitch track (~58 ms)
    change_frames: int = 4           # a new semitone must hold this long (~46 ms) to start a new note
    onset_split_strength: float = 0.35  # onset strength (0..1 of the stem's peaks) that starts a new note
    min_note_s: float = 0.07
    bridge_gap_s: float = 0.04       # same pitch, gap this short and no attack → one note
    absorb_short: bool = True        # a too-short piece right after a note extends it (slides, scoops)
    # A pitch tracker commits to a note ~40 ms after it is heard; each note
    # starts instead at the closest attack in its stem within this window.
    snap_back_s: float = 0.12
    snap_fwd_s: float = 0.02


# Sung lines: legato, split on syllables. The bench has no singing to tune on,
# so these are set for a voice: vibrato-proof smoothing, ~46 ms to commit to a
# new pitch, and only clear attacks start a new syllable on the same pitch.
MELODY_LINE = LineParams()
# Sung melody from RMVPE's pitch: RMVPE's voicing is reliable, so shorter notes
# and wider dropout bridging keep fast syllables without inventing any.
VOCAL_LINE = LineParams(gate_db=-60.0, min_note_s=0.05, bridge_gap_s=0.06)
# Bass: tuned on bench/stem_bench.py (frame F1 + attack F1 against the bass part).
BASS_LINE = LineParams(gate_db=-30.0, smooth_frames=3, change_frames=2, onset_split_strength=0.1,
                       min_note_s=0.1, bridge_gap_s=0.08)


@dataclass(frozen=True)
class Params:
    melody: LineParams = MELODY_LINE      # instrumental lead (pYIN on the accompaniment)
    vocals: LineParams = VOCAL_LINE       # sung melody (RMVPE on the vocal stem)
    bass: LineParams = BASS_LINE
    # harmony — chosen on bench/stem_bench.py tuning songs (≤ 10% wrong pitches, best frame F1)
    harm_min_amp: float = 0.3        # basic-pitch confidence a chord note needs
    harm_min_pitch: int = 40         # E2, a guitar's lowest string; lower is bass bleed
    harm_min_s: float = 0.06
    # Rhythm guitar keeps sounding: where no confident chord note sounds, a
    # weaker one (>= harm_fill_amp) fills in if the same pitch is played
    # confidently within harm_fill_near_s (the chord is already established).
    harm_fill_amp: float = 0.2
    harm_fill_near_s: float = 0.5
    harm_snap_back_s: float = 0.14   # chord notes start at the strum (basic-pitch lags it on real guitars)
    # Demucs leaves the bass's 5th harmonic (+28 semitones: a major 3rd two
    # octaves up) in the guitar stem; quiet chord notes there are that leak.
    bass_overtone_max_vel: float = 0.5
    # A sung note this far (semitones) from the semitone it rounds to is
    # ambiguous; it moves to the other neighbour when the band plays that one
    # this many times louder AND the singer uses it more in the song's in-tune
    # notes (bench/_keysnap.py: the two agree on 71-100% of such notes).
    vocal_offpitch: float = 0.3
    vocal_band_ratio: float = 2.0
    # drums — tuned on bench/stem_bench.py
    drum_min_strength: float = 0.05  # onset strength (0..1 of the stem's peaks) to count at all
    kick_ratio: float = 3.5          # band energy jump (after/before) needed to call it
    snare_ratio: float = 3.5
    hat_ratio: float = 1.8
    kick_floor: float = 0.3          # band level vs its loud hits
    snare_floor: float = 0.3
    hat_floor: float = 0.1
    # instrumental fallback
    min_vocal_share: float = 0.05    # vocals sound for less than this share of the song → instrumental


# ── separation ────────────────────────────────────────────────────────────────

def separate(audio_path: str, work_dir: str) -> dict[str, str]:
    out_dir = Path(work_dir) / "demucs_out"
    out_dir.mkdir(exist_ok=True)
    cmd = ["python", "-m", "demucs", "-n", DEMUCS_MODEL, "-d", "cuda", "--overlap", "0.4",
           "--out", str(out_dir), audio_path]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise RuntimeError(f"Demucs failed:\n{result.stderr[-1000:]}")
    base = out_dir / DEMUCS_MODEL / Path(audio_path).stem
    stems = {name: str(base / f"{name}.wav") for name in STEMS}
    missing = [p for p in stems.values() if not Path(p).exists()]
    if missing:
        raise FileNotFoundError(f"Demucs stems not found: {missing}")
    return stems


def _load(path: str) -> np.ndarray:
    import librosa
    y, _ = librosa.load(path, sr=SR, mono=True)
    return y


def _mix(paths: list[str]) -> np.ndarray:
    ys = [_load(p) for p in paths]
    n = max(len(y) for y in ys)
    return sum(np.pad(y, (0, n - len(y))) for y in ys)


def _rms_db(y: np.ndarray) -> np.ndarray:
    import librosa
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    ref = float(np.percentile(rms, 95)) or 1e-9
    return librosa.amplitude_to_db(rms, ref=ref)


def _strength(env: np.ndarray, f: int) -> float:
    """Strength of the attack starting at frame f. Onsets are backtracked to
    where the attack begins, its weakest point, so read the peak just after."""
    seg = env[f:f + 6]
    return float(seg.max()) if len(seg) else 0.0


def _onsets(y: np.ndarray, delta: float = 0.07) -> tuple[np.ndarray, np.ndarray]:
    """(onset frames, normalized onset strength envelope)."""
    import librosa
    env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    peak = float(np.percentile(env, 99)) or 1.0
    env_n = np.clip(env / peak, 0, None)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=SR, hop_length=HOP,
                                        backtrack=True, delta=delta, units="frames")
    return frames, env_n


# ── monophonic lines ──────────────────────────────────────────────────────────

@dataclass
class LineTrack:
    """Everything measured from one line's stem; notes are cut from it cheaply."""
    midi: np.ndarray        # pitch per frame (tuning-corrected), nan where unvoiced
    voiced: np.ndarray      # pYIN voicing decision per frame
    prob: np.ndarray        # pYIN voicing probability
    level_db: np.ndarray    # stem level vs its loud parts
    onset_frames: np.ndarray
    onset_env: np.ndarray   # onset strength, 1.0 = the stem's strong attacks


def track_line(y: np.ndarray, fmin: float, fmax: float, tuning: float,
               frame_length: int = 2048) -> LineTrack | None:
    import librosa

    if len(y) == 0 or float(np.abs(y).max()) < 1e-4:
        return None
    f0, voiced, prob = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=SR, hop_length=HOP,
                                    frame_length=frame_length)
    n = len(f0)
    level = _rms_db(y)[:n]
    level = np.pad(level, (0, max(0, n - len(level))), constant_values=-100)
    midi = np.where(np.isfinite(f0), librosa.hz_to_midi(np.nan_to_num(f0, nan=1.0)) - tuning, np.nan)
    frames, env = _onsets(y)
    return LineTrack(midi, voiced & np.isfinite(f0), prob, level, frames, env)


def line_notes(tr: LineTrack | None, p: LineParams = MELODY_LINE) -> tuple[list[Note], float]:
    """Cut a pitch track into notes: a note lasts while the line holds one
    semitone; it ends at a rest, a held pitch change, or a real re-attack."""
    from scipy.ndimage import median_filter

    if tr is None:
        return [], 0.0
    n = len(tr.midi)
    on = tr.voiced & (tr.prob >= p.voiced_prob) & (tr.level_db >= p.gate_db)
    sm = np.full(n, np.nan)
    if on.any():
        # Smooth inside voiced runs only (vibrato and scoops, not across rests).
        med = median_filter(np.where(on, tr.midi, 0.0), size=p.smooth_frames, mode="nearest")
        sm[on] = med[on]
    env = tr.onset_env
    strong = set(int(f) for f in tr.onset_frames if _strength(env, int(f)) >= p.onset_split_strength)
    rms_lin = 10 ** (tr.level_db / 20)

    notes: list[Note] = []
    i = 0
    while i < n:
        if not on[i]:
            i += 1
            continue
        start = i
        cur = int(round(sm[i]))
        j = i + 1
        while j < n and on[j]:
            if j in strong and j - start >= 2:
                break
            if abs(sm[j] - cur) > 0.6:
                k = j
                while k < n and on[k] and abs(sm[k] - cur) > 0.6 and k - j < p.change_frames:
                    k += 1
                if k - j >= p.change_frames:
                    break          # held long enough: a new note starts at j
                j = k
                continue
            j += 1
        seg = sm[start:j]
        seg = seg[np.isfinite(seg)]
        if len(seg):
            # Pitch of the note = median of its steady part (skips scoops at the start).
            pitch = int(round(float(np.median(seg[len(seg) // 4:] if len(seg) > 8 else seg))))
            t0, t1 = start / FPS, j / FPS
            if t1 - t0 >= p.min_note_s:
                vel = float(np.clip(np.sqrt(np.mean(rms_lin[start:j] ** 2)), 0.25, 1.0))
                notes.append(Note(round(t0, 4), round(t1, 4), pitch, round(vel, 3)))
            elif p.absorb_short and notes and abs(notes[-1].end - t0) < 1.5 / FPS and start not in strong:
                # A too-short piece right after a note, with no new attack, is
                # a slide or scoop out of it: the line keeps going, so the
                # previous note does too (no new pitch is played).
                prev = notes[-1]
                notes[-1] = Note(prev.start, round(t1, 4), prev.pitch, prev.vel)
        i = j

    notes = _bridge(notes, strong, p)
    attacks = np.array(sorted(int(f) / FPS for f in tr.onset_frames if _strength(env, int(f)) >= 0.1))
    return snap_starts(notes, attacks, p.snap_back_s, p.snap_fwd_s, monophonic=True), float(on.mean())


def attack_times(y: np.ndarray, min_strength: float = 0.1) -> np.ndarray:
    """Seconds of the clear attacks in a stem (start of each attack)."""
    frames, env = _onsets(y)
    return np.array(sorted(int(f) / FPS for f in frames if _strength(env, int(f)) >= min_strength))


def snap_starts(notes: list[Note], attacks: np.ndarray, back: float, fwd: float,
                monophonic: bool = False) -> list[Note]:
    """Start each note at the closest attack heard in its stem within
    [start - back, start + fwd]; notes with none nearby keep their start.
    A line's note never moves back into the note before it."""
    if len(attacks) == 0 or back <= 0:
        return notes
    out: list[Note] = []
    for n in notes:
        lo = n.start - back
        if monophonic and out:
            lo = max(lo, out[-1].end)
        c = attacks[(attacks >= lo) & (attacks <= n.start + fwd)]
        start = float(c[np.argmin(np.abs(c - n.start))]) if len(c) else n.start
        start = min(start, n.end - 0.03)
        out.append(Note(round(start, 4), n.end, n.pitch, n.vel))
    return out


def drop_bass_overtones(harmony: list[Note], bass: list[Note], max_vel: float) -> list[Note]:
    """Remove quiet chord notes exactly on the 5th harmonic of the bass note
    under them for most of their length (leak, not a played note)."""
    if max_vel <= 0 or not bass:
        return harmony
    out = []
    for n in harmony:
        leak = n.vel <= max_vel and any(
            n.pitch - b.pitch == 28 and min(n.end, b.end) - max(n.start, b.start) >= 0.5 * (n.end - n.start)
            for b in bass)
        if not leak:
            out.append(n)
    return out


def sung_offset(notes: list[Note], tr: LineTrack) -> list[float]:
    """How far each note's steady sung pitch sits from its semitone (-0.5..0.5)."""
    out = []
    for n in notes:
        m = tr.midi[int(n.start * FPS):int(n.end * FPS)]
        m = m[np.isfinite(m)]
        if len(m) < 3:
            out.append(0.0)
            continue
        steady = m[len(m) // 4:] if len(m) > 8 else m
        out.append(float(np.median(steady)) - n.pitch)
    return out


def settle_sung_semitones(notes: list[Note], offsets: list[float], band: np.ndarray | None,
                          max_off: float, ratio: float) -> list[Note]:
    """A singer between two semitones meant one of them. Rounding picks the
    nearer; when the note is clearly off-centre (>= max_off), take the other
    neighbour if the band plays it `ratio` times louder over the note and the
    singer uses it more than the rounded one in their in-tune notes (the
    song's key, from the voice itself). Both must agree, or the note stays."""
    if band is None or max_off <= 0 or not notes:
        return notes
    use = np.zeros(12)
    for n, off in zip(notes, offsets):
        if abs(off) < 0.15:
            use[n.pitch % 12] += n.end - n.start
    out = []
    for n, off in zip(notes, offsets):
        if abs(off) >= max_off:
            other = n.pitch + (1 if off > 0 else -1)
            f0 = int(n.start * FPS)
            f1 = min(max(f0 + 1, int(n.end * FPS)), band.shape[1])
            e = band[:, f0:f1].mean(axis=1) if f1 > f0 else np.zeros(12)
            if e[other % 12] > ratio * e[n.pitch % 12] and use[other % 12] > use[n.pitch % 12]:
                n = Note(n.start, n.end, other, n.vel)
        out.append(n)
    return out


def band_chroma(y: np.ndarray, tuning: float) -> np.ndarray | None:
    """Pitch-class energy of the band without the voice, on the transcriber's frames."""
    import librosa

    if len(y) == 0 or float(np.abs(y).max()) < 1e-4:
        return None
    return librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP, tuning=tuning)


def monophonic_notes(y: np.ndarray, fmin: float, fmax: float, tuning: float,
                     p: LineParams = MELODY_LINE, frame_length: int = 2048) -> tuple[list[Note], float]:
    """Pitch-track a single line and cut it into notes. Returns (notes, share
    of the song where the line is sounding)."""
    return line_notes(track_line(y, fmin, fmax, tuning, frame_length), p)


def vocal_track(y: np.ndarray, tuning: float) -> LineTrack | None:
    """The sung line's pitch from RMVPE, on the same frames as track_line."""
    import librosa

    from app.services import rmvpe

    if len(y) == 0 or float(np.abs(y).max()) < 1e-4:
        return None
    hz = rmvpe.vocal_f0(librosa.resample(y, orig_sr=SR, target_sr=rmvpe.SR))
    n = 1 + len(y) // HOP
    f0 = hz[np.clip(np.round(np.arange(n) / FPS * rmvpe.FPS).astype(int), 0, len(hz) - 1)]
    voiced = f0 > 0
    midi = np.where(voiced, librosa.hz_to_midi(np.where(voiced, f0, 1.0)) - tuning, np.nan)
    level = _rms_db(y)[:n]
    level = np.pad(level, (0, max(0, n - len(level))), constant_values=-100)
    frames, env = _onsets(y)
    return LineTrack(midi, voiced, voiced.astype(float), level, frames, env)


def _bridge(notes: list[Note], strong: set[int], p: LineParams) -> list[Note]:
    """Join same-pitch pieces split by a tiny dropout with no new attack."""
    out: list[Note] = []
    for nt in notes:
        if out:
            prev = out[-1]
            gap = nt.start - prev.end
            attack = any(abs(f / FPS - nt.start) < 0.03 for f in strong)
            if prev.pitch == nt.pitch and gap <= p.bridge_gap_s and not attack:
                out[-1] = Note(prev.start, nt.end, prev.pitch, max(prev.vel, nt.vel))
                continue
        out.append(nt)
    return out


# ── harmony ───────────────────────────────────────────────────────────────────

def harmony_events(acc_path: str) -> np.ndarray:
    """basic-pitch on the accompaniment stem: rows of (start, end, pitch, amp).
    Liberal thresholds: harmony_notes decides what to keep."""
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import predict

    _, _, events = predict(
        acc_path, ICASSP_2022_MODEL_PATH,
        onset_threshold=0.3, frame_threshold=0.2, minimum_note_length=40,
        minimum_frequency=65.0, maximum_frequency=2100.0,
        multiple_pitch_bends=False, melodia_trick=True,
    )
    return np.array([(e[0], e[1], e[2], e[3]) for e in events], dtype=float).reshape(-1, 4)


def harmony_notes(events: np.ndarray, tuning: float = 0.0, p: Params = Params(),
                  attacks: np.ndarray | None = None) -> list[Note]:
    """Chord notes from basic-pitch's events, above the bass register:
    - confident notes (>= harm_min_amp, >= harm_min_s);
    - where none of them sounds, a weaker note of a pitch the chord played
      confidently within harm_fill_near_s (a strum basic-pitch heard faintly);
    - a too-short fragment touching a kept note of the same pitch, with no
      strum at the joint, is part of that note (basic-pitch splits strums).
    `attacks`: the accompaniment's strums in seconds (none known: no joins
    are blocked)."""
    ev = [tuple(map(float, e)) for e in events]
    usable = [e for e in ev if e[2] >= p.harm_min_pitch]
    strong = [e for e in usable if e[3] >= p.harm_min_amp and e[1] - e[0] >= p.harm_min_s]
    kept = list(strong)
    if p.harm_fill_amp < p.harm_min_amp:
        by_pitch: dict[int, list[tuple]] = {}
        for e in strong:
            by_pitch.setdefault(int(e[2]), []).append(e)
        for e in usable:
            if e[3] >= p.harm_min_amp or e[3] < p.harm_fill_amp or e[1] - e[0] < p.harm_min_s:
                continue
            near = any(c[0] - p.harm_fill_near_s <= e[1] and e[0] <= c[1] + p.harm_fill_near_s
                       for c in by_pitch.get(int(e[2]), []))
            covered = any(min(e[1], c[1]) - max(e[0], c[0]) > 0.5 * (e[1] - e[0]) for c in strong)
            if near and not covered:
                kept.append(e)
    notes = [Note(round(a, 4), round(b, 4), int(q), round(float(np.clip(amp, 0.25, 1.0)), 3))
             for a, b, q, amp in kept]
    att = np.asarray(attacks if attacks is not None else [], dtype=float)

    def strum_at(t: float) -> bool:
        return bool(len(att)) and float(np.min(np.abs(att - t))) < 0.03

    floor = min(p.harm_min_amp, p.harm_fill_amp)
    for a, b, q, amp in usable:
        if amp < floor or b - a >= p.harm_min_s:
            continue
        for i, n in enumerate(notes):
            if n.pitch != int(q):
                continue
            if abs(n.start - b) <= 0.02 and not strum_at(b):
                notes[i] = Note(round(a, 4), n.end, n.pitch, n.vel)
                break
            if abs(a - n.end) <= 0.02 and not strum_at(a):
                notes[i] = Note(n.start, round(b, 4), n.pitch, n.vel)
                break
    notes.sort(key=lambda n: (n.start, n.pitch))
    return notes


def restrike(notes: list[Note]) -> list[Note]:
    """A pitch struck again ends the previous note of that pitch, so a chug
    is heard as separate strums and no pitch plays twice at once. Two notes of
    one pitch starting together (one strum) become one."""
    last: dict[int, int] = {}
    out: list[Note] = []
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        j = last.get(n.pitch)
        if j is not None and out[j].end > n.start:
            o = out[j]
            if n.start - o.start >= 0.03:
                out[j] = Note(o.start, n.start, o.pitch, o.vel)
            else:
                out[j] = Note(o.start, max(o.end, n.end), o.pitch, max(o.vel, n.vel))
                continue
        last[n.pitch] = len(out)
        out.append(n)
    return out


def chord_notes(events: np.ndarray, bass: list[Note], attacks: np.ndarray, tuning: float = 0.0,
                p: Params = Params()) -> list[Note]:
    """The harmony voice: kept chord notes, bass leak out, starts on the
    strums, re-struck pitches separated."""
    h = drop_bass_overtones(harmony_notes(events, tuning, p, attacks), bass, p.bass_overtone_max_vel)
    h = restrike(snap_starts(h, attacks, p.harm_snap_back_s, 0.0))
    h.sort(key=lambda n: (n.start, n.pitch))
    return h


# ── drums ─────────────────────────────────────────────────────────────────────

_BANDS = {"kick": (None, 150.0), "snare": (180.0, 2500.0), "hihat": (6000.0, None)}


@dataclass
class DrumView:
    onset_frames: np.ndarray
    onset_env: np.ndarray
    band_env: dict


def drum_view(y: np.ndarray) -> DrumView | None:
    import librosa
    from scipy.signal import butter, sosfiltfilt

    if len(y) == 0 or float(np.abs(y).max()) < 1e-4:
        return None
    frames, env = _onsets(y, delta=0.03)          # liberal; strength is filtered later
    band_env = {}
    for name, (lo, hi) in _BANDS.items():
        if lo is None:
            sos = butter(4, hi, btype="lowpass", fs=SR, output="sos")
        elif hi is None:
            sos = butter(4, lo, btype="highpass", fs=SR, output="sos")
        else:
            sos = butter(4, [lo, hi], btype="bandpass", fs=SR, output="sos")
        band_env[name] = librosa.feature.rms(y=sosfiltfilt(sos, y), frame_length=512, hop_length=HOP)[0]
    return DrumView(frames, env, band_env)


def drum_hits_from(view: DrumView | None, p: Params = Params()) -> list[dict]:
    """[{"t": seconds, "type": kick|snare|hihat, "vel": 0..1}], sorted by time.
    An attack counts for a drum when that drum's band jumps at it."""
    if view is None:
        return []
    ratios = {"kick": p.kick_ratio, "snare": p.snare_ratio, "hihat": p.hat_ratio}
    floors = {"kick": p.kick_floor, "snare": p.snare_floor, "hihat": p.hat_floor}
    env_o = view.onset_env
    hits: list[dict] = []
    for name, env in view.band_env.items():
        ref = float(np.percentile(env, 99)) or 1e-9
        for f in view.onset_frames:
            f = int(f)
            if _strength(env_o, f) < p.drum_min_strength:
                continue
            before = float(env[max(0, f - 4):max(1, f - 1)].mean()) + 1e-9
            after = float(env[f:f + 4].max()) if f < len(env) else 0.0
            if after / before >= ratios[name] and after >= floors[name] * ref:
                hits.append({"t": round(f / FPS, 4), "type": name,
                             "vel": round(float(np.clip(after / ref, 0.2, 1.0)), 3)})
    hits.sort(key=lambda h: (h["t"], h["type"]))
    return hits


def drum_hits(y: np.ndarray, p: Params = Params()) -> list[dict]:
    return drum_hits_from(drum_view(y), p)


# ── whole song ────────────────────────────────────────────────────────────────

@dataclass
class Parts:
    melody: list[Note]
    harmony: list[Note]
    bass: list[Note]
    drums: list[dict]
    tuning: float
    vocal_share: float
    melody_source: str


def transcribe_stems(audio_path: str, stems: dict[str, str], p: Params = Params()) -> Parts:
    import librosa
    import soundfile as sf

    tuning = float(librosa.estimate_tuning(y=_load(audio_path), sr=SR, bins_per_octave=12))
    acc = _mix([stems["guitar"], stems["piano"], stems["other"]])
    acc_path = str(Path(stems["other"]).with_name("accompaniment.wav"))
    sf.write(acc_path, acc, SR)

    bass_y = _load(stems["bass"])
    vtrack = vocal_track(_load(stems["vocals"]), tuning)
    melody, vocal_share = line_notes(vtrack, p.vocals)
    melody_source = "vocals"
    if vocal_share < p.min_vocal_share:
        # Instrumental: the accompaniment's predominant line is the tune.
        melody, _ = monophonic_notes(acc, 150.0, 1500.0, tuning, p.melody)
        melody_source = "lead"
    elif melody:
        k = min(len(acc), len(bass_y))
        melody = settle_sung_semitones(melody, sung_offset(melody, vtrack),
                                       band_chroma(acc[:k] + bass_y[:k], tuning),
                                       p.vocal_offpitch, p.vocal_band_ratio)
    bass, _ = monophonic_notes(bass_y, 28.0, 330.0, tuning, p.bass, frame_length=4096)
    harmony = chord_notes(harmony_events(acc_path), bass, attack_times(acc), tuning, p)
    drums = drum_hits(_load(stems["drums"]), p)
    logger.info(
        "Stems transcribed: melody=%d (%s, vocals %.0f%%), harmony=%d, bass=%d, drums=%d",
        len(melody), melody_source, vocal_share * 100, len(harmony), len(bass), len(drums),
    )
    return Parts(melody, harmony, bass, drums, tuning, vocal_share, melody_source)
