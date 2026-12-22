"""_download_audio: YouTube's occasional 403s are retried; no network here."""

from pathlib import Path

import pytest
import yt_dlp

from app.services import audio_pipeline

FORBIDDEN = yt_dlp.utils.DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")


class FakeYouTube:
    """Fails `failures` times, leaving a partial file behind, then writes the WAV."""

    def __init__(self):
        self.failures = 0
        self.error: Exception | None = FORBIDDEN
        self.calls: list[tuple[list[str], list[str]]] = []  # (queries, files already there)
        self.waits: list[float] = []


@pytest.fixture
def youtube(monkeypatch):
    fake = FakeYouTube()

    class FakeYDL:
        def __init__(self, opts):
            self.dir = Path(opts["outtmpl"]).parent

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def download(self, queries):
            fake.calls.append((queries, sorted(p.name for p in self.dir.iterdir())))
            if len(fake.calls) > fake.failures:
                (self.dir / "audio.wav").write_bytes(b"RIFF")
                return
            (self.dir / "audio.m4a.part").write_bytes(b"half")
            if fake.error:
                raise fake.error

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(audio_pipeline.time, "sleep", fake.waits.append)
    return fake


def test_a_working_download_runs_once_without_waiting(youtube, tmp_path):
    assert audio_pipeline._download_audio(str(tmp_path), "Song", "Band") == str(tmp_path / "audio.wav")
    assert youtube.calls == [(["ytsearch1:Band - Song official audio"], [])]
    assert youtube.waits == []


def test_a_403_is_retried_from_a_clean_folder_with_growing_waits(youtube, tmp_path):
    youtube.failures = 3
    (tmp_path / "keep.txt").write_text("not ours")
    assert audio_pipeline._download_audio(str(tmp_path), "Song", "Band") == str(tmp_path / "audio.wav")
    assert [files for _, files in youtube.calls] == [["keep.txt"]] * 4
    assert len(youtube.waits) == 3 and youtube.waits == sorted(set(youtube.waits))


def test_it_gives_up_after_four_attempts_with_a_readable_message(youtube, tmp_path):
    youtube.failures = 99
    with pytest.raises(RuntimeError) as err:
        audio_pipeline._download_audio(str(tmp_path), "Song", "Band")
    assert len(youtube.calls) == 4 and len(youtube.waits) == 3
    assert "try again" in str(err.value)
    assert "403" not in str(err.value) and "ERROR" not in str(err.value)
    assert list(tmp_path.iterdir()) == []


def test_a_download_that_leaves_no_wav_is_retried_too(youtube, tmp_path):
    youtube.failures, youtube.error = 1, None
    audio_pipeline._download_audio(str(tmp_path), "Song", "Band")
    assert len(youtube.calls) == 2


def test_separation_reads_demucs_output_as_utf8(monkeypatch, tmp_path):
    seen = {}

    class Failed:
        returncode = 1
        stderr = "out of memory"

    monkeypatch.setattr(audio_pipeline.subprocess, "run", lambda *a, **k: seen.update(k) or Failed())
    with pytest.raises(RuntimeError, match="out of memory"):
        audio_pipeline._separate_guitar(str(tmp_path), "a.wav")
    assert (seen["encoding"], seen["errors"]) == ("utf-8", "replace")
