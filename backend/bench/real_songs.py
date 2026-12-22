"""Run the production chiptune path on real recordings and render them to listen to.

For each song: the recording (cached in .diag_cache/, downloaded with yt-dlp
the first time) goes through chiptune_pipeline.build_from_audio, exactly as
in production. Reported per song:

  supported   self-check: share of note-time whose pitch is present in the audio
  coverage    self-check: share of tonal moments whose main pitch class is played
  chroma hit  independent check: share of note-time whose pitch class is among
              the recording's 3 strongest chroma bins at that moment
              (octave-free, so it does not judge octaves)

Renders, under bench/listen/:
  <song>_chip.mp3     the chiptune alone, synthesized like the web player
  <song>_overlay.mp3  left: the recording, right: the chiptune (same clock)

Run:  bench/dock.sh bench/real_songs.py
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.chiptune_pipeline import _download_audio, build_from_audio  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".diag_cache"
LISTEN = Path(__file__).parent / "listen"
SR = 44100

SONGS = [
    ("Green Day", "Basket Case"),
    ("Green Day", "American Idiot"),
    ("Green Day", "Boulevard of Broken Dreams"),
    ("Sum 41", "Walking Disaster"),
    ("Sum 41", "In Too Deep"),
    ("blink-182", "All the Small Things"),
    ("The Offspring", "Self Esteem"),
    ("Weezer", "Buddy Holly"),
]

# Same levels and envelope as ChiptunePlayer.tsx.
_GAIN = {"triangle": 0.32, "sawtooth": 0.12, "pulse": 0.24, "square": 0.22}


def _slug(artist, title):
    return f"{artist}_{title}".lower().replace(" ", "_")


def _recording(artist, title) -> Path:
    wav = CACHE / f"{_slug(artist, title)}.wav"
    if not wav.exists():
        CACHE.mkdir(exist_ok=True)
        tmp = CACHE / "_dl"
        tmp.mkdir(exist_ok=True)
        Path(_download_audio(str(tmp), title, artist)).rename(wav)
    return wav


def _notes(data):
    for voice, track in data["tracks"].items():
        if voice == "drums":
            continue
        for sec in track["sections"]:
            for m in sec["measures"]:
                for n in m["notes"]:
                    yield track["waveform"], n


def _polyblep(ph: np.ndarray, dt: float) -> np.ndarray:
    """Band-limiting correction at waveform jumps (like Web Audio oscillators,
    which are band-limited; naive square/saw waves alias and sound harsh)."""
    out = np.zeros_like(ph)
    a = ph < dt
    t = ph[a] / dt
    out[a] = 2 * t - t * t - 1
    b = ph > 1 - dt
    t = (ph[b] - 1) / dt
    out[b] = t * t + 2 * t + 1
    return out


def _tone(wave: str, f: float, t: np.ndarray) -> np.ndarray:
    dt = f / SR
    ph = (f * t) % 1.0
    if wave == "sawtooth":
        return 2.0 * ph - 1.0 - _polyblep(ph, dt)
    if wave == "triangle":
        return 4.0 * np.abs(ph - 0.5) - 1.0
    duty = 0.25 if wave == "pulse" else 0.5
    x = np.where(ph < duty, 1.0, -1.0)
    return x + _polyblep(ph, dt) - _polyblep((ph + 1 - duty) % 1.0, dt)


def _drum(kind: str, vel: float, rng) -> np.ndarray:
    """Same recipes as playDrum in ChiptunePlayer.tsx."""
    if kind == "kick":
        t = np.arange(int(0.3 * SR)) / SR
        f = 45 + 105 * np.exp(-t / 0.03)
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.09)
        return x * 0.9 * vel
    if kind == "snare":
        t = np.arange(int(0.18 * SR)) / SR
        noise = np.diff(rng.uniform(-1, 1, len(t) + 1))          # brighter than white
        body = np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.03)
        return (noise * 0.5 * np.exp(-t / 0.05) + body * 0.4) * 0.6 * vel
    t = np.arange(int(0.06 * SR)) / SR
    noise = np.diff(rng.uniform(-1, 1, len(t) + 2), n=2)
    return noise * 0.12 * np.exp(-t / 0.015) * vel


def synth(data, duration_s: float, drums: bool = True) -> np.ndarray:
    rng = np.random.default_rng(0)
    out = np.zeros(int((duration_s + 2) * SR), dtype=np.float32)

    def add(i0, seg):
        seg = seg[: max(0, len(out) - i0)]
        out[i0:i0 + len(seg)] += seg.astype(np.float32)

    for wave, n in _notes(data):
        dur = max(n["len"], 0.05)
        f = 440.0 * 2 ** ((n["pitch"] - 69) / 12)
        t = np.arange(int((dur + 0.02) * SR)) / SR
        attack, release = min(0.01, dur * 0.25), min(0.09, dur * 0.5)
        env = np.clip(np.minimum(t / max(attack, 1e-4), (dur - t) / max(release, 1e-4)), 0, 1)
        g = _GAIN[wave] * (0.45 + 0.55 * n.get("vel", 1.0))
        add(int(n["t"] * SR), _tone(wave, f, t) * env * g)
    if drums:
        for h in data["tracks"]["drums"]["patterns"]:
            if "t" in h:
                add(int(h["t"] * SR), _drum(h["type"], h.get("vel", 1.0), rng))
    # Master bus like the player: fixed gain into a gentle limiter.
    ref = float(np.percentile(np.abs(out), 99.5)) or 1.0
    return np.tanh(out / ref * 0.6) * 0.9


def continuity(data, duration_s: float) -> dict:
    """Per voice: share of the song it is sounding, and median note length."""
    out = {}
    for v in ("melody", "harmony", "bass"):
        ns = [n for s in data["tracks"][v]["sections"] for m in s["measures"] for n in m["notes"]]
        frames = np.zeros(int(duration_s * 100) + 1, bool)
        for n in ns:
            frames[int(n["t"] * 100):int((n["t"] + n["len"]) * 100) + 1] = True
        out[v] = (len(ns), round(float(frames.mean()), 2),
                  round(float(np.median([n["len"] for n in ns])) if ns else 0.0, 2))
    out["drums"] = len(data["tracks"]["drums"]["patterns"])
    return out


def stems_for(wav: Path) -> dict[str, str]:
    """Demucs once per song, cached under bench/stems/."""
    from app.services.stem_transcriber import DEMUCS_MODEL, STEMS, separate
    work = Path(__file__).parent / "stems" / wav.stem
    base = work / "demucs_out" / DEMUCS_MODEL / wav.stem
    if not all((base / f"{s}.wav").exists() for s in STEMS):
        work.mkdir(parents=True, exist_ok=True)
        return separate(str(wav), str(work))
    return {s: str(base / f"{s}.wav") for s in STEMS}


def chroma_hit(data, wav: Path) -> float:
    import librosa
    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    hop = 512
    chroma = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(y), sr=sr, hop_length=hop)
    top3 = np.argsort(chroma, axis=0)[-3:]
    hit = tot = 0
    for _, n in _notes(data):
        f0, f1 = int(n["t"] * sr / hop), int((n["t"] + n["len"]) * sr / hop) + 1
        f1 = min(f1, chroma.shape[1])
        for f in range(f0, f1):
            tot += 1
            hit += (n["pitch"] % 12) in top3[:, f]
    return hit / tot if tot else 0.0


def _mp3(path: Path, audio: np.ndarray):
    import soundfile as sf
    wav = path.with_suffix(".wav")
    sf.write(wav, audio, SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "160k", str(path)], check=True)
    wav.unlink()


def main(only: str | None = None):
    import librosa
    LISTEN.mkdir(exist_ok=True)
    rows = []
    for artist, title in SONGS:
        slug = _slug(artist, title)
        if only and only not in slug:
            continue
        wav = _recording(artist, title)
        y, _ = librosa.load(str(wav), sr=SR, mono=True)
        dur = len(y) / SR
        t0 = time.time()
        stems = stems_for(wav)
        t1 = time.time()
        data = build_from_audio(str(wav), int(dur * 1000), stems=stems)
        took = time.time() - t1
        (LISTEN / f"{slug}.json").write_text(json.dumps(data))
        hit = chroma_hit(data, wav)
        acc = data["accuracy"]
        chip = synth(data, dur)
        _mp3(LISTEN / f"{slug}_chip.mp3", chip)
        n = min(len(chip), len(y))
        rec = y[:n] / (np.abs(y).max() or 1.0) * 0.8
        _mp3(LISTEN / f"{slug}_overlay.mp3", np.stack([rec, chip[:n]], axis=1))
        cont = continuity(data, dur)
        rows.append((slug, acc["supported"], acc["coverage"], hit, cont, took))
        print(f"{slug:<40} supported {acc['supported']:.3f}  coverage {acc['coverage']:.3f}  "
              f"chroma-hit {hit:.3f}  {took:.0f}s (+{t1 - t0:.0f}s separation)", flush=True)
        print(f"    (notes, share of song sounding, median length s): {cont}", flush=True)
    if rows:
        print(f"{'MEAN':<40} supported {np.mean([r[1] for r in rows]):.3f}  "
              f"coverage {np.mean([r[2] for r in rows]):.3f}  chroma-hit {np.mean([r[3] for r in rows]):.3f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
