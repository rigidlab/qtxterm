"""Instance names: which qtxterm window runs which cron jobs.

Several qtxterm processes can be open at once, all reading one `cron.json`.
Each job names the instance that runs it, and each name is held by at most one
live process through a lock file - so a job fires once, in the window you
chose, however many windows are open.

A window started without `--name` asks for `default`. One that cannot get its
name (another window already holds it) still opens, but runs no jobs: it would
otherwise be a second copy of the same scheduler.

Jobs do not move when their window closes. They wait until a window with that
name starts again, rather than running somewhere nobody picked.
"""

from __future__ import annotations

import re
from pathlib import Path

import platformdirs
from PySide6.QtCore import QLockFile

DEFAULT_INSTANCE = "default"

# Letters, digits, dot, dash and underscore: the name goes into a file name,
# and onto a command line where spaces and quotes are the usual way to get it
# wrong.
_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class InstanceNameError(ValueError):
    """A name that cannot be used, with a reason worth showing."""


def validate_instance_name(name: str) -> str:
    """`name` stripped, or InstanceNameError saying what is wrong with it."""
    name = name.strip()
    if not _NAME_PATTERN.fullmatch(name):
        raise InstanceNameError(
            f"{name!r} is not a usable instance name: use 1-64 letters, digits, "
            "'.', '-' or '_', starting with a letter or digit"
        )
    return name


def same_instance(a: str, b: str) -> bool:
    """Names compare without case.

    The lock is a file, and on Windows and macOS `Trading` and `trading` are
    the same file - so they must be the same instance everywhere else too.
    """
    return a.casefold() == b.casefold()


def default_lock_dir() -> Path:
    return Path(platformdirs.user_config_dir("qtxterm", appauthor=False)) / "instances"


def claim_instance(name: str, lock_dir: Path | None = None) -> QLockFile | None:
    """Hold `name` for this process, or None if a live process already does.

    Keep the returned lock referenced for as long as the name should be held;
    it is released when the object is destroyed or the process exits.

    A lock left by a crashed process is reclaimed: QLockFile records the PID
    and treats a lock whose process is gone as stale.
    """
    directory = lock_dir or default_lock_dir()
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / f"{name.casefold()}.lock"))
    # 0 turns off the age-based staleness. The default (30s) would let a
    # second window take the name from one that has simply been open for
    # longer than that. A dead process is still detected by PID.
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return None
    return lock
