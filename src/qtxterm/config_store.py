"""Shared file handling for the JSON config stores.

`PresetStore` and `CronStore` are the same problem twice: a list of
dataclasses in one JSON file under the user's config dir, edited by dialogs
that address entries by index. This holds the parts that are identical - the
atomic write, and picking up a file a *second qtxterm instance* has written.

On the second instance: each process loads its config once at launch and
keeps it in memory, so without this a job added in one window is invisible to
the other, and the next save from the stale window writes its old list over
the new one. Polling closes most of that gap - see `reload_if_changed`.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QObject, Signal

# What we compare to decide the file changed under us: its bytes. An
# (mtime, size) stamp misses an edit of the same length saved within one tick
# of the filesystem clock - "0 2 * * *" becoming "0 3 * * *" - and these files
# are a few KB, read at most once a minute, so comparing the content costs
# nothing worth saving. None means "no file".
_Content = bytes | None


class ConfigStore(QObject):
    """A JSON list on disk, reloaded when another process rewrites it.

    Subclasses own the shape of the payload (`_apply_payload` /
    `_build_payload`) and what an absent file means (`_apply_missing`); this
    class owns the bytes.
    """

    changed = Signal()

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self._content: _Content = None
        self._suspended = 0

    # -- subclass hooks ----------------------------------------------------

    def _apply_payload(self, raw: list) -> None:
        raise NotImplementedError

    def _build_payload(self) -> list:
        raise NotImplementedError

    def _apply_missing(self) -> None:
        """Called by load() when the file does not exist yet."""
        raise NotImplementedError

    # -- file handling -----------------------------------------------------

    def load(self) -> None:
        # One read for both the parse and the comparison: reading, then
        # stamping separately, would miss a write landing in between.
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            self._content = None
            self._apply_missing()
            return
        self._apply_payload(json.loads(content.decode("utf-8")))
        self._content = content

    def save(self) -> None:
        """Write the whole file, atomically, and announce it.

        Atomically because another instance may be polling this exact file:
        a plain write is visible in its truncated middle, and the reader gets
        a JSONDecodeError instead of a config. `os.replace` means a reader
        sees either the old file or the new one.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not write_text: on Windows that turns "\n" into "\r\n", and
        # what is remembered here must be exactly what is on disk.
        content = json.dumps(self._build_payload(), indent=2).encode("utf-8")
        temp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            temp.write_bytes(content)
            os.replace(temp, self.path)
        except OSError:
            temp.unlink(missing_ok=True)
            raise
        self._content = content
        self.changed.emit()

    def reload_if_changed(self) -> bool:
        """Re-read if another process has rewritten the file. Did we reload?

        Cheap enough to call on a timer: a read of a few KB, and a parse
        only when the bytes differ from the last ones read or written here. Callers get `changed` exactly as if the edit had been
        made here, so every menu and sidebar already knows what to do with it.

        Never raises. A file that is unreadable *now* - mid-write by an older
        qtxterm without the atomic save, half-synced by a cloud drive, or
        hand-edited into invalid JSON - leaves the in-memory list alone and
        is retried on the next poll. Throwing from a timer would take out the
        window over a file that is very likely fine a second later.
        """
        if self._suspended:
            return False
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            # Deleted out from under us. Keeping what we have is the kinder
            # reading: the file coming back is a reload, and until then the
            # user's presets do not evaporate mid-session.
            self._content = None
            return False
        except OSError:
            # Locked or mid-sync: try again next poll.
            return False
        if content == self._content:
            return False
        try:
            raw = json.loads(content.decode("utf-8"))
        except ValueError:
            return False
        # Remembered only on success, so a failed parse is retried rather
        # than remembered as done.
        self._apply_payload(raw)
        self._content = content
        self.changed.emit()
        return True

    def suspend_reload(self) -> None:
        """Hold off reloads while an editor is open over this store.

        The editors address entries by index (`update(index, ...)`), and a
        modal dialog still runs the event loop, so a poll landing mid-edit
        would shift the list under the open form and save the user's changes
        onto whichever entry inherited that index. Counted rather than a
        flag, because more than one editor can be open over one store.
        """
        self._suspended += 1

    def resume_reload(self) -> None:
        self._suspended = max(0, self._suspended - 1)

    @contextmanager
    def reload_suspended(self):
        self.suspend_reload()
        try:
            yield
        finally:
            self.resume_reload()
