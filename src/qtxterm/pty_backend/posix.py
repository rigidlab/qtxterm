from __future__ import annotations

import os
import threading

from ptyprocess import PtyProcessUnicode

from qtxterm.pty_backend.base import PtySession

# What xterm.js emulates. Set even when inherited: started from a desktop
# launcher there is no TERM at all, and started from another terminal it
# describes that one (tmux, kitty), not ours.
_TERMINAL_ENV = {"TERM": "xterm-256color", "COLORTERM": "truecolor"}


class PosixPtySession(PtySession):
    """PTY backend for Linux/macOS, backed by openpty via ptyprocess."""

    def __init__(self) -> None:
        super().__init__()
        self._process: PtyProcessUnicode | None = None
        self._reader_thread: threading.Thread | None = None

    def start(
        self,
        command: list[str],
        cols: int,
        rows: int,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        base_env = os.environ if env is None else env
        self._process = PtyProcessUnicode.spawn(
            command,
            cwd=cwd,
            env={**base_env, **_TERMINAL_ENV},
            dimensions=(rows, cols),
        )
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()

    def _read_loop(self) -> None:
        assert self._process is not None
        while not self._stop_reading.is_set():
            try:
                data = self._process.read(4096)
            except EOFError:
                break
            if not data:
                break
            self._emit_from_reader(self.output_ready, data)
        exit_code = (
            self._process.exitstatus if self._process.exitstatus is not None else 0
        )
        self._emit_from_reader(self.exited, exit_code)

    def write(self, data: str) -> None:
        if self._process is not None and self._process.isalive():
            self._process.write(data)

    def resize(self, cols: int, rows: int) -> None:
        if self._process is not None and self._process.isalive():
            self._process.setwinsize(rows, cols)

    def close(self) -> None:
        self._stop_reading.set()
        if self._process is not None and self._process.isalive():
            self._process.terminate(force=True)
        self._await_reader()
        self._release_terminal()

    def _release_terminal(self) -> None:
        """Close our end of the terminal now, not when Python forgets us.

        Something may hold on to a closed pane for a long time, and there is
        a system-wide limit on terminals. Not PtyProcess.close(), which sleeps
        first - as its __del__ would, on whichever thread that runs.
        """
        if self._process is None or self._process.closed:
            return
        if self._reader_thread is not None and self._reader_thread.is_alive():
            return  # Still reading from it; left to __del__ as a last resort.
        self._process.fileobj.close()
        self._process.closed = True

    @property
    def is_alive(self) -> bool:
        return self._process is not None and self._process.isalive()
