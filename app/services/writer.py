"""Single-writer lock: a process-wide re-entrant lock plus an OS file lock in the
checkpoint directory, so CLI commands and the server never write concurrently."""

from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path


class WriterLockTimeout(RuntimeError):
    pass


def _lock_file(fh) -> bool:
    fh.seek(0)
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl  # pragma: no cover - non-Windows

    try:  # pragma: no cover
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:  # pragma: no cover
        return False


def _unlock_file(fh) -> None:
    fh.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    else:  # pragma: no cover
        import fcntl

        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


class WriterLock:
    def __init__(self, lock_path: Path):
        self.path = Path(lock_path)
        self._lock = threading.RLock()
        self._depth = 0
        self._fh = None

    @contextmanager
    def hold(self, timeout: float = 15.0):
        if not self._lock.acquire(timeout=timeout):
            raise WriterLockTimeout("timed out waiting for the writer lock")
        try:
            if self._depth == 0:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fh = open(self.path, "a+b")
                deadline = time.monotonic() + timeout
                while not _lock_file(fh):
                    if time.monotonic() > deadline:
                        fh.close()
                        raise WriterLockTimeout("another process holds the AURA writer lock")
                    time.sleep(0.05)
                self._fh = fh
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
                if self._depth == 0 and self._fh is not None:
                    _unlock_file(self._fh)
                    self._fh.close()
                    self._fh = None
        finally:
            self._lock.release()


class ProcessLock:
    """Held for the lifetime of the server process (run.py) to refuse a second server."""

    def __init__(self, lock_path: Path):
        self.path = Path(lock_path)
        self._fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        if not _lock_file(fh):
            fh.close()
            return False
        self._fh = fh
        return True
