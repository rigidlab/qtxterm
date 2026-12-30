#!/usr/bin/env bash
# Add qtxterm to the Linux desktop's app menu, with its icon, for this user.
#
#   uv tool install .                       # or: uv tool install --editable .
#   scripts/install-shortcut.sh             # optionally: path to qtxterm
#   scripts/install-shortcut.sh --uninstall
#
# `uv tool uninstall` knows nothing of these files, hence --uninstall.
set -euo pipefail

data="${XDG_DATA_HOME:-$HOME/.local/share}"
# The basename must match setDesktopFileName() in app.py: that is how the
# desktop ties a running window to this entry, and so to its dock icon.
desktop="$data/applications/qtxterm.desktop"
theme="$data/icons/hicolor"
icon="$theme/scalable/apps/qtxterm.svg"

refresh() {
    # Best effort: desktops without these tools pick the files up themselves.
    update-desktop-database "$data/applications" 2>/dev/null || true
    gtk-update-icon-cache -qtf "$theme" 2>/dev/null || true
}

case "${1:-}" in
    -h|--help)
        echo "usage: $0 [--uninstall | PATH_TO_QTXTERM]"
        exit 0 ;;
    --uninstall)
        rm -fv -- "$desktop" "$icon"
        refresh
        exit 0 ;;
    -*)
        echo "unknown option: $1" >&2
        exit 2 ;;
esac

# Absolute, because the desktop session's PATH may lack uv's bin directory.
exe="${1:-$(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")/qtxterm}"
if [[ ! -x "$exe" || -d "$exe" ]]; then
    echo "qtxterm not found at $exe. Run 'uv tool install .' first, or pass its path." >&2
    exit 1
fi
exe="$(realpath -s -- "$exe")"

# Copied, so the icon survives the repo moving.
assets="$(dirname -- "${BASH_SOURCE[0]}")/../src/qtxterm/assets"
install -Dm644 -- "$assets/logo.svg" "$icon"

mkdir -p -- "$(dirname -- "$desktop")"
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=qtxterm
Comment=Cross-platform tabbed terminal
Exec="$exe"
Icon=qtxterm
Terminal=false
Categories=System;TerminalEmulator;
Keywords=terminal;shell;console;
StartupWMClass=qtxterm
EOF
refresh

echo "created $desktop"
echo "created $icon"
echo "Search for qtxterm in the app menu; right-click it there to pin it."
