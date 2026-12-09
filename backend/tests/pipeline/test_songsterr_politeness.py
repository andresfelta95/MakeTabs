"""Songsterr rate limits: cache, spacing, and never an ML fallback on a 429."""

import json
import os
import time

import httpx
import pytest
import respx

from app.services import songsterr_client as sc
from app.services.songsterr_client import SongsterrClient, SongsterrRateLimited

SONG = 484192
PAGE = f"https://www.songsterr.com/a/wsa/tab-s{SONG}"
SEARCH = "https://www.songsterr.com/api/search"
CDN = "https://d3d3l6a6rcgkaf.cloudfront.net"
CDN2 = "https://dqsljvtekg760.cloudfront.net"

STATE = {"meta": {"current": {
    "songId": SONG, "revisionId": 77, "image": "img-1", "artist": "Pxndx", "title": "Song",
    "tracks": [
        {"partId": 0, "hash": "g", "instrument": "Electric Guitar", "instrumentId": 29, "name": "Guitar",
         "tuning": [64, 59, 55, 50, 45, 40], "isGuitar": True},
        {"partId": 1, "hash": "v", "instrument": "Voice", "instrumentId": 54, "name": "Vocals",
         "tuning": [], "isVocalTrack": True},
    ],
}}}
PAGE_HTML = f'<html><script id="state" type="application/json">{json.dumps(STATE)}</script></html>'
TRACK_JSON = {"measures": [{"signature": [4, 4], "voices": [{"beats": [
    {"duration": [1, 4], "notes": [{"string": 0, "fret": 3}]},
]}]}], "automations": {"tempo": [{"bpm": 150}]}}


def track_url(base, part=0):
    return f"{base}/{SONG}/77/img-1/{part}.json"


# ── client ────────────────────────────────────────────────────────────────────


@respx.mock
def test_tab_page_429_raises_rate_limited():
    respx.get(PAGE).mock(return_value=httpx.Response(429))
    with SongsterrClient() as c, pytest.raises(SongsterrRateLimited) as e:
        c.get_state_meta(SONG)
    assert "try again" in str(e.value).lower()


@respx.mock
def test_search_429_raises_rate_limited_instead_of_no_match():
    respx.get(SEARCH).mock(return_value=httpx.Response(429))
    with SongsterrClient() as c, pytest.raises(SongsterrRateLimited):
        c.search("Pxndx", "Song")


@respx.mock
def test_other_page_errors_are_still_not_found():
    respx.get(PAGE).mock(return_value=httpx.Response(404))
    with SongsterrClient() as c, pytest.raises(sc.SongsterrNotFound):
        c.get_state_meta(SONG)


@respx.mock
def test_metadata_is_cached_and_reused():
    route = respx.get(PAGE).mock(return_value=httpx.Response(200, text=PAGE_HTML))
    with SongsterrClient() as c:
        first = c.get_state_meta(SONG)
        second = c.get_state_meta(SONG)
    assert route.call_count == 1
    assert second == first
    assert second.tracks[0].is_guitar and second.tracks[1].is_vocal


@respx.mock
def test_stale_metadata_is_refreshed_but_used_when_rate_limited(songsterr_sandbox):
    route = respx.get(PAGE).mock(return_value=httpx.Response(200, text=PAGE_HTML))
    with SongsterrClient() as c:
        c.get_state_meta(SONG)
    # Age the cache past the TTL.
    meta = songsterr_sandbox / f"meta-{SONG}.json"
    old = time.time() - sc.META_TTL - 60
    os.utime(meta, (old, old))

    route.mock(return_value=httpx.Response(429))
    with SongsterrClient() as c:
        song = c.get_state_meta(SONG)
    assert route.call_count == 2  # it did try to refresh
    assert song.revision_id == 77  # and fell back to the stale copy


@respx.mock
def test_track_data_is_cached_forever():
    route = respx.get(track_url(CDN)).mock(return_value=httpx.Response(200, json=TRACK_JSON))
    with SongsterrClient() as c:
        a = c.get_track_data(SONG, 77, "img-1", 0)
        b = c.get_track_data(SONG, 77, "img-1", 0)
    assert a == b == TRACK_JSON
    assert route.call_count == 1


@respx.mock
def test_track_data_429_raises_rate_limited():
    respx.get(track_url(CDN)).mock(return_value=httpx.Response(429))
    respx.get(track_url(CDN2)).mock(return_value=httpx.Response(403))
    with SongsterrClient() as c, pytest.raises(SongsterrRateLimited):
        c.get_track_data(SONG, 77, "img-1", 0)


def test_tab_page_requests_are_spaced(monkeypatch):
    monkeypatch.setattr(sc, "PAGE_MIN_INTERVAL", 10.0)
    sleeps = []
    clock = [1000.0]

    def fake_sleep(s):
        sleeps.append(s)
        clock[0] += s

    monkeypatch.setattr(sc.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(sc.time, "sleep", fake_sleep)
    sc._wait_for_page_slot()
    clock[0] += 3.0
    sc._wait_for_page_slot()
    assert sleeps == [pytest.approx(7.0)]


# ── pipelines: a 429 must fail the job, never fall back to ML ────────────────


def _search_ok():
    respx.get(SEARCH).mock(return_value=httpx.Response(200, json=[
        {"songId": SONG, "artist": "Pxndx", "title": "Song",
         "tracks": [{"instrument": "Electric Guitar", "isEmpty": False}]},
    ]))


@respx.mock
def test_tab_pipeline_fails_on_rate_limit_without_ml(monkeypatch):
    from app.services import audio_pipeline

    def no_ml(*a, **k):
        raise AssertionError("ML fallback must not run on a Songsterr rate limit")

    monkeypatch.setattr(audio_pipeline, "_download_audio", no_ml)
    _search_ok()
    respx.get(PAGE).mock(return_value=httpx.Response(429))

    with pytest.raises(SongsterrRateLimited):
        audio_pipeline._run_pipeline_sync("Song", "Pxndx", 200000, lambda step: None, None)


@respx.mock
def test_chiptune_pipeline_fails_on_rate_limit_without_ml(monkeypatch):
    from app.services import chiptune_pipeline

    def no_ml(*a, **k):
        raise AssertionError("ML fallback must not run on a Songsterr rate limit")

    monkeypatch.setattr(chiptune_pipeline, "_download_audio", no_ml)
    _search_ok()
    respx.get(PAGE).mock(return_value=httpx.Response(200, text=PAGE_HTML))
    respx.get(track_url(CDN, 0)).mock(return_value=httpx.Response(429))
    respx.get(track_url(CDN2, 0)).mock(return_value=httpx.Response(429))

    with pytest.raises(SongsterrRateLimited):
        chiptune_pipeline._run_chiptune_sync("Song", "Pxndx", 200000, lambda step: None)


@respx.mock
def test_no_songsterr_match_still_falls_back_to_ml(monkeypatch):
    from app.services import audio_pipeline

    called = []

    def fake_ml(work_dir, title, artist):
        called.append(title)
        raise RuntimeError("stop after proving the fallback ran")

    monkeypatch.setattr(audio_pipeline, "_download_audio", fake_ml)
    respx.get(SEARCH).mock(return_value=httpx.Response(200, json=[]))

    try:
        audio_pipeline._run_pipeline_sync("Unknown", "Nobody", 200000, lambda step: None, None)
    except Exception:
        pass
    assert called == ["Unknown"]
