"""
Turn a chord sheet aligned to the recording's beats into MakeTabs output:

  - tab_data: a strummed rhythm-guitar part on the 16-slot grid, a bass line
    (accompaniment), and the human chord sheet itself for display;
  - a WAV render of that part (FluidSynth, via tab_audio_renderer);
  - chiptune harmony (arpeggios) and bass voices on the shared BeatGrid.

Conventions (same as the rest of MakeTabs): strings are 1–6 from low E to
high e; a measure is 4 beats × 4 slots; durations are in slots.
"""

from __future__ import annotations

import io

from app.services.chordsheet import QUALITIES, Chord, ChordSheet

SLOTS_PER_BEAT = 4
BEATS_PER_BAR = 4
MEASURES_PER_SECTION = 4
STANDARD_TUNING = ["E", "A", "D", "G", "B", "e"]
OPEN_STRING_MIDI = {1: 40, 2: 45, 3: 50, 4: 55, 5: 59, 6: 64}

# Open shapes: frets low E → high e, None = string not played.
_OPEN: dict[tuple[int, str], list[int | None]] = {
    (0, "maj"): [None, 3, 2, 0, 1, 0],
    (2, "maj"): [None, None, 0, 2, 3, 2],
    (4, "maj"): [0, 2, 2, 1, 0, 0],
    (7, "maj"): [3, 2, 0, 0, 0, 3],
    (9, "maj"): [None, 0, 2, 2, 2, 0],
    (2, "min"): [None, None, 0, 2, 3, 1],
    (4, "min"): [0, 2, 2, 0, 0, 0],
    (9, "min"): [None, 0, 2, 2, 1, 0],
    (0, "7"): [None, 3, 2, 3, 1, 0],
    (2, "7"): [None, None, 0, 2, 1, 2],
    (4, "7"): [0, 2, 0, 1, 0, 0],
    (7, "7"): [3, 2, 0, 0, 0, 1],
    (9, "7"): [None, 0, 2, 0, 2, 0],
    (11, "7"): [None, 2, 1, 2, 0, 2],
    (9, "m7"): [None, 0, 2, 0, 1, 0],
    (4, "m7"): [0, 2, 0, 0, 0, 0],
    (2, "m7"): [None, None, 0, 2, 1, 1],
    (0, "maj7"): [None, 3, 2, 0, 0, 0],
    (5, "maj7"): [None, None, 3, 2, 1, 0],
    (2, "sus4"): [None, None, 0, 2, 3, 3],
    (9, "sus4"): [None, 0, 2, 2, 3, 0],
    (2, "sus2"): [None, None, 0, 2, 3, 0],
    (9, "sus2"): [None, 0, 2, 2, 0, 0],
}
# Movable barre shapes, offsets from the barre fret.
_E_SHAPE = {
    "maj": [0, 2, 2, 1, 0, 0], "min": [0, 2, 2, 0, 0, 0], "7": [0, 2, 0, 1, 0, 0],
    "m7": [0, 2, 0, 0, 0, 0], "sus4": [0, 2, 2, 2, 0, 0],
}
_A_SHAPE = {
    "maj": [None, 0, 2, 2, 2, 0], "min": [None, 0, 2, 2, 1, 0], "7": [None, 0, 2, 0, 2, 0],
    "m7": [None, 0, 2, 0, 1, 0], "maj7": [None, 0, 2, 1, 2, 0], "sus4": [None, 0, 2, 2, 3, 0],
    "sus2": [None, 0, 2, 2, 0, 0], "dim": [None, 0, 1, 2, 1, None], "m7b5": [None, 0, 1, 0, 1, None],
    "aug": [None, 0, 3, 2, 2, None],
}


def voicing(chord: Chord) -> list[tuple[int, int]]:
    """[(string 1–6, fret)] for a playable shape of `chord`."""
    shape = _OPEN.get((chord.root, chord.quality))
    if shape is None:
        e_fret = (chord.root - 4) % 12 or 12
        a_fret = (chord.root - 9) % 12 or 12
        options = []
        if chord.quality in _E_SHAPE:
            options.append((e_fret, _E_SHAPE[chord.quality]))
        if chord.quality in _A_SHAPE:
            options.append((a_fret, _A_SHAPE[chord.quality]))
        if not options:  # unknown quality: fall back to the triad family
            base = "min" if 3 in [(t - chord.root) % 12 for t in chord.tones] else "maj"
            options = [(e_fret, _E_SHAPE[base]), (a_fret, _A_SHAPE[base])]
        fret, offsets = min(options, key=lambda o: o[0])
        shape = [None if o is None else fret + o for o in offsets]
    return [(i + 1, f) for i, f in enumerate(shape) if f is not None]


def _bass_pitch(pc: int) -> int:
    return 40 + (pc - 4) % 12  # E2..D#3


def _chunk_sections(measures: list[dict], prefix: str = "Bars") -> list[dict]:
    sections = []
    for i in range(0, len(measures), MEASURES_PER_SECTION):
        chunk = measures[i : i + MEASURES_PER_SECTION]
        sections.append({"name": f"{prefix} {i + 1}–{i + len(chunk)}", "measures": chunk})
    return sections or [{"name": f"{prefix} 1", "measures": [{"notes": []}]}]


def beat_labels_with_offset(labels: list[Chord | None], offset: int) -> list[Chord | None]:
    return [None] * offset + list(labels)


def build_tab_data(
    sheet: ChordSheet,
    labels: list[Chord | None],
    bpm: float,
    source: dict,
) -> dict:
    """Rhythm guitar (strummed shapes) + bass + the chord sheet, on a constant-BPM grid."""
    n_measures = max(1, -(-len(labels) // BEATS_PER_BAR))
    measures = [{"notes": []} for _ in range(n_measures)]
    beat_s = 60.0 / bpm
    bass: list[dict] = []

    for i, chord in enumerate(labels):
        if chord is None:
            continue
        m, beat_in_bar = divmod(i, BEATS_PER_BAR)
        slot = beat_in_bar * SLOTS_PER_BEAT
        shape = voicing(chord)
        changed = i == 0 or labels[i - 1] != chord
        # Down-strum on every beat; an up-strum of the top strings on the "and".
        for string, fret in shape:
            measures[m]["notes"].append({"string": string, "fret": fret, "beat": slot, "duration": 2})
        for string, fret in shape[-3:]:
            measures[m]["notes"].append({"string": string, "fret": fret, "beat": slot + 2, "duration": 2})
        bass_pc = chord.bass if (chord.bass is not None and changed) else chord.root
        bass.append({"t": round(i * beat_s, 4), "p": _bass_pitch(bass_pc), "d": round(beat_s * 0.85, 3)})

    return {
        "tuning": STANDARD_TUNING,
        "bpm": round(bpm, 1),
        "guitars": [{"name": "Rhythm guitar (chords from La Cuerda)", "sections": _chunk_sections(measures)}],
        "accompaniment": [{"kind": "bass", "name": "Bass", "notes": bass}] if bass else [],
        "chord_sheet": sheet.to_display(),
        "source_info": source,
    }


def build_midi_bytes(tab_data: dict) -> bytes:
    """MIDI of the rhythm guitar (strummed, string by string) and the bass."""
    import mido

    ppq = 480
    bpm = float(tab_data["bpm"])
    mid = mido.MidiFile(ticks_per_beat=ppq)
    events: list[tuple[int, int, mido.Message]] = []  # (tick, order, msg)

    tempo = mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0)
    slot_ticks = ppq // SLOTS_PER_BEAT
    measure_ticks = slot_ticks * SLOTS_PER_BEAT * BEATS_PER_BAR

    m_index = 0
    for section in tab_data["guitars"][0]["sections"]:
        for measure in section["measures"]:
            by_slot: dict[int, list[dict]] = {}
            for n in measure["notes"]:
                by_slot.setdefault(n["beat"], []).append(n)
            for slot, notes in by_slot.items():
                up = slot % SLOTS_PER_BEAT != 0
                ordered = sorted(notes, key=lambda n: n["string"], reverse=up)
                base = m_index * measure_ticks + slot * slot_ticks
                for k, n in enumerate(ordered):
                    pitch = OPEN_STRING_MIDI[n["string"]] + n["fret"]
                    on = base + k * 12  # ~12 ms strum spread at 120 BPM
                    off = base + n["duration"] * slot_ticks - 10
                    vel = 70 if up else 92
                    events.append((on, 1, mido.Message("note_on", channel=0, note=pitch, velocity=vel)))
                    events.append((max(on + 1, off), 0, mido.Message("note_off", channel=0, note=pitch, velocity=0)))
            m_index += 1

    for acc in tab_data.get("accompaniment", []):
        for n in acc["notes"]:
            on = round(n["t"] * bpm / 60 * ppq)
            off = on + max(1, round(n["d"] * bpm / 60 * ppq))
            events.append((on, 1, mido.Message("note_on", channel=1, note=n["p"], velocity=96)))
            events.append((off, 0, mido.Message("note_off", channel=1, note=n["p"], velocity=0)))

    track = mido.MidiTrack()
    track.append(tempo)
    track.append(mido.Message("program_change", channel=0, program=25, time=0))  # steel acoustic
    track.append(mido.Message("program_change", channel=1, program=33, time=0))  # finger bass
    now = 0
    for tick, _, msg in sorted(events, key=lambda e: (e[0], e[1])):
        track.append(msg.copy(time=tick - now))
        now = tick
    mid.tracks.append(track)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def chiptune_harmony_and_bass(
    labels: list[Chord | None], total_measures: int
) -> tuple[list[dict], list[dict]]:
    """Arpeggiated harmony (eighth notes) and a root/fifth bass, one beat per grid beat."""
    n_measures = max(total_measures, -(-len(labels) // BEATS_PER_BAR), 1)
    harmony = [{"notes": []} for _ in range(n_measures)]
    bass = [{"notes": []} for _ in range(n_measures)]
    for i, chord in enumerate(labels):
        if chord is None:
            continue
        m, beat_in_bar = divmod(i, BEATS_PER_BAR)
        if m >= n_measures:
            break
        slot = beat_in_bar * SLOTS_PER_BEAT
        iv = QUALITIES[chord.quality]
        root = 57 + (chord.root - 9) % 12  # A3..G#4, the chiptune harmony register
        third, fifth = root + iv[1], root + iv[2]
        arp = [root, fifth, third, fifth] if beat_in_bar % 2 == 0 else [root + 12, fifth, third, fifth]
        harmony[m]["notes"].append({"pitch": arp[0], "beat": slot, "dur": 2})
        harmony[m]["notes"].append({"pitch": arp[1], "beat": slot + 2, "dur": 2})
        b_root = 36 + chord.root % 12
        b_pitch = b_root + 7 if beat_in_bar == 2 else b_root
        bass[m]["notes"].append({"pitch": b_pitch, "beat": slot, "dur": 3})
    return _chunk_sections(harmony, "Section"), _chunk_sections(bass, "Section")
