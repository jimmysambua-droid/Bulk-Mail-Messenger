"""Stops two copies of the backend from using one data folder and sending the same job twice."""

import os
from pathlib import Path
from typing import IO

if os.name == "nt":
    import msvcrt

    def _lock(file: IO) -> None:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(file: IO) -> None:
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


class AlreadyRunning(Exception):
    pass


class InstanceLock:
    """Held while the process lives. The operating system releases it even after a crash."""

    def __init__(self, data_dir: Path):
        self._file = open(data_dir / "app.lock", "a+")  # noqa: SIM115
        try:
            self._file.seek(0)
            _lock(self._file)
        except OSError as error:
            self._file.close()
            raise AlreadyRunning from error

    def release(self) -> None:
        self._file.close()
