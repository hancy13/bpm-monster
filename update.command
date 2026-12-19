#!/bin/bash
# BPM Monster - update (macOS). Double-click this file.
cd "$(dirname "$0")" || exit 1
DIR="$(pwd)"
echo
echo " BPM Monster - update"
echo " ===================="
echo " Close BPM Monster before continuing. Your library and settings are kept."
read -r -p " Press Enter to continue..."

fail() { echo; echo " The update didn't finish (see above). Your library is untouched."; read -r -p " Press Enter to close..."; exit 1; }

if [ -d .git ] && command -v git >/dev/null 2>&1; then
  echo " Getting the latest version with git..."
  git pull --ff-only || fail
else
  echo " Downloading the latest version..."
  REPO="hancy13/bpm-monster"
  URL=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" | sed -n 's/.*"zipball_url": *"\([^"]*\)".*/\1/p')
  [ -z "$URL" ] && URL="https://github.com/$REPO/archive/refs/heads/master.zip"
  TMP=$(mktemp -d)
  curl -fsSL "$URL" -o "$TMP/u.zip" || fail
  unzip -q "$TMP/u.zip" -d "$TMP/x" || fail
  SRC=$(find "$TMP/x" -mindepth 1 -maxdepth 1 -type d | head -1)
  rsync -a --exclude .venv --exclude .git "$SRC/" "$DIR/" || fail
  rm -rf "$TMP"
  chmod +x install.command update.command
fi

if [ ! -x ".venv/bin/python" ]; then
  echo " The app environment is missing - running the installer instead."
  exec ./install.command
fi
echo " Installing updates..."
.venv/bin/python -m pip install -e . --prefer-binary --quiet --disable-pip-version-check || fail
# refresh the Desktop launcher and its icon
LAUNCHER="$HOME/Desktop/BPM Monster.command"
printf '#!/bin/bash\ncd "%s" && exec .venv/bin/bpmmonster-ui\n' "$DIR" > "$LAUNCHER"
chmod +x "$LAUNCHER"
osascript -e 'use framework "AppKit"' \
  -e "set img to current application's NSImage's alloc()'s initWithContentsOfFile:\"$DIR/src/bpmmonster/ui/assets/icon.png\"" \
  -e "current application's NSWorkspace's sharedWorkspace()'s setIcon:img forFile:\"$LAUNCHER\" options:0" \
  >/dev/null 2>&1 || true
echo
echo " Updated! Start BPM Monster from your Desktop launcher."
read -r -p " Press Enter to close..."
