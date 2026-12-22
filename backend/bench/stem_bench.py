"""Score and tune each chiptune voice against its own instrument's answer key.

The generated songs (bench/make_songs.py) are separated with Demucs exactly
as in production, and each part is scored against the MIDI of the matching
instrument:

  bass     vs the bass part
  lead     vs the melody part (the instrumental-song path: the predominant
           line of the accompaniment; the generated songs have no singing)
  harmony  vs comping + pads (precision also accepts the melody, which shares
           the accompaniment stems)
  drums    vs kick (36) / snare (38) / hi-hat (42) hits

Scores, per voice:
  frame precision / recall / F1 at 10 ms: the right pitch at each moment, so
      it rewards notes held as long as they sound and punishes gaps, blips
      and wrong pitches alike: the closest number to "feels like the part"
  wrong pitch: share of notes whose pitch is not in that part near that moment
  onset F1: attacks within 50 ms with the right pitch (articulation)
  drums: F1 per drum type, hits within 50 ms

Thresholds are tuned on seeds 0-39 and reported on 40-59.

  bench/dock.sh bench/stem_bench.py prepare    # Demucs + analysis, cached
  bench/dock.sh bench/stem_bench.py eval       # current Params on held-out
  bench/dock.sh bench/stem_bench.py tune       # coordinate search, prints best Params
"""

import functools
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import mir_eval
import numpy as np
import pretty_midi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import stem_transcriber as st  # noqa: E402
from app.services.stem_transcriber import Note  # noqa: E402

HERE = Path(__file__).parent
SONGS = HERE / "songs"
STEMS = HERE / "stems"
VIEWS = HERE / "cache_stems"
TUNE = list(range(0, 30)) + list(range(30, 40))
TEST = range(40, 60)
FR = 100  # frames per second for frame scores


@functools.lru_cache(None)
def parts_truth(seed: int) -> dict:
    pm = pretty_midi.PrettyMIDI(str(SONGS / f"song_{seed:02d}.mid"))
    out = {}
    for inst in pm.instruments:
        key = "drums" if inst.is_drum else inst.name
        out[key] = [(n.start, n.end, n.pitch) for n in inst.notes]
    return out


def _stems(seed: int) -> dict[str, str]:
    wav = SONGS / f"song_{seed:02d}.wav"
    work = STEMS / wav.stem
    base = work / "demucs_out" / st.DEMUCS_MODEL / wav.stem
    if all((base / f"{s}.wav").exists() for s in st.STEMS):
        return {s: str(base / f"{s}.wav") for s in st.STEMS}
    work.mkdir(parents=True, exist_ok=True)
    return st.separate(str(wav), str(work))


def _acc_path(seed: int) -> str:
    import soundfile as sf
    stems = _stems(seed)
    out = Path(stems["other"]).with_name("accompaniment.wav")
    if not out.exists():
        sf.write(out, st._mix([stems["guitar"], stems["piano"], stems["other"]]), st.SR)
    return str(out)


@functools.lru_cache(None)
def views(seed: int) -> dict:
    VIEWS.mkdir(exist_ok=True)
    f = VIEWS / f"song_{seed:02d}.pkl"
    if f.exists():
        v = pickle.loads(f.read_bytes())
        if "harmony_events" not in v:                 # older cache: add the basic-pitch pass
            v["harmony_events"] = st.harmony_events(_acc_path(seed))
            f.write_bytes(pickle.dumps(v))
        return v
    wav = SONGS / f"song_{seed:02d}.wav"
    stems = _stems(seed)
    acc = st._mix([stems["guitar"], stems["piano"], stems["other"]])
    v = {
        "bass": st.track_line(st._load(stems["bass"]), 28.0, 330.0, 0.0, frame_length=4096),
        "lead": st.track_line(acc, 150.0, 1500.0, 0.0),
        "harmony_events": st.harmony_events(_acc_path(seed)),
        "drums": st.drum_view(st._load(stems["drums"])),
        "duration": len(st._load(str(wav))) / st.SR,
    }
    f.write_bytes(pickle.dumps(v))
    return v


# ── scores ────────────────────────────────────────────────────────────────────

def _roll(notes, dur):
    """(frames, 128) bool piano roll."""
    r = np.zeros((int(dur * FR) + 2, 128), bool)
    for s, e, p in notes:
        r[int(s * FR):max(int(s * FR) + 1, int(e * FR)), p] = True
    return r


def line_score(est: list[Note], ref, ref_for_precision, dur) -> np.ndarray:
    """[frame P, frame R, frame F1, wrong-pitch share, onset F1, n_est]."""
    R = _roll(ref, dur)
    Rp = _roll(ref_for_precision, dur)
    E = _roll([(n.start, n.end, n.pitch) for n in est], dur)
    tp_p = (E & Rp).sum()
    tp_r = (E & R).sum()
    fp = tp_p / max(1, E.sum())
    fr = tp_r / max(1, R.sum())
    f1 = 2 * fp * fr / (fp + fr) if fp + fr else 0.0
    wrong = 0
    refs = np.array(ref_for_precision) if ref_for_precision else np.zeros((0, 3))
    for n in est:
        m = refs[:, 2] == n.pitch if len(refs) else np.zeros(0, bool)
        near = m.any() and np.any((refs[m, 0] <= n.start + 0.15) & (refs[m, 1] >= n.start - 0.15))
        wrong += not near
    if est and ref:
        ri = np.array([[s, e] for s, e, _ in ref])
        rh = pretty_midi.note_number_to_hz(np.array([p for _, _, p in ref]))
        ei = np.array([[n.start, max(n.end, n.start + 0.01)] for n in est])
        eh = pretty_midi.note_number_to_hz(np.array([n.pitch for n in est]))
        _, _, of1, _ = mir_eval.transcription.precision_recall_f1_overlap(
            ri, rh, ei, eh, onset_tolerance=0.05, offset_ratio=None)
    else:
        of1 = 0.0
    return np.array([fp, fr, f1, wrong / max(1, len(est)), of1, len(est)])


DRUM_MAP = {36: "kick", 38: "snare", 42: "hihat"}


def drum_score(hits, ref) -> np.ndarray:
    """F1 per type (kick, snare, hihat) and their mean; empty reference types skipped."""
    out = []
    for num, name in DRUM_MAP.items():
        r = np.array(sorted(s for s, _, p in ref if p == num))
        e = np.array(sorted(h["t"] for h in hits if h["type"] == name))
        if len(r) == 0:
            out.append(np.nan)
            continue
        if len(e) == 0:
            out.append(0.0)
            continue
        f, _, _ = mir_eval.onset.f_measure(r, e, window=0.05)
        out.append(f)
    return np.array(out + [np.nanmean(out)])


@functools.lru_cache(None)
def acc_attacks(seed: int) -> np.ndarray:
    """The accompaniment stem's strums (harmony starts snap to them)."""
    return st.attack_times(st._load(_acc_path(seed)))


def voice_rows(seed: int, p: st.Params) -> dict:
    v, t = views(seed), parts_truth(seed)
    dur = v["duration"]
    comp = t.get("comp", []) + t.get("pad", [])
    rows = {
        "bass": line_score(st.line_notes(v["bass"], p.bass)[0], t.get("bass", []), t.get("bass", []), dur),
        "lead": line_score(st.line_notes(v["lead"], p.melody)[0], t.get("melody", []), t.get("melody", []), dur),
        "harmony": line_score(st.chord_notes(v["harmony_events"], st.line_notes(v["bass"], p.bass)[0],
                                             acc_attacks(seed), 0.0, p),
                              comp, comp + t.get("melody", []), dur),
    }
    if t.get("drums"):
        rows["drums"] = drum_score(st.drum_hits_from(v["drums"], p), t["drums"])
    return rows


def evaluate(seeds, p: st.Params) -> dict:
    acc: dict[str, list] = {}
    for s in seeds:
        for k, r in voice_rows(s, p).items():
            acc.setdefault(k, []).append(r)
    return {k: np.nanmean(np.vstack(r), axis=0) for k, r in acc.items()}


def show(title, res):
    print(f"== {title}")
    for k in ("bass", "lead", "harmony"):
        r = res[k]
        print(f"  {k:<8} frame P {r[0]:.3f}  R {r[1]:.3f}  F1 {r[2]:.3f} | wrong-pitch {r[3]:.1%} | "
              f"onset F1 {r[4]:.3f} | {r[5]:.0f} notes/song")
    d = res["drums"]
    print(f"  drums    F1 kick {d[0]:.3f}  snare {d[1]:.3f}  hihat {d[2]:.3f}  mean {d[3]:.3f}")


# ── tuning ────────────────────────────────────────────────────────────────────

SEARCH = {
    # bass line (the melody's settings are set for singing; the bench has none)
    "bass.gate_db": [-50.0, -45.0, -40.0, -35.0, -30.0],
    "bass.voiced_prob": [0.0, 0.1, 0.2, 0.3],
    "bass.smooth_frames": [3, 5, 7, 9],
    "bass.change_frames": [2, 3, 4, 6, 8],
    "bass.onset_split_strength": [0.1, 0.15, 0.25, 0.35, 0.5, 0.7, 2.0],
    "bass.min_note_s": [0.04, 0.06, 0.08, 0.1],
    "bass.bridge_gap_s": [0.0, 0.04, 0.08, 0.12],
    "bass.absorb_short": [True, False],
    # harmony
    "harm_min_amp": [0.2, 0.25, 0.3, 0.35, 0.4, 0.5],
    "harm_min_pitch": [36, 40, 43, 45, 48],
    "harm_min_s": [0.04, 0.06, 0.08, 0.12],
    "harm_fill_amp": [0.15, 0.2, 0.25, 0.3],
    # drums
    "drum_min_strength": [0.05, 0.1, 0.15, 0.25, 0.35],
    "kick_ratio": [1.2, 1.5, 1.8, 2.5, 3.5],
    "snare_ratio": [1.2, 1.5, 1.8, 2.5, 3.5],
    "hat_ratio": [1.2, 1.5, 1.8, 2.5, 3.5],
    "kick_floor": [0.05, 0.1, 0.2, 0.3],
    "snare_floor": [0.05, 0.1, 0.2, 0.3],
    "hat_floor": [0.05, 0.1, 0.2, 0.3],
}
WRONG_CAP = 0.05  # bass: may not trade invented notes for coverage
HARM_WRONG_CAP = 0.10  # harmony (chords have more notes to get wrong)


def objective(res, key) -> float:
    if key.startswith("bass."):
        # Legato (frame F1) and the groove's attacks (onset F1) count equally.
        return (res["bass"][2] + res["bass"][4]) / 2 - 5 * max(0, res["bass"][3] - WRONG_CAP)
    if key.startswith("harm_"):
        return res["harmony"][2] - 5 * max(0, res["harmony"][3] - HARM_WRONG_CAP)
    return res["drums"][3]


def _with(p: st.Params, key: str, value) -> st.Params:
    if key.startswith("bass."):
        return replace(p, bass=replace(p.bass, **{key[5:]: value}))
    return replace(p, **{key: value})


def _get(p: st.Params, key: str):
    return getattr(p.bass, key[5:]) if key.startswith("bass.") else getattr(p, key)


def cmd_tune():
    p = st.Params()
    for rnd in range(2):
        for key, values in SEARCH.items():
            scored = []
            for v in values:
                q = _with(p, key, v)
                scored.append((objective(evaluate(TUNE, q), key), v))
            best = max(scored)
            if _get(p, key) != best[1]:
                print(f"round {rnd}: {key} {_get(p, key)} -> {best[1]}  ({best[0]:.3f})", flush=True)
            p = _with(p, key, best[1])
    changed = {k: _get(p, k) for k in SEARCH if _get(p, k) != _get(st.Params(), k)}
    print("tuned changes:", changed)
    show("tune songs 0-39, tuned", evaluate(TUNE, p))
    show(f"held-out {TEST.start}-{TEST.stop - 1}, defaults", evaluate(TEST, st.Params()))
    show(f"held-out {TEST.start}-{TEST.stop - 1}, tuned", evaluate(TEST, p))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "eval"
    if cmd == "prepare":
        for s in list(TUNE) + list(TEST):
            views(s)
            print("prepared", s, flush=True)
    elif cmd == "eval":
        show(f"held-out {TEST.start}-{TEST.stop - 1}", evaluate(TEST, st.Params()))
    elif cmd == "tune":
        cmd_tune()
