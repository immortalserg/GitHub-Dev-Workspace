#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $EUID -eq 0 ]]; then echo "Run as your normal desktop user."; exit 1; fi
if [[ $# -ne 0 ]]; then echo "Usage: bash uninstall.sh"; exit 2; fi
echo "Close all GitHub Dev Workspace windows before continuing."
read -r -p "Remove desktop launcher, autostart and local virtual environment? [y/N] " answer
case "$answer" in y|Y|yes|YES) ;; *) exit 0 ;; esac
rm -f -- "${XDG_DATA_HOME:-$HOME/.local/share}/applications/github-dev-workspace.desktop"
rm -f -- "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/github-dev-workspace.desktop"
if [[ -f .venv/pyvenv.cfg && ! -L .venv ]]; then
    rm -rf -- .venv
fi
echo "Removed desktop integration. Source files, settings and browser profile preserved."
