"""
One GPU job at a time across apps.

MakeTabs and 8bitify share one 6 GB graphics card, which cannot hold two
Demucs runs. Both take an exclusive flock on the same file (a directory
mounted into both containers). The kernel releases it when the holder exits,
so a crash never leaves the card locked.
"""

import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

_warned = False

MAX_WAIT_S = 2 * 60 * 60  # a long 8bitify song holds the card for about 25 minutes
POLL_S = 0.5


class GpuBusy(RuntimeError):
    """Nobody let go of the card in time. The text is shown to the user."""


@contextmanager
def gpu_lock():
    """Hold the shared GPU lock, waiting for it if needed. Blocking: call it off the event loop.
    GpuBusy after MAX_WAIT_S."""
    global _warned
    path = Path(os.getenv("GPU_LOCK_FILE") or "/gpu-lock/gpu.lock")
    if not path.parent.is_dir():
        if not _warned:
            _warned = True
            logger.warning("%s does not exist: running without the shared GPU lock", path.parent)
        yield
        return

    import fcntl  # Linux only, like the container; the rest of the app imports anywhere

    # Read-only is enough for flock, and works whichever user created the file.
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o666)
    try:
        deadline = time.monotonic() + MAX_WAIT_S
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise GpuBusy("Other songs are being made right now. Please try again later.") from None
                time.sleep(POLL_S)
        yield
    finally:
        os.close(fd)
