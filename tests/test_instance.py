"""Instance names and the lock that makes each one unique."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from qtxterm.app import parse_args
from qtxterm.instance import (
    DEFAULT_INSTANCE,
    InstanceNameError,
    claim_instance,
    validate_instance_name,
)
from qtxterm.main_window import window_title


@pytest.mark.parametrize("name", ["trading", "Feed-2", "a", "x.y_z", "  padded  "])
def test_usable_names(name: str) -> None:
    assert validate_instance_name(name) == name.strip()


@pytest.mark.parametrize("name", ["", " ", "has space", "-leading", "a/b", "x" * 65])
def test_unusable_names_say_why(name: str) -> None:
    with pytest.raises(InstanceNameError, match="letters, digits"):
        validate_instance_name(name)


def test_a_name_is_held_by_one_lock_at_a_time(tmp_path: Path) -> None:
    held = claim_instance("trading", tmp_path)

    assert held is not None
    assert claim_instance("trading", tmp_path) is None
    assert claim_instance("TRADING", tmp_path) is None
    assert claim_instance("default", tmp_path) is not None


def test_a_released_name_can_be_claimed_again(tmp_path: Path) -> None:
    held = claim_instance("trading", tmp_path)
    assert held is not None
    held.unlock()

    assert claim_instance("trading", tmp_path) is not None


def test_a_long_held_name_does_not_go_stale(tmp_path: Path) -> None:
    """Qt's default would hand the name to a second window after 30 seconds."""
    held = claim_instance("trading", tmp_path)

    assert held is not None
    assert held.staleLockTime() == 0


def test_a_crashed_holder_does_not_keep_the_name(tmp_path: Path) -> None:
    """The process exits without unlocking, leaving the lock file behind."""
    crash = (
        "import os, sys; from pathlib import Path;"
        "from qtxterm.instance import claim_instance;"
        "lock = claim_instance('trading', Path(sys.argv[1]));"
        "os._exit(0 if lock is not None else 1)"
    )
    subprocess.run([sys.executable, "-c", crash, str(tmp_path)], check=True)
    assert (tmp_path / "trading.lock").exists()

    assert claim_instance("trading", tmp_path) is not None


def test_no_name_on_the_command_line_means_default() -> None:
    args, qt_args = parse_args(["qtxterm"])

    assert args.name == DEFAULT_INSTANCE
    assert qt_args == []


def test_qt_keeps_its_own_options() -> None:
    args, qt_args = parse_args(["qtxterm", "--name", "trading", "-style", "fusion"])

    assert args.name == "trading"
    assert qt_args == ["-style", "fusion"]


@pytest.mark.parametrize(
    ("instance", "wanted", "title"),
    [
        ("default", "default", "qtxterm"),
        ("Default", "Default", "qtxterm"),
        ("trading", "trading", "qtxterm - trading"),
        (None, "trading", "qtxterm - no cron ('trading' is open elsewhere)"),
        (None, None, "qtxterm"),
    ],
)
def test_window_title(instance, wanted, title) -> None:
    assert window_title(instance, wanted) == title
