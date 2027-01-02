from __future__ import annotations

import os
import threading

from ptyprocess import PtyProcessUnicode

from qtxterm.pty_backend.base import PtySession

# What xterm.js emulates. Set even when inherited: started from a desktop
# launcher there is no TERM at all, and started from another terminal it
# describes that one (tmux, kitty), not ours.
_TERMINAL_ENV = {"TERM": "xterm-256color", "COLORTERM": "truecolor"}

# How often to look for the exit of a program whose terminal is already shut.
_EXIT_POLL_S = 0.02

# Reported when the system will not say how the program ended. Not 0: that
# means success, and closes the pane.
_UNKNOWN_EXIT = -1


class _Process(PtyProcessUnicode):
    """A PtyProcess that two threads may ask whether it is alive.

    The system tells only one caller how a process ended. In the original,
    a second thread asking at that moment gets a PtyProcessError, and asking
    after the terminal has shut blocks until the program ends, which can be
    long after.
    """

    def __init__(self, pid: int, fd: int) -> None:
        super().__init__(pid, fd)
        self._wait_lock = threading.Lock()

    def isalive(self) -> bool:
        # Never held for long: WNOHANG makes waitpid return at once.
        with self._wait_lock:
            if self.terminated:
                return False
            try:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                # Gone, and something outside this class was told how.
                self.terminated = True
                return False
            if pid == 0:
                return True
            self.status = status
            if os.WIFSIGNALED(status):
                self.signalstatus = os.WTERMSIG(status)
            else:
                self.exitstatus = os.WEXITSTATUS(status)
            self.terminated = True
            return False

    @property
    def exit_code(self) -> int:
        """How it ended, once isalive() is False. A signal counts from 128,
        as in a shell."""
        if self.signalstatus is not None:
            return 128 + self.signalstatus
        return _UNKNOWN_EXIT if self.exitstatus is None else self.exitstatus


class PosixPtySession(PtySession):
    """PTY backend for Linux/macOS, backed by openpty via ptyprocess."""

    def __init__(self) -> None:
        super().__init__()
        self._process: _Process | None = None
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
        self._process = _Process.spawn(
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
            if data:  # Empty for half a character; the rest is on its way.
                self._emit_from_reader(self.output_ready, data)
        # The terminal shuts a moment before the program is gone, or long
        # before if the program closed it and carried on.
        while self._process.isalive():
            if self._stop_reading.wait(_EXIT_POLL_S):
                return
        self._emit_from_reader(self.exited, self._process.exit_code)

    @property
    def was_killed(self) -> bool:
        # The exit code cannot say: 130 is also what a shell passes on after
        # a command was stopped with Ctrl+C.
        return self._process is not None and self._process.signalstatus is not None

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
