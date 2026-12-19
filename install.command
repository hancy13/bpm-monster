#!/bin/bash
# BPM Monster - install (macOS). Double-click this file.
cd "$(dirname "$0")" || exit 1
DIR="$(pwd)"
echo
echo " BPM Monster - install"
echo " ====================="
echo

PY=""
for c in python3.13 /usr/local/bin/python3.13 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo " Python 3.13 was not found."
  echo " A download page will open. Install the latest 3.13.x macOS installer,"
  echo " then double-click install.command again."
  open "https://www.python.org/downloads/macos/"
  read -r -p " Press Enter to close..."
  exit 1
fi

fail() { echo; echo " Something went wrong (see above). Check your internet connection and try again."; read -r -p " Press Enter to close..."; exit 1; }

if [ ! -x ".venv/bin/python" ]; then
  echo " Creating the app environment..."
  "$PY" -m venv .venv || fail
fi
echo " Installing BPM Monster and its libraries. The first time this takes a few minutes..."
.venv/bin/python -m pip install --upgrade pip --quiet --disable-pip-version-check
.venv/bin/python -m pip install -e . --prefer-binary --quiet --disable-pip-version-check || fail

echo " Adding a BPM Monster launcher to your Desktop..."
LAUNCHER="$HOME/Desktop/BPM Monster.command"
printf '#!/bin/bash\ncd "%s" && exec .venv/bin/bpmmonster-ui\n' "$DIR" > "$LAUNCHER"
chmod +x "$LAUNCHER" update.command 2>/dev/null
# give the launcher the monster icon (AppKit through AppleScript, built into macOS)
osascript -e 'use framework "AppKit"' \
  -e "set img to current application's NSImage's alloc()'s initWithContentsOfFile:\"$DIR/src/bpmmonster/ui/assets/icon.png\"" \
  -e "current application's NSWorkspace's sharedWorkspace()'s setIcon:img forFile:\"$LAUNCHER\" options:0" \
  >/dev/null 2>&1 || true

echo
echo " Done! Double-click \"BPM Monster\" on your Desktop to start."
echo " (You can drag it into the Dock.)"
(.venv/bin/bpmmonster-ui >/dev/null 2>&1 &)
read -r -p " Press Enter to close..."
