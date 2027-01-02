from __future__ import annotations

import socket

from qtxterm.pty_backend.base import PtySession


def refusing_port() -> int:
    """A port on this machine where connecting is refused.

    Nothing holds it: macOS ignores a connection to a port that is bound but
    not listening, rather than refusing it.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class FakePtySession(PtySession):
    """In-memory PtySession stand-in, recording calls instead of spawning a shell."""

    def __init__(self) -> None:
        super().__init__()
        self.start_calls: list[tuple[list[str], int, int]] = []
        self.start_kwargs: list[dict] = []
        self.write_calls: list[str] = []
        self.resize_calls: list[tuple[int, int]] = []
        self.closed = False

    def start(
        self,
        command: list[str],
        cols: int,
        rows: int,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.start_calls.append((command, cols, rows))
        self.start_kwargs.append({"cwd": cwd, "env": env})

    def write(self, data: str) -> None:
        self.write_calls.append(data)

    def resize(self, cols: int, rows: int) -> None:
        self.resize_calls.append((cols, rows))

    def close(self) -> None:
        self.closed = True

    @property
    def is_alive(self) -> bool:
        return bool(self.start_calls) and not self.closed
