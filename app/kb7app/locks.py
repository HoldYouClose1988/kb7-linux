"""Cross-process locks so the window and the service never interleave traffic.

"control": feature-report sequences (select + read, write + verify).
"stream":  interface 1 traffic (lighting frames, widget values, background upload).
"""
from __future__ import annotations

import contextlib
import fcntl
import os

from .config import STATE_DIR


def _path(name: str) -> str:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return str(STATE_DIR / f"{name}.lock")


@contextlib.contextmanager
def hold(name: str, wait: bool = True):
    """Hold the named lock. With wait=False, yields False at once if it is busy."""
    fd = os.open(_path(name), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
