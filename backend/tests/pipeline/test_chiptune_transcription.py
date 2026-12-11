"""The chiptune pipeline: MakeTabs' own transcription, part by part from stems.

Transcription quality is measured by bench/stem_bench.py against generated
songs with an exact answer key. These tests pin the behaviour around it,
on synthetic pitch tracks, spectra and drum envelopes (no audio, no GPU):
how lines become notes, which chord notes are kept, how drums are called, the
chiptune_data shape, and that nothing reaches for another source.
"""

import numpy as np
import pytest

from app.services import chiptune_pipeline, stem_transcriber as st
from app.services.beat_grid import BeatGrid
from app.services.chiptune_builder import MixReference, build_chiptune_data, self_check
from app.services.retired import chiptune_is_retired, tab_is_retired
from app.services.stem_transcriber import (
    DrumView, LineParams, LineTrack, Note, Params, Parts, drum_hits_from, line_notes,
)

FPS = st.FPS
LINE = LineParams()   # the melody's settings


def frames(seconds):
    return int(round(seconds * FPS))


def track(segments, total_s=3.0, onsets=(), level=-6.0):
    """segments: [(start_s, end_s, midi or callable(t)->midi)]; onsets: [(time_s, strength)]."""
    n = frames(total_s)
    midi = np.full(n, np.nan)
    for s, e, p in segments:
        for i in range(frames(s), frames(e)):
            midi[i] = p(i / FPS) if callable(p) else p
    voiced = np.isfinite(midi)
    env = np.zeros(n)
    of = []
    for t, strength in onsets:
        f = frames(t)
        of.append(f)
        env[f + 2] = strength
    return LineTrack(midi, voiced, np.where(voiced, 0.9, 0.0), np.full(n, level), np.array(of, int), env)


# ── lines (melody, bass) ──────────────────────────────────────────────────────

def test_a_held_sung_note_with_vibrato_is_one_legato_note():
    vibrato = lambda t: 64 + 0.35 * np.sin(2 * np.pi * 5.5 * t)  # noqa: E731
    notes, share = line_notes(track([(0.5, 2.0, vibrato)]), LINE)
    assert [n.pitch for n in notes] == [64]
    assert notes[0].start == pytest.approx(0.5, abs=0.02)
    assert notes[0].end == pytest.approx(2.0, abs=0.02)
    assert share == pytest.approx(0.5, abs=0.02)


def test_a_held_pitch_change_starts_a_new_note():
    notes, _ = line_notes(track([(0.5, 1.0, 64), (1.0, 1.5, 67)]), LINE)
    assert [n.pitch for n in notes] == [64, 67]
    assert notes[1].start == pytest.approx(1.0, abs=0.02)


def test_a_brief_wobble_does_not_split_the_note():
    wobble = lambda t: 66 if 1.0 <= t < 1.02 else 64  # noqa: E731  ~2 frames
    notes, _ = line_notes(track([(0.5, 1.5, wobble)]), LINE)
    assert [n.pitch for n in notes] == [64]


def test_a_slide_out_of_a_note_extends_it_instead_of_leaving_a_hole():
    # 64 held, then a 50 ms slide through 66 before the voice stops.
    notes, _ = line_notes(track([(0.5, 1.0, 64), (1.0, 1.05, 66)]), LINE)
    assert [n.pitch for n in notes] == [64]
    assert notes[0].end == pytest.approx(1.05, abs=0.02)
    off, _ = line_notes(track([(0.5, 1.0, 64), (1.0, 1.05, 66)]), LineParams(absorb_short=False))
    assert off[0].end == pytest.approx(1.0, abs=0.02)


def test_a_reattack_on_the_same_pitch_splits_it():
    notes, _ = line_notes(track([(0.5, 1.5, 40)], onsets=[(0.5, 1.0), (1.0, 1.0)]), LINE)
    assert [n.pitch for n in notes] == [40, 40]
    assert notes[1].start == pytest.approx(1.0, abs=0.02)


def test_a_weak_onset_does_not_split():
    notes, _ = line_notes(track([(0.5, 1.5, 40)], onsets=[(1.0, 0.05)]), LINE)
    assert len(notes) == 1


def test_a_rest_ends_the_note_and_isolated_blips_are_dropped():
    notes, _ = line_notes(track([(0.5, 1.0, 60), (1.3, 1.32, 62), (1.6, 2.0, 60)]), LINE)
    assert [n.pitch for n in notes] == [60, 60]


def test_a_tiny_dropout_without_an_attack_is_bridged():
    notes, _ = line_notes(track([(0.5, 1.0, 60), (1.02, 1.5, 60)]), LINE)
    assert len(notes) == 1 and notes[0].end == pytest.approx(1.5, abs=0.02)


def test_quiet_frames_are_silence():
    assert line_notes(track([(0.5, 1.5, 60)], level=-60.0), LINE) == ([], 0.0)


def test_rmvpe_decode_reads_the_peak_bin_and_marks_silence():
    from app.services import rmvpe
    sal = np.zeros((3, 360))
    # Bins are 20 cents apart, starting 1997.38 cents above 10 Hz.
    a4_bin = int(round((1200 * np.log2(440.0 / 10) - 1997.3794084376191) / 20))
    sal[0, a4_bin] = 0.9
    sal[1, a4_bin + 60] = 0.9          # +1200 cents: one octave up
    sal[2, a4_bin] = 0.02              # below the voicing threshold
    hz = rmvpe._decode(sal, threshold=0.03)
    assert hz[0] == pytest.approx(440.0, rel=0.012)
    assert hz[1] == pytest.approx(880.0, rel=0.012)
    assert hz[2] == 0.0


def test_vocal_track_turns_rmvpe_pitch_into_sung_notes(monkeypatch):
    from app.services import rmvpe
    # 1 s of A4 then 1 s of C5, then silence, on RMVPE's 10 ms frames.
    hz = np.concatenate([np.full(100, 440.0), np.full(100, 523.25), np.zeros(100)])
    monkeypatch.setattr(rmvpe, "vocal_f0", lambda y: hz)
    y = 0.3 * np.sin(2 * np.pi * 440.0 * np.arange(3 * st.SR) / st.SR)
    notes, _ = line_notes(st.vocal_track(y, 0.0), st.VOCAL_LINE)
    assert [n.pitch for n in notes] == [69, 72]
    assert notes[1].start == pytest.approx(1.0, abs=0.03)
    assert notes[1].end == pytest.approx(2.0, abs=0.03)
    assert st.vocal_track(np.zeros(1000), 0.0) is None


def test_a_late_pitch_track_note_starts_at_the_attack_heard_in_the_stem():
    # The pitch settles 40 ms after a strong attack: the note starts at the attack.
    notes, _ = line_notes(track([(1.04, 1.6, 64)], onsets=[(1.0, 1.0)]), LINE)
    assert notes[0].start == pytest.approx(1.0, abs=0.015)


def test_snapping_never_pulls_a_note_back_into_the_previous_one():
    a = np.array([0.95])
    out = st.snap_starts([Note(0.5, 1.0, 60, 0.8), Note(1.02, 1.5, 62, 0.8)], a, 0.12, 0.02, monophonic=True)
    assert out[1].start >= out[0].end


def test_a_chord_note_with_no_attack_nearby_keeps_its_start():
    out = st.snap_starts([Note(2.0, 2.5, 60, 0.8)], np.array([1.5, 2.3]), 0.14, 0.0)
    assert out[0].start == 2.0


def test_quiet_chord_notes_on_the_bass_fifth_harmonic_are_dropped():
    bass = [Note(0.0, 2.0, 28, 0.9)]                     # E1
    harmony = [
        Note(0.0, 2.0, 56, 0.35),                         # G#3 = E1 + 28, quiet: leak
        Note(0.0, 2.0, 56 + 12, 0.35),                    # G#4: a played third, other octave
        Note(0.0, 2.0, 40, 0.35),                         # E2 root
    ]
    kept = st.drop_bass_overtones(harmony, bass, 0.5)
    assert [n.pitch for n in kept] == [68, 40]
    loud = st.drop_bass_overtones([Note(0.0, 2.0, 56, 0.9)], bass, 0.5)
    assert [n.pitch for n in loud] == [56]                # a loud one is a played note


def _band(pcs_by_second, total_s=4.0):
    """Band chroma on the transcriber's frames: {second: {pitch class: energy}}."""
    c = np.full((12, frames(total_s)), 0.05)
    for sec, pcs in pcs_by_second.items():
        for pc, e in pcs.items():
            c[pc, frames(sec):frames(sec + 1.0)] = e
    return c


def test_sung_offset_reads_the_steady_part_of_the_note():
    midi = np.full(frames(2.0), np.nan)
    midi[frames(0.0):frames(0.1)] = 60.0                    # scoop
    midi[frames(0.1):frames(1.0)] = 62.4                    # held, 40 cents sharp of D4
    n = len(midi)
    tr = LineTrack(midi, np.isfinite(midi), np.ones(n), np.zeros(n), np.array([], int), np.zeros(n))
    off = st.sung_offset([Note(0.0, 1.0, 62, 0.8)], tr)
    assert off[0] == pytest.approx(0.4, abs=0.01)


def test_an_off_centre_sung_note_takes_the_semitone_band_and_singer_agree_on():
    # The singer uses Eb (pc 3) a lot in tune, D (pc 2) rarely.
    in_tune = [Note(2.0 + 0.3 * i, 2.25 + 0.3 * i, 63, 0.8) for i in range(6)] + [Note(3.9, 3.95, 62, 0.8)]
    notes = [Note(0.0, 0.5, 62, 0.8)] + in_tune             # D4, sung 0.4 sharp: between D and Eb
    offsets = [0.4] + [0.0] * len(in_tune)
    band = _band({0: {3: 1.0, 10: 0.8, 2: 0.2}})            # Eb chord under it
    out = st.settle_sung_semitones(notes, offsets, band, 0.3, 2.0)
    assert out[0].pitch == 63 and out[0].start == 0.0 and out[0].end == 0.5
    assert [n.pitch for n in out[1:]] == [n.pitch for n in in_tune]


def test_a_sung_note_stays_unless_it_is_off_centre_and_both_sources_agree():
    in_tune = [Note(2.0 + 0.3 * i, 2.25 + 0.3 * i, 63, 0.8) for i in range(6)]
    band = _band({0: {3: 1.0, 2: 0.2}})
    near_centre = st.settle_sung_semitones([Note(0.0, 0.5, 62, 0.8)] + in_tune, [0.2] + [0.0] * 6, band, 0.3, 2.0)
    assert near_centre[0].pitch == 62                       # 20 cents off: rounding stands
    band_disagrees = _band({0: {2: 1.0, 3: 0.6}})
    out = st.settle_sung_semitones([Note(0.0, 0.5, 62, 0.8)] + in_tune, [0.4] + [0.0] * 6, band_disagrees, 0.3, 2.0)
    assert out[0].pitch == 62                               # the band plays D: it stays D
    singer_disagrees = [Note(2.0 + 0.3 * i, 2.25 + 0.3 * i, 62, 0.8) for i in range(6)]
    out = st.settle_sung_semitones([Note(0.0, 0.5, 62, 0.8)] + singer_disagrees, [0.4] + [0.0] * 6, band, 0.3, 2.0)
    assert out[0].pitch == 62                               # the singer's key has D, not Eb: it stays
    assert st.settle_sung_semitones([Note(0.0, 0.5, 62, 0.8)], [0.4], None, 0.3, 2.0)[0].pitch == 62


# ── harmony ───────────────────────────────────────────────────────────────────

def test_harmony_keeps_confident_chord_notes_above_the_bass_register():
    events = np.array([
        (0.5, 1.0, 52, 0.8),    # kept
        (0.5, 1.0, 56, 0.6),    # kept
        (0.5, 1.0, 59, 0.1),    # not confident enough
        (0.5, 1.0, 33, 0.9),    # bass register (bleed)
        (1.0, 1.02, 60, 0.9),   # too short
    ])
    notes = st.harmony_notes(events, 0.0, Params())
    assert [(n.start, n.end, n.pitch) for n in notes] == [(0.5, 1.0, 52), (0.5, 1.0, 56)]
    assert notes[0].vel == 0.8


def test_harmony_of_nothing_is_nothing():
    assert st.harmony_notes(np.zeros((0, 4)), 0.0, Params()) == []


def test_a_faint_strum_of_the_chord_fills_the_gap_where_nothing_sounds():
    events = np.array([
        (0.0, 0.2, 46, 0.5),    # Bb2, confident
        (0.2, 0.4, 46, 0.27),   # next strum, faint: nothing else sounds here → fills
        (0.2, 0.4, 61, 0.27),   # faint, but C#4 is never played confidently → stays out
        (0.0, 0.2, 53, 0.25),   # faint F3 under a confident note at the same time → not needed
        (0.0, 0.2, 49, 0.5),
        (2.0, 2.2, 46, 0.25),   # faint Bb2, but the last confident Bb2 is 1.8 s back → stays out
    ])
    notes = st.harmony_notes(events, 0.0, Params())
    assert [(n.start, n.pitch) for n in notes] == [(0.0, 46), (0.0, 49), (0.2, 46)]


def test_a_strum_split_into_fragments_is_one_note_but_a_new_strum_is_not():
    events = np.array([
        (1.00, 1.04, 46, 0.45),   # fragment, joined to the note right after it
        (1.04, 1.20, 46, 0.5),
        (1.20, 1.24, 46, 0.45),   # fragment at a new strum (attack at 1.20): not joined
    ])
    notes = st.harmony_notes(events, 0.0, Params(), attacks=np.array([1.0, 1.2]))
    assert [(n.start, n.end) for n in notes] == [(1.0, 1.2)]


def test_a_restruck_pitch_ends_the_previous_note_of_that_pitch():
    notes = [Note(0.0, 0.3, 46, 0.5), Note(0.2, 0.4, 46, 0.4), Note(0.2, 0.4, 53, 0.4),
             Note(0.21, 0.35, 53, 0.6)]   # same strum twice: one note
    out = st.restrike(notes)
    assert [(n.start, n.end, n.pitch) for n in out] == [(0.0, 0.2, 46), (0.2, 0.4, 46), (0.2, 0.4, 53)]
    assert out[2].vel == 0.6


# ── drums ─────────────────────────────────────────────────────────────────────

def test_a_hit_is_called_by_the_band_that_jumps():
    n = frames(2.0)
    quiet = np.full(n, 0.01)
    kick = quiet.copy()
    kick[frames(0.5):frames(0.5) + 6] = 1.0
    hat = quiet.copy()
    hat[frames(1.0):frames(1.0) + 3] = 1.0
    env = np.zeros(n)
    env[frames(0.5) + 1] = env[frames(1.0) + 1] = 1.0
    view = DrumView(np.array([frames(0.5), frames(1.0)]), env,
                    {"kick": kick, "snare": quiet.copy(), "hihat": hat})
    hits = drum_hits_from(view, Params())
    assert [(round(h["t"], 2), h["type"]) for h in hits] == [(0.5, "kick"), (1.0, "hihat")]


def test_attack_strength_is_read_after_the_backtracked_onset():
    env = np.zeros(20)
    env[7] = 0.8                  # the peak comes a few frames after the onset frame
    assert st._strength(env, 4) == pytest.approx(0.8)
    assert st._strength(env, 15) == 0.0


# ── chiptune_data ─────────────────────────────────────────────────────────────

def reference(seconds=4.0, pcs=(4, 7, 0)):
    n = frames(seconds)
    chroma = np.zeros((12, n))
    for rank, pc in enumerate(pcs):
        chroma[pc] = 1.0 - 0.1 * rank
    return MixReference(np.full((84, n), -10.0), chroma)


def test_chiptune_data_keeps_every_part_with_exact_times():
    parts = Parts(
        melody=[Note(0.513, 0.9, 64, 0.7)],
        harmony=[Note(0.5, 1.5, 55, 0.6), Note(0.5, 1.5, 60, 0.6)],
        bass=[Note(0.5, 0.75, 36, 1.0)],
        drums=[{"t": 0.5, "type": "kick", "vel": 0.9}, {"t": 0.75, "type": "hihat", "vel": 0.4}],
        tuning=0.0, vocal_share=0.4, melody_source="vocals",
    )
    grid = BeatGrid(np.arange(0.0, 4.0, 0.5), duration_s=4.0)
    data = build_chiptune_data(parts, grid, reference())

    assert data["source"] == "transcribed"
    out = {v: [n for s in data["tracks"][v]["sections"] for m in s["measures"] for n in m["notes"]]
           for v in ("melody", "harmony", "bass")}
    assert [(n["t"], n["pitch"], n["vel"]) for n in out["melody"]] == [(0.513, 64, 0.7)]
    assert out["melody"][0]["len"] == pytest.approx(0.387)
    assert sorted(n["pitch"] for n in out["harmony"]) == [55, 60]
    assert [n["pitch"] for n in out["bass"]] == [36]
    drums = data["tracks"]["drums"]["patterns"]
    assert [(d["t"], d["type"]) for d in drums] == [(0.5, "kick"), (0.75, "hihat")]
    assert all(0 <= d["beat"] <= 15 for d in drums)
    assert data["accuracy"]["drum_hits"] == 2 and data["accuracy"]["melody_source"] == "vocals"


def test_self_check_judges_pitch_classes_against_the_recording():
    ref = reference(pcs=(4, 7, 0))                                          # E, G, C strongest
    assert self_check([Note(0.0, 1.0, 64, 1.0)], ref)["supported"] == 1.0   # E
    assert self_check([Note(0.0, 1.0, 66, 1.0)], ref)["supported"] == 0.0   # F#


# ── pipeline ──────────────────────────────────────────────────────────────────

def test_pipeline_downloads_then_builds(monkeypatch):
    calls = []
    monkeypatch.setattr(chiptune_pipeline, "_download_audio", lambda wd, t, a: calls.append("download") or "x.wav")
    monkeypatch.setattr(
        chiptune_pipeline, "build_from_audio",
        lambda audio, dur, on_step, wd: calls.append(("build", audio, dur)) or {"source": "transcribed"},
    )
    out = chiptune_pipeline._run_chiptune_sync("Song", "Band", 180000, lambda s: None)
    assert out == {"source": "transcribed"}
    assert calls == ["download", ("build", "x.wav", 180000)]


def test_build_from_audio_separates_then_transcribes_each_part(monkeypatch):
    from app.services import beat_grid, chiptune_builder

    steps = []
    stems = {s: f"{s}.wav" for s in st.STEMS}
    monkeypatch.setattr(st, "separate", lambda audio, wd: stems)
    monkeypatch.setattr(beat_grid, "build_beat_grid", lambda a, d: BeatGrid(np.arange(0, 4, 0.5), 4.0))
    seen = {}

    def fake_transcribe(audio, given):
        seen["stems"] = given
        return Parts([], [], [], [], 0.0, 0.0, "vocals")

    monkeypatch.setattr(st, "transcribe_stems", fake_transcribe)
    monkeypatch.setattr(chiptune_builder, "mix_reference", lambda a, t: reference())
    data = chiptune_pipeline.build_from_audio("song.wav", 4000, steps.append, "/tmp")
    assert steps == ["separating", "analyzing", "transcribing", "building"]
    assert seen["stems"] == stems
    assert data["source"] == "transcribed"


def test_separation_reports_missing_stems(monkeypatch, tmp_path):
    class Done:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(st.subprocess, "run", lambda *a, **k: Done())
    with pytest.raises(FileNotFoundError):
        st.separate(str(tmp_path / "song.wav"), str(tmp_path))


def test_no_songsterr_client_left_in_the_app():
    import pathlib
    import re
    app_dir = pathlib.Path(chiptune_pipeline.__file__).resolve().parent.parent
    assert not list(app_dir.rglob("songsterr*.py"))
    imports = re.compile(r"^\s*(from|import)\s+.*songsterr", re.IGNORECASE | re.MULTILINE)
    assert [str(p) for p in app_dir.rglob("*.py") if imports.search(p.read_text())] == []
    assert "songsterr.com" not in "".join(p.read_text() for p in app_dir.rglob("*.py"))


# ── retired rows ──────────────────────────────────────────────────────────────

def test_retired_rules():
    assert tab_is_retired("songsterr")
    assert not tab_is_retired("ml") and not tab_is_retired("lacuerda") and not tab_is_retired(None)
    for old in ("2.6.0", "2.8.0", "1.0.0"):
        assert chiptune_is_retired("done", old)
    for current in ("3.0.0", "3.1.0", "3.3.0", "3.4.0", "3.5.0", "12.1.0"):
        assert not chiptune_is_retired("done", current)
    assert not chiptune_is_retired("failed", "2.6.0")
