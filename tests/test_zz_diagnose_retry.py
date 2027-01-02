"""Temporary: records what a page that is refused does on macOS."""

from __future__ import annotations

import sys
import threading
import time
from http.server import HTTPServer

import pytest
from test_browser_widget import _Page

from conftest import refusing_port
from qtxterm import browser_widget
from qtxterm.browser_widget import BrowserWidget


@pytest.mark.skipif(sys.platform != "darwin", reason="temporary, for macOS")
@pytest.mark.parametrize("again", ["reload", "load"])
@pytest.mark.parametrize("interval", [100, 1000])
@pytest.mark.parametrize("shown", [False, True])
def test_diagnose(qtbot, monkeypatch, again, interval, shown) -> None:
    monkeypatch.setattr(browser_widget, "RETRY_INTERVAL_MS", interval)
    start = time.monotonic()
    log: list[str] = []

    def note(text: str) -> None:
        log.append(f"{time.monotonic() - start:6.2f} {text}")

    port = refusing_port()
    widget = BrowserWidget(url=f"127.0.0.1:{port}")
    qtbot.addWidget(widget)
    if shown:
        widget.show()
    view = widget._view
    view.loadStarted.connect(lambda: note("started"))
    view.loadFinished.connect(lambda ok: note(f"finished {ok}"))
    view.page().loadingChanged.connect(
        lambda i: note(f"{i.status().name} {i.errorDomain().name} {i.errorCode()}")
    )
    if again == "load":
        widget._retry_timer.timeout.disconnect()
        widget._retry_timer.timeout.connect(lambda: view.load(view.url()))
    widget._retry_timer.timeout.connect(lambda: note(f"retry {view.url().port()}"))
    widget.wait_for_server()
    qtbot.wait(4000)
    note("server up")
    server = HTTPServer(("127.0.0.1", port), _Page)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    qtbot.wait(3000)
    note(f"title {view.title()!r} retries left {widget._retries_left}")
    server.shutdown()
    server.server_close()
    thread.join()
    shownlog = log if len(log) < 24 else [*log[:14], "...", *log[-8:]]
    pytest.fail("\n".join(["DIAG", *shownlog]), pytrace=False)
