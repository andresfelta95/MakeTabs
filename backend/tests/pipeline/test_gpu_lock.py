"""The graphics card lock shared with 8bitify, tested against a second real process."""

import fcntl
import logging
import select
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest

from app.services import audio_pipeline
from app.services import gpu_lock as gpu_lock_module
from app.services.beat_grid import BeatGrid
from app.services.gpu_lock import gpu_lock

BACKEND = Path(__file__).resolve().parents[2]

# Says "locked" once it holds the lock, then keeps it until its stdin closes.
HOLDER = """
import sys
from app.services.gpu_lock import gpu_lock
print("started", flush=True)
with gpu_lock():
    print("locked", flush=True)
    sys.stdin.read()
"""


@pytest.fixture
def lock_file(tmp_path, monkeypatch):
    path = tmp_path / "gpu.lock"
    monkeypatch.setenv("GPU_LOCK_FILE", str(path))
    return path


@pytest.fixture
def other_process(lock_file):
    procs = []

    def start():
        proc = subprocess.Popen(
            [sys.executable, "-c", HOLDER], cwd=BACKEND, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0
        )
        procs.append(proc)
        assert says(proc) == b"started\n"
        return proc

    yield start
    for proc in procs:
        proc.kill()
        proc.wait()


def says(proc, timeout=20) -> bytes | None:
    """The process's next line, or None if it stays quiet."""
    ready, _, _ = select.select([proc.stdout], [], [], timeout)
    return proc.stdout.readline() if ready else None


def is_locked(path) -> bool:
    with open(path) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def test_a_second_process_waits_until_the_first_releases(other_process):
    first = other_process()
    assert says(first) == b"locked\n"
    second = other_process()
    assert says(second, timeout=1) is None  # waiting

    first.stdin.close()  # the first leaves its block
    assert says(second) == b"locked\n"


def test_a_crashed_holder_frees_the_lock(other_process, lock_file):
    holder = other_process()
    assert says(holder) == b"locked\n"
    assert is_locked(lock_file)
    holder.kill()
    holder.wait()
    with gpu_lock():
        assert is_locked(lock_file)
    assert not is_locked(lock_file)


def test_it_gives_up_when_nobody_lets_go(other_process, lock_file, monkeypatch):
    monkeypatch.setattr(gpu_lock_module, "MAX_WAIT_S", 0.2)
    monkeypatch.setattr(gpu_lock_module, "POLL_S", 0.05)
    assert says(other_process()) == b"locked\n"
    with pytest.raises(gpu_lock_module.GpuBusy, match="try again later"):
        with gpu_lock():
            pytest.fail("got the lock")


def test_an_error_inside_the_block_frees_the_lock(lock_file):
    with pytest.raises(ValueError):
        with gpu_lock():
            assert is_locked(lock_file)
            raise ValueError
    assert not is_locked(lock_file)


def test_a_missing_directory_warns_once_and_carries_on(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("GPU_LOCK_FILE", str(tmp_path / "nope" / "gpu.lock"))
    monkeypatch.setattr(gpu_lock_module, "_warned", False)
    ran = 0
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            with gpu_lock():
                ran += 1
    assert ran == 2
    assert len(caplog.records) == 1
    assert not (tmp_path / "nope").exists()


def test_the_pipeline_holds_it_for_separation_and_transcription_only(monkeypatch):
    held = False
    seen = {}

    @contextmanager
    def fake_lock():
        nonlocal held
        held = True
        try:
            yield
        finally:
            held = False

    def step(name, result):
        def run(*args):
            seen[name] = held
            return result
        return run

    monkeypatch.setattr(audio_pipeline, "gpu_lock", fake_lock)
    monkeypatch.setattr(audio_pipeline, "_try_lacuerda", lambda *a: None)
    monkeypatch.setattr(audio_pipeline, "_download_audio", step("download", "a.wav"))
    monkeypatch.setattr(audio_pipeline, "_separate_guitar", step("separate", "g.wav"))
    monkeypatch.setattr(audio_pipeline, "_has_guitar_energy", step("detect", True))
    monkeypatch.setattr("app.services.beat_grid.build_beat_grid", step("beats", BeatGrid(np.arange(0, 4, 0.5), 4.0)))
    monkeypatch.setattr(audio_pipeline, "_transcribe", step("transcribe", []))

    result = audio_pipeline._run_pipeline_sync("Song", "Band", 4000, lambda s: None, None)

    assert result["source"] == "ml" and result["tab_data"]["bpm"] == 120.0
    assert seen == {"download": False, "separate": True, "detect": False, "beats": False, "transcribe": True}
