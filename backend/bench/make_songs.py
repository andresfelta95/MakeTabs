"""Generate ground-truth benchmark songs for the mix transcriber.

Each seed gives a short song (melody + chord comping + bass + drums) written
as MIDI and rendered to WAV with fluidsynth and the FluidR3 GM soundfont.
The MIDI is the exact answer key: every pitched note in it is a note the
transcriber should find, and anything it outputs that is not in the MIDI is
an invented note.

Run inside the backend image:
  docker run --rm -v "$PWD":/app -w /app --entrypoint python \
      compose-maketabs-backend bench/make_songs.py 0 20
"""

import random
import subprocess
import sys
from pathlib import Path

import pretty_midi

OUT = Path(__file__).parent / "songs"
SOUNDFONT = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
SR = 22050

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]

# GM programs (0-based). Picked to span the timbres real songs put in a mix.
MELODY_PROGRAMS = [73, 80, 65, 56, 52, 81, 11, 54]   # flute, square lead, alto sax, trumpet, choir aahs, saw lead, vibraphone, synth voice
COMP_PROGRAMS = [0, 25, 29, 4, 27, 48, 16]           # piano, steel guitar, overdriven gtr, e-piano, clean gtr, strings, organ
BASS_PROGRAMS = [33, 34, 38, 32]                     # finger, pick, synth bass, acoustic


def _scale_notes(root: int, scale: list[int], lo: int, hi: int) -> list[int]:
    return [n for n in range(lo, hi + 1) if (n - root) % 12 in scale]


def _triad(root: int, scale: list[int], degree: int) -> list[int]:
    """Pitch classes of the diatonic triad on `degree` (0-based)."""
    return [(root + scale[(degree + k) % 7]) % 12 for k in (0, 2, 4)]


def make_song(seed: int) -> pretty_midi.PrettyMIDI:
    rng = random.Random(seed)
    root = rng.randrange(12)
    scale = MAJOR if rng.random() < 0.6 else MINOR
    bpm = rng.uniform(70, 160)
    beat = 60.0 / bpm
    bars = rng.randint(8, 16)
    with_drums = rng.random() < 0.7
    with_pad = rng.random() < 0.35
    mel_lo = rng.choice([55, 60, 62, 64])

    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    melody = pretty_midi.Instrument(program=rng.choice(MELODY_PROGRAMS), name="melody")
    comp = pretty_midi.Instrument(program=rng.choice(COMP_PROGRAMS), name="comp")
    bass = pretty_midi.Instrument(program=rng.choice(BASS_PROGRAMS), name="bass")
    drums = pretty_midi.Instrument(program=0, is_drum=True, name="drums")

    pad = pretty_midi.Instrument(program=rng.choice([48, 49, 19, 89, 52]), name="pad")
    progression = rng.choice([[0, 4, 5, 3], [0, 5, 3, 4], [5, 3, 0, 4], [0, 3, 4, 4], [0, 5, 1, 4]])
    mel_pool = _scale_notes(root, scale, mel_lo, mel_lo + 24)
    # "power": distorted power chords (root, fifth, octave from E2-B2) in driving
    # eighths, the rhythm guitar of rock and punk. Weighted so the bench sees a lot of it.
    comp_style = rng.choice(["block", "strum8", "arp", "power", "power"])
    if comp_style == "power":
        comp.program = rng.choice([29, 30])          # overdriven / distortion guitar
    t0 = 0.5  # a little silence first, like a real recording

    prev_mel = rng.choice(mel_pool)
    for bar in range(bars):
        bar_t = t0 + bar * 4 * beat
        degree = progression[bar % len(progression)]
        chord_pcs = _triad(root, scale, degree)

        # Comping: triad voiced in 52..71.
        voicing = sorted(n for n in range(52, 72) if n % 12 in chord_pcs)[:3]
        vel = rng.randint(60, 90)
        if comp_style == "block":
            for half in (0, 2):
                for p in voicing:
                    comp.notes.append(pretty_midi.Note(vel, p, bar_t + half * beat, bar_t + (half + 1.9) * beat))
        elif comp_style == "strum8":
            for e in range(8):
                if rng.random() < 0.15:
                    continue
                s = bar_t + e * beat / 2
                for k, p in enumerate(voicing):
                    comp.notes.append(pretty_midi.Note(vel - 10 * (e % 2), p, s + k * 0.012, s + beat / 2 * 0.9))
        elif comp_style == "power":
            r = min(n for n in range(40, 52) if n % 12 == chord_pcs[0])
            chord = [r, r + 7, r + 12]
            muted = rng.random() < 0.5                    # palm-muted chugs vs ringing eighths
            for e in range(8):
                s = bar_t + e * beat / 2
                length = beat / 2 * (0.45 if muted else 0.92)
                for p in chord:
                    comp.notes.append(pretty_midi.Note(vel + 15, p, s, s + length))
        else:  # arpeggio
            seq = voicing + [voicing[1]]
            for e in range(8):
                s = bar_t + e * beat / 2
                comp.notes.append(pretty_midi.Note(vel, seq[e % 4], s, s + beat / 2 * 0.95))

        # Bass: root in 33..52, quarters or eighths.
        bass_root = min(n for n in range(33, 53) if n % 12 == chord_pcs[0])
        step = rng.choice([1.0, 0.5])
        k = 0.0
        while k < 4:
            p = bass_root if rng.random() < 0.75 else bass_root + 7
            bass.notes.append(pretty_midi.Note(rng.randint(80, 105), p, bar_t + k * beat, bar_t + (k + step * 0.9) * beat))
            k += step

        # Melody: stepwise-ish line with rests, on 8th/quarter/half values.
        k = 0.0
        while k < 4:
            dur = rng.choice([0.5, 0.5, 1.0, 1.0, 1.5, 2.0])
            dur = min(dur, 4 - k)
            if rng.random() < 0.2:
                k += dur
                continue
            idx = mel_pool.index(prev_mel) + rng.choice([-2, -1, -1, 0, 1, 1, 2, 3, -3])
            idx = max(0, min(len(mel_pool) - 1, idx))
            # Lean towards chord tones on strong beats.
            if k in (0.0, 2.0) and mel_pool[idx] % 12 not in chord_pcs:
                idx = min(len(mel_pool) - 1, idx + 1)
            prev_mel = mel_pool[idx]
            melody.notes.append(pretty_midi.Note(rng.randint(85, 115), prev_mel, bar_t + k * beat, bar_t + (k + dur * 0.92) * beat))
            k += dur

        # Pad: chord tones held for the whole bar, above the comping.
        if with_pad:
            pv = rng.randint(45, 70)
            for p in sorted(n for n in range(64, 80) if n % 12 in chord_pcs)[:2]:
                pad.notes.append(pretty_midi.Note(pv, p, bar_t, bar_t + 4 * beat * 0.97))

        # Drums: kick 1&3, snare 2&4, closed hats on 8ths.
        for b in range(4 if with_drums else 0):
            s = bar_t + b * beat
            drums.notes.append(pretty_midi.Note(100, 36 if b % 2 == 0 else 38, s, s + 0.1))
            for h in (0, 0.5):
                drums.notes.append(pretty_midi.Note(70, 42, s + h * beat, s + h * beat + 0.05))

    pm.instruments.extend([melody, comp, bass, drums] + ([pad] if with_pad else []))
    return pm


def render(seed: int) -> Path:
    OUT.mkdir(exist_ok=True)
    mid = OUT / f"song_{seed:02d}.mid"
    wav = OUT / f"song_{seed:02d}.wav"
    make_song(seed).write(str(mid))
    subprocess.run(
        ["fluidsynth", "-ni", "-g", "0.6", "-r", str(SR), "-F", str(wav), SOUNDFONT, str(mid)],
        check=True, capture_output=True,
    )
    return wav


if __name__ == "__main__":
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    end = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    for s in range(start, end):
        print("rendered", render(s))
