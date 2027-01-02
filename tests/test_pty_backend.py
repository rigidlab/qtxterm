"""Unit + integration tests for the PtySession backends.

The Windows and POSIX implementations are mutually exclusive optional
dependencies (see pyproject.toml environment markers), so only the
implementation matching the current platform is importable/testable here.
"""

from __future__ import annotations

import os
import sys
import time

import pytest

from qtxterm.pty_backend import create_pty_session, default_shell


def test_create_pty_session_matches_current_platform() -> None:
    session = create_pty_session()
    if sys.platform == "win32":
        from qtxterm.pty_backend.win import WinPtySession

        assert isinstance(session, WinPtySession)
    else:
        from qtxterm.pty_backend.posix import PosixPtySession

        assert isinstance(session, PosixPtySession)


def test_default_shell_is_nonempty_string() -> None:
    assert isinstance(default_shell(), str)
    assert default_shell()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific default shell")
def test_default_shell_windows() -> None:
    assert default_shell() == "powershell.exe"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX-specific default shell")
def test_default_shell_posix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHELL", "/bin/zsh")
    assert default_shell() == "/bin/zsh"


@pytest.mark.skipif(sys.platform == "win32", reason="TERM is a POSIX concern")
@pytest.mark.parametrize("inherited", [None, "tmux-256color"])
@pytest.mark.parametrize("explicit_env", [False, True])
def test_shell_is_told_which_terminal_it_is_in(
    qtbot,
    monkeypatch: pytest.MonkeyPatch,
    inherited: str | None,
    explicit_env: bool,
) -> None:
    """A desktop launcher passes no TERM, and `clear` fails without one."""
    if inherited is None:
        monkeypatch.delenv("TERM", raising=False)
    else:
        monkeypatch.setenv("TERM", inherited)
    session = create_pty_session()
    output_chunks: list[str] = []
    session.output_ready.connect(output_chunks.append)

    # `read` holds the process open until the output has been seen.
    session.start(
        ["/bin/sh", "-c", 'echo "<$TERM|$COLORTERM>"; read _'],
        cols=80,
        rows=24,
        env=dict(os.environ) if explicit_env else None,
    )
    qtbot.waitUntil(lambda: ">" in "".join(output_chunks), timeout=5000)
    assert "<xterm-256color|truecolor>" in "".join(output_chunks)

    session.close()
    session.output_ready.disconnect()
    qtbot.wait(100)


def test_real_pty_roundtrip(qtbot) -> None:
    """Spawn a real shell, send a command, and observe its echoed output."""
    session = create_pty_session()
    output_chunks: list[str] = []
    session.output_ready.connect(output_chunks.append)

    # A list, not a bare string: that is the documented argv contract, and
    # ptyprocess enforces it on Linux where pywinpty quietly shlex-splits a
    # string and gets away with it.
    session.start([default_shell()], cols=80, rows=24)
    qtbot.waitUntil(lambda: session.is_alive, timeout=5000)

    # `is_alive` only means the process exists - ConPTY reports that the
    # instant it spawns, well before the shell starts reading. Wait for it to
    # say something first; a banner or a prompt is the shell announcing it is
    # up. Without this the command below can be typed into a shell that is not
    # listening yet, and PSReadLine drops typeahead rather than buffering it.
    qtbot.waitUntil(lambda: "".join(output_chunks).strip() != "", timeout=30000)

    # Even then, "it printed something" is not "it is reading stdin", and the
    # gap between the two stretches on a loaded CI runner. Re-send until the
    # echo comes back rather than trusting one write to land - `echo` is
    # idempotent, so a duplicate costs nothing but a second line of output.
    def echoed() -> bool:
        return "pytest_roundtrip_ok" in "".join(output_chunks)

    for _ in range(15):
        session.write("echo pytest_roundtrip_ok\r\n")
        qtbot.wait(1000)
        if echoed():
            break
    assert echoed(), f"no echo after 15 attempts; got {''.join(output_chunks)!r}"

    session.close()
    qtbot.waitUntil(lambda: not session.is_alive, timeout=5000)
    # Deliver whatever the reader already queued before dropping the last
    # reference to `session`. A cross-thread emit is delivered later, on the
    # GUI thread, and if the sender has been collected by then Qt raises
    # "Signal source has been deleted" into the event loop - which pytest-qt
    # reports against whichever *other* test happens to be pumping it.
    session.output_ready.disconnect()
    qtbot.wait(100)


def test_real_pty_resize(qtbot) -> None:
    session = create_pty_session()
    # A list, not a bare string: that is the documented argv contract, and
    # ptyprocess enforces it on Linux where pywinpty quietly shlex-splits a
    # string and gets away with it.
    session.start([default_shell()], cols=80, rows=24)
    qtbot.waitUntil(lambda: session.is_alive, timeout=5000)

    session.resize(cols=120, rows=40)

    rows, cols = session._process.getwinsize()
    assert (cols, rows) == (120, 40)

    session.close()


posix_only = pytest.mark.skipif(sys.platform == "win32", reason="runs /bin/sh")


@posix_only
@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("exit 0", 0),
        ("exit 3", 3),
        ("sleep .2; exit 3", 3),
        # Died of a signal: 128 + its number, as a shell would report it.
        ("kill -TERM $$", 143),
        ("kill -KILL $$", 137),
    ],
)
@pytest.mark.parametrize("gui_asks_too", [False, True])
def test_the_exit_code_is_the_shells_own(
    qtbot, script: str, expected: int, gui_asks_too: bool
) -> None:
    """Whichever thread is the one to notice that the shell is gone."""
    session = create_pty_session()
    codes: list[int] = []
    session.exited.connect(codes.append)
    session.start(["/bin/sh", "-c", script], cols=80, rows=24)

    if gui_asks_too:
        deadline = time.monotonic() + 5
        while session.is_alive and time.monotonic() < deadline:
            time.sleep(0)  # Lets the reader thread in, to race with this one.
    qtbot.waitUntil(lambda: codes != [], timeout=5000)

    assert codes == [expected]
    assert not session.is_alive
    session.close()


@posix_only
@pytest.mark.parametrize(
    ("script", "killed"), [("kill -9 $$", True), ("exit 137", False)]
)
def test_killed_is_told_from_an_exit_code_that_says_so(
    qtbot, script: str, killed: bool
) -> None:
    session = create_pty_session()
    with qtbot.waitSignal(session.exited, timeout=5000) as exited:
        session.start(["/bin/sh", "-c", script], cols=80, rows=24)

    assert exited.args == [137]
    assert session.was_killed is killed
    session.close()


def _wait_for_closed_terminal(qtbot, session) -> None:
    if sys.platform == "darwin":
        # Reading only ends there once the program does.
        qtbot.wait(300)
    else:
        qtbot.waitUntil(lambda: session._process.flag_eof, timeout=5000)


@posix_only
def test_a_program_that_closes_its_terminal_has_not_exited(qtbot) -> None:
    """Reading ends long before the program does, and nothing may wait for it."""
    session = create_pty_session()
    codes: list[int] = []
    session.exited.connect(codes.append)
    script = "exec <&- >&- 2>&-; sleep 1; exit 4"
    session.start(["/bin/sh", "-c", script], cols=80, rows=24)
    _wait_for_closed_terminal(qtbot, session)

    before = time.monotonic()
    assert session.is_alive
    assert time.monotonic() - before < 0.3
    assert codes == []

    qtbot.waitUntil(lambda: codes != [], timeout=5000)
    assert codes == [4]
    session.close()


@posix_only
def test_closing_a_program_that_closed_its_terminal(qtbot) -> None:
    session = create_pty_session()
    codes: list[int] = []
    session.exited.connect(codes.append)
    script = "exec <&- >&- 2>&-; exec sleep 5"
    session.start(["/bin/sh", "-c", script], cols=80, rows=24)
    _wait_for_closed_terminal(qtbot, session)

    before = time.monotonic()
    session.close()

    assert time.monotonic() - before < 1.5
    assert not session.is_alive
    assert not session._reader_thread.is_alive()
    assert session._process.closed
    assert codes == []


@posix_only
def test_half_a_character_is_not_the_end_of_the_output(qtbot) -> None:
    session = create_pty_session()
    heard: list[str] = []
    codes: list[int] = []
    session.output_ready.connect(heard.append)
    session.exited.connect(codes.append)
    # A euro sign, in two writes far enough apart to be read separately.
    script = r"printf '\342'; sleep .3; printf '\202\254'; exit 5"
    session.start(["/bin/sh", "-c", script], cols=80, rows=24)

    qtbot.waitUntil(lambda: codes != [], timeout=5000)

    assert "".join(heard) == "\u20ac"
    assert codes == [5]
    session.close()
