from __future__ import annotations

import argparse
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from qtxterm.branding import app_icon, set_windows_app_id
from qtxterm.instance import (
    DEFAULT_INSTANCE,
    InstanceNameError,
    claim_instance,
    validate_instance_name,
)
from qtxterm.main_window import MainWindow
from qtxterm.selection_actions import clean_old_selection_files


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    """Our options, and what is left over for Qt.

    Known-args only: Qt has options of its own (`-platform`, `-style`), and
    some of them - `-name` on X11 - are close enough to ours that handing Qt
    the raw argv would let it act on them too.
    """
    parser = argparse.ArgumentParser(prog="qtxterm")
    parser.add_argument(
        "--name",
        default=DEFAULT_INSTANCE,
        help="name this window; cron jobs run only in the window they name "
        f"(default: {DEFAULT_INSTANCE})",
    )
    return parser.parse_known_args(argv[1:])


def main() -> int:
    # Before QApplication: the taskbar reads the app ID when the first
    # window is registered.
    set_windows_app_id()
    # Selection temp files outlive the command reading them, so they are
    # swept at startup rather than on tab close.
    clean_old_selection_files()
    args, qt_args = parse_args(sys.argv)
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("qtxterm")
    # Linux: matches windows to qtxterm.desktop (scripts/install-shortcut.sh),
    # which is where the dock gets the icon and grouping. No-op elsewhere.
    app.setDesktopFileName("qtxterm")
    app.setWindowIcon(app_icon())

    try:
        name = validate_instance_name(args.name)
    except InstanceNameError as exc:
        # A dialog as well as stderr: started from a shortcut, qtxtermw has no
        # console, and a window that never appears says nothing at all.
        print(f"qtxterm: {exc}", file=sys.stderr)
        QMessageBox.critical(None, "qtxterm", f"Could not start qtxterm.\n\n{exc}")
        return 2

    # The window keeps the lock for as long as it is open - dropping the
    # reference would release the name - and swaps it on a rename.
    lock = claim_instance(name)
    window = MainWindow(
        instance=name if lock is not None else None, wanted=name, lock=lock
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
