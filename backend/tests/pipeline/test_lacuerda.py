"""La Cuerda: client rules, chord-sheet parsing, alignment to audio, builders, pipeline order.

Fixtures are synthetic pages written in La Cuerda's markup, not copies of real
transcriptions.
"""

import httpx
import numpy as np
import pytest
import respx

from app.services import chord_align, chordsheet, lacuerda_build
from app.services import lacuerda_client as lc
from app.services.chordsheet import parse_chord

ARTIST_PAGE = """<ul>
<li id='r000' lcd='R-1'><a href="otra_cancion">Otra Canción <em>acordes</em></A></li>
<li id='r001' lcd='TR-21'><a href="solo_por_tenerte">Sólo por tenerte <em>acordes</em></A></li>
<li id='r002' lcd='R-1'><a href="en_mis_suenios">En mis sueños <em>acordes</em></A></li>
</ul>"""

SONG_V2 = """<html><div id=tH1>Sólo por tenerte <em>Sin Animo de Lucro</em></div>
<div id=t_body><PRE>Hola, esta es mi versión.

Intro: <A>G</A>  <A>Bm</A>  <A>C</A>  <A>Cm</A>

<div></div><A>G</A>                       <A>Bm</A>
La noche que yo te conocí
<div></div>                      <A>C</A>
sentí que me iba a morir

CORO :
<div></div><A>G</A>       <A>D</A>         <A>C</A>             <A>D7</A>
Solo por tenerte esperaría un poco más,

<em>e ---||-------3-2-------0---------3---</em>
<em>B ---||-----3-----3---3---1---1-4-----</em>
<em>G ---||---0---------0-------0---------</em>
<em>D ---||-------------------------------</em>
<em>A ---||---------2-------3-------3-----</em>
<em>E ---||-3-----------------------------</em>
</PRE></div></html>"""

BASE = lc.BASE


# ── names & chords ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name,slug", [
    ("Sin Ánimo de Lucro", "sin_animo_de_lucro"),
    ("En mis sueños", "en_mis_suenios"),
    ("Los Prisioneros", "los_prisioneros"),
    ("Café Tacvba", "cafe_tacvba"),
    ("Guns N' Roses", "guns_n_roses"),
])
def test_slugify(name, slug):
    assert lc.slugify(name) == slug


def test_title_match_ignores_accents_case_and_version_suffix():
    assert lc.title_score("Solo por Tenerte - Acústica", "Sólo por tenerte") == 1.0
    assert lc.title_score("Hotel California - 2013 Remaster", "Hotel California") == 1.0
    assert lc.title_score("Solo por Tenerte", "Otra Canción") < 0.5


@pytest.mark.parametrize("token,root,quality,bass", [
    ("G", 7, "maj", None), ("Bm", 11, "min", None), ("C#m7", 1, "m7", None),
    ("D7", 2, "7", None), ("Cmaj7", 0, "maj7", None), ("Asus4", 9, "sus4", None),
    ("Bb", 10, "maj", None), ("G/B", 7, "maj", 11), ("F#dim", 6, "dim", None),
    ("Sol", 7, "maj", None), ("Lam", 9, "min", None), ("Re7", 2, "7", None),
    ("Sim7", 11, "m7", None), ("Fa#m", 6, "min", None),
])
def test_parse_chord(token, root, quality, bass):
    c = parse_chord(token)
    assert (c.root, c.quality, c.bass) == (root, quality, bass)


@pytest.mark.parametrize("token", ["noche", "Hola", "La", "x2", "CORO"])
def test_words_that_are_not_chords(token):
    # "La" alone is the Latin name for A — accepted as a chord only inside <A> tags,
    # because plain-text parsing needs a whole line of chords.
    c = parse_chord(token)
    assert c is None or token == "La"


# ── sheet parsing ─────────────────────────────────────────────────────────────


def test_parse_la_cuerda_markup():
    sheet = chordsheet.parse(lc.extract_body(SONG_V2), markup=True)
    names = [s.name for s in sheet.sections]
    assert names[0] == "Intro" and "Coro" in names
    seq = [c.label for c in sheet.chords_in_order()]
    assert seq == ["G", "Bm", "C", "Cm", "G", "Bm", "C", "G", "D", "C", "D7"]
    assert {c.key for c in sheet.vocabulary()} == {"7:maj", "11:min", "0:maj", "0:min", "2:maj", "2:7"}

    lines = [it for s in sheet.sections for it in s.items if isinstance(it, chordsheet.SheetLine)]
    verse = next(l for l in lines if l.lyric and l.lyric.startswith("La noche"))
    assert [t.chord.label for t in verse.chords] == ["G", "Bm"]
    # "G" + 23 spaces: the chord keeps the column it was written at, over its syllable.
    assert verse.chords[1].col == 24

    tabs = [it for s in sheet.sections for it in s.items if isinstance(it, chordsheet.TabBlock)]
    assert len(tabs) == 1 and len(tabs[0].rows) == 6 and tabs[0].rows[0].startswith("e ")

    display = sheet.to_display()
    assert display[0]["items"][1]["kind"] == "line"
    assert any(it["kind"] == "tab" for sec in display for it in sec["items"])


def test_parse_plain_text_sheet():
    text = "Verso:\nAm        F\nEsta es la letra\nC   G\nOtra línea\n"
    sheet = chordsheet.parse(text, markup=False)
    assert [c.label for c in sheet.chords_in_order()] == ["Am", "F", "C", "G"]
    lines = [it for s in sheet.sections for it in s.items if isinstance(it, chordsheet.SheetLine)]
    assert lines[0].lyric == "Esta es la letra"


# ── client ────────────────────────────────────────────────────────────────────


def test_artist_page_versions_follow_ranking():
    songs = lc.parse_artist_page(ARTIST_PAGE)
    song = next(s for s in songs if s.slug == "solo_por_tenerte")
    assert song.title == "Sólo por tenerte" and song.kinds == "TR" and song.ranking == [2, 1]
    urls = [v.url for v in lc.versions_for("sin_animo_de_lucro", song)]
    assert urls == [
        f"{BASE}/sin_animo_de_lucro/solo_por_tenerte-2.shtml",
        f"{BASE}/sin_animo_de_lucro/solo_por_tenerte.shtml",
    ]


def test_spacing_can_never_go_below_the_agreement(monkeypatch):
    monkeypatch.setenv("LACUERDA_MIN_INTERVAL", "1")
    assert lc.min_interval() == 5.0
    monkeypatch.setenv("LACUERDA_MIN_INTERVAL", "8")
    assert lc.min_interval() == 8.0


def test_disabled_makes_no_requests():
    with respx.mock(assert_all_called=False) as router:
        route = router.get(url__startswith=BASE)
        with lc.LaCuerdaClient() as c, pytest.raises(lc.LaCuerdaUnavailable):
            c.artist_songs("sin_animo_de_lucro")
        assert route.call_count == 0


@respx.mock
def test_find_and_fetch_with_spacing_and_cache(monkeypatch, lacuerda_sandbox):
    monkeypatch.setenv("LACUERDA_ENABLED", "true")
    artist = respx.get(f"{BASE}/sin_animo_de_lucro/").mock(return_value=httpx.Response(200, text=ARTIST_PAGE))
    page = respx.get(f"{BASE}/sin_animo_de_lucro/solo_por_tenerte-2.shtml").mock(
        return_value=httpx.Response(200, text=SONG_V2)
    )
    from app.services.lacuerda_source import find_sheet

    hit = find_sheet("Solo por Tenerte - Acústica", "Sin Animo De Lucro")
    assert hit is not None and hit.page.version == 2
    assert hit.source_info(transpose=10)["transpose"] == -2
    assert artist.call_count == 1 and page.call_count == 1
    assert lacuerda_sandbox == [5.0, 5.0]  # every network request waited its 5 s slot

    # Second time: served from the cache, no requests, no waiting.
    again = find_sheet("Solo por Tenerte", "Sin Animo De Lucro")
    assert again is not None
    assert artist.call_count == 1 and page.call_count == 1 and len(lacuerda_sandbox) == 2


@respx.mock
def test_unknown_artist_falls_back_to_search(monkeypatch):
    monkeypatch.setenv("LACUERDA_ENABLED", "true")
    respx.get(f"{BASE}/pxndx/").mock(return_value=httpx.Response(404))
    respx.get(f"{BASE}/busca.php").mock(
        return_value=httpx.Response(200, text='<td><a href="/panda/">Panda</A></td>')
    )
    respx.get(f"{BASE}/panda/").mock(return_value=httpx.Response(200, text=ARTIST_PAGE))
    with lc.LaCuerdaClient() as c:
        found = c.find_song("PXNDX", "En mis sueños")
    assert found is not None and found[0] == "panda" and found[1].slug == "en_mis_suenios"


@respx.mock
def test_server_errors_are_unavailable_not_missing(monkeypatch):
    monkeypatch.setenv("LACUERDA_ENABLED", "true")
    respx.get(f"{BASE}/x/").mock(return_value=httpx.Response(503))
    with lc.LaCuerdaClient() as c, pytest.raises(lc.LaCuerdaUnavailable):
        c.artist_songs("x")


# ── alignment ─────────────────────────────────────────────────────────────────

SR = 22050
BPM = 120.0


def _render(progression: list[str], beats_per_chord: int = 4, seconds_per_beat: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    """Synthetic recording: each chord's tones as decaying sawtooth-ish partials, plus beat clicks."""
    chunks = []
    t = np.arange(int(SR * seconds_per_beat)) / SR
    for name in progression:
        chord = parse_chord(name)
        for _ in range(beats_per_chord):
            sig = np.zeros_like(t)
            for pc in chord.tones:
                f0 = 220.0 * 2 ** (((pc - 9) % 12) / 12)
                for h in (1, 2, 3):
                    sig += np.sin(2 * np.pi * f0 * h * t) / h
            sig *= np.exp(-t * 2.0)
            chunks.append(sig)
    y = np.concatenate(chunks).astype(np.float32)
    y /= np.max(np.abs(y))
    beats = np.arange(len(progression) * beats_per_chord) * seconds_per_beat
    return y, beats


def _accuracy(labels, progression, beats_per_chord=4):
    want = [parse_chord(n).key for n in progression for _ in range(beats_per_chord)]
    got = [l.key if l else None for l in labels]
    return sum(a == b for a, b in zip(want, got)) / len(want)


def test_alignment_finds_the_chords_on_the_right_beats():
    progression = ["C", "G", "Am", "F"] * 3
    y, beats = _render(progression)
    result = chord_align.align(chord_align.beat_chroma(y, SR, beats), [parse_chord(c) for c in ["C", "G", "Am", "F"]])
    assert result.transpose == 0
    assert _accuracy(result.labels, progression) >= 0.85


def test_alignment_detects_a_sheet_written_in_another_key():
    progression = ["C", "G", "Am", "F"] * 3
    y, beats = _render(progression)
    sheet_in_d = [parse_chord(c) for c in ["D", "A", "Bm", "G"]]  # same song, two semitones up
    result = chord_align.align(chord_align.beat_chroma(y, SR, beats), sheet_in_d)
    assert result.transpose == 10  # −2 semitones
    assert _accuracy(result.labels, progression) >= 0.85


def test_downbeat_offset_puts_changes_on_bar_starts():
    C, G = parse_chord("C"), parse_chord("G")
    labels = [C, C, G, G, G, G, C, C, C, C]  # changes at beats 2 and 6
    assert chord_align.downbeat_offset(labels) == 2


# ── builders ──────────────────────────────────────────────────────────────────


def test_voicings_are_playable_shapes():
    for name in ["C", "G", "Am", "F", "Bm", "C#m7", "Eb", "D7", "Bbmaj7", "F#dim", "Asus4"]:
        shape = lacuerda_build.voicing(parse_chord(name))
        assert 3 <= len(shape) <= 6
        assert all(1 <= s <= 6 and 0 <= f <= 15 for s, f in shape)
        pcs = {(lacuerda_build.OPEN_STRING_MIDI[s] + f) % 12 for s, f in shape}
        assert pcs <= set(parse_chord(name).tones), name


def test_build_tab_data_shape_and_audio():
    sheet = chordsheet.parse(lc.extract_body(SONG_V2), markup=True)
    G, D = parse_chord("G"), parse_chord("D")
    labels = [None, None] + [G] * 4 + [D] * 4
    tab = lacuerda_build.build_tab_data(sheet, labels, 100.0, {"name": "La Cuerda", "url": "u"})
    assert tab["bpm"] == 100.0 and tab["tuning"] == ["E", "A", "D", "G", "B", "e"]
    notes = [n for s in tab["guitars"][0]["sections"] for m in s["measures"] for n in m["notes"]]
    assert notes and all(0 <= n["beat"] <= 15 and 1 <= n["string"] <= 6 for n in notes)
    assert len(tab["accompaniment"][0]["notes"]) == 8
    assert tab["chord_sheet"] and tab["source_info"]["name"] == "La Cuerda"
    midi = lacuerda_build.build_midi_bytes(tab)
    assert midi[:4] == b"MThd"


def test_chiptune_voices_follow_the_chords():
    Am = parse_chord("Am")
    harmony, bass = lacuerda_build.chiptune_harmony_and_bass([Am] * 8, total_measures=2)
    h = [n for s in harmony for m in s["measures"] for n in m["notes"]]
    b = [n for s in bass for m in s["measures"] for n in m["notes"]]
    assert {n["pitch"] % 12 for n in h} <= {9, 0, 4}
    assert {n["pitch"] % 12 for n in b} <= {9, 4}
    assert len(b) == 8 and all(0 <= n["beat"] <= 15 for n in h + b)


# ── pipeline order ────────────────────────────────────────────────────────────


def test_songsterr_limited_but_la_cuerda_has_it(monkeypatch):
    from app.services import audio_pipeline
    from app.services.songsterr_client import SongsterrRateLimited

    def limited(*a, **k):
        raise SongsterrRateLimited("tab page")

    monkeypatch.setattr(audio_pipeline, "_try_songsterr", limited)
    monkeypatch.setattr(
        audio_pipeline, "_try_lacuerda",
        lambda *a, **k: {"has_guitar": True, "tab_data": {"bpm": 90}, "source": "lacuerda"},
    )
    monkeypatch.setattr(audio_pipeline, "_download_audio", lambda *a: pytest.fail("ML must not run"))
    result = audio_pipeline._run_pipeline_sync("Song", "Artist", 1000, lambda s: None, None)
    assert result["source"] == "lacuerda"


def test_songsterr_limited_and_no_la_cuerda_still_fails(monkeypatch):
    from app.services import audio_pipeline
    from app.services.songsterr_client import SongsterrRateLimited

    monkeypatch.setattr(audio_pipeline, "_try_songsterr", lambda *a, **k: (_ for _ in ()).throw(SongsterrRateLimited()))
    monkeypatch.setattr(audio_pipeline, "_try_lacuerda", lambda *a, **k: None)
    monkeypatch.setattr(audio_pipeline, "_download_audio", lambda *a: pytest.fail("ML must not run"))
    with pytest.raises(SongsterrRateLimited):
        audio_pipeline._run_pipeline_sync("Song", "Artist", 1000, lambda s: None, None)


def test_songsterr_result_wins_over_la_cuerda(monkeypatch):
    from app.services import audio_pipeline

    monkeypatch.setattr(audio_pipeline, "_try_songsterr", lambda *a, **k: {"source": "songsterr"})
    monkeypatch.setattr(audio_pipeline, "_try_lacuerda", lambda *a, **k: pytest.fail("not needed"))
    assert audio_pipeline._run_pipeline_sync("S", "A", 1000, lambda s: None, None)["source"] == "songsterr"
