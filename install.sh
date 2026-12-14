#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
root="$(pwd -P)"
autostart=keep
system_packages=yes
upgrade=no
for arg in "$@"; do
  case "$arg" in
    --skip-system-packages) system_packages=no ;;
    --upgrade-deps) upgrade=yes; system_packages=no ;;
    --autostart) autostart=yes ;;
    --no-autostart) autostart=no ;;
    *) echo "Usage: bash install.sh [--autostart|--no-autostart] [--skip-system-packages|--upgrade-deps]"; exit 2 ;;
  esac
done
if [[ $EUID -eq 0 ]]; then echo "Run as your normal desktop user, not root."; exit 1; fi
if [[ "$system_packages" == yes ]] && command -v apt-get >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y python3 python3-venv git gh libnotify-bin libegl1 libgl1 libxcb-cursor0 libxkbcommon-x11-0
fi
if [[ "$(uname -s)" == Darwin && "$system_packages" == yes ]]; then
    if ! command -v brew >/dev/null; then echo "Install Homebrew first: https://brew.sh"; exit 1; fi
    brew install bash gh
fi
if [[ ! -x "$root/.venv/bin/python" ]]; then
    python3 -m venv "$root/.venv"
fi
pip_args=(install)
if [[ "$upgrade" == yes ]]; then pip_args+=(--upgrade); fi
"$root/.venv/bin/python" -m pip "${pip_args[@]}" -r "$root/requirements.txt"
if [[ "$(uname -s)" == Darwin ]]; then
    echo "Launch with: $root/.venv/bin/python $root/main.py"
    exit 0
fi
export WORKSPACE_ROOT="$root" WORKSPACE_AUTOSTART="$autostart"
python3 - <<'PY'
import os
from pathlib import Path
root = Path(os.environ["WORKSPACE_ROOT"])
home = Path.home()
data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
def quote(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace('$', '\\$').replace('`', '\\`').replace('%', '%%') + '"'
entry = "[Desktop Entry]\nType=Application\nName=GitHub Dev Workspace\nComment=ChatGPT, GitHub Actions and terminal\nExec=" + quote(root / ".venv/bin/python") + " " + quote(root / "main.py") + "\nIcon=" + str(root / "icons/app.svg") + "\nTerminal=false\nCategories=Development;\nStartupNotify=true\n"
dest = data / "applications/github-dev-workspace.desktop"
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(entry, encoding="utf-8")
auto = config / "autostart/github-dev-workspace.desktop"
if os.environ["WORKSPACE_AUTOSTART"] == "yes":
    auto.parent.mkdir(parents=True, exist_ok=True)
    auto.write_text(entry, encoding="utf-8")
elif os.environ["WORKSPACE_AUTOSTART"] == "no":
    auto.unlink(missing_ok=True)
print("Installed:", dest)
PY
echo "Launch GitHub Dev Workspace from your applications menu."
