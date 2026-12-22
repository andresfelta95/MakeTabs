"""
One GPU job at a time across apps.

MakeTabs and 8bitify share one 6 GB graphics card, which cannot hold two
Demucs runs. Both take an exclusive flock on the same file (a directory
mounted into both containers). The kernel releases it when the holder exits,
so a crash never leaves the card locked.
"""

import logging
import os
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

_warned = False


@contextmanager
def gpu_lock():
    """Hold the shared GPU lock, waiting for it if needed. Blocking: call it off the event loop."""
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
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)
