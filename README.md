# BPM Monster

A desktop app for planning DJ mixes. It finds the BPM, key and energy of every track in your library, shows where each value came from and how sure it is, scores how well two tracks mix, and orders a whole set along a BPM curve. You then build the mix in FL Studio (Serato later).

- **Library:** import music folders (MP3, WAV, FLAC, AIFF, M4A), Spotify playlists and Apple Music / iTunes playlists. Organise them in your own playlists, mixes and folders.
- **Reliable values:** local audio analysis plus an online lookup. It fixes half/double tempo mistakes, flags tracks that need checking, and lets you confirm or correct values in one click.
- **Pair scores:** key (as heard after tempo stretching), BPM, energy and tags, with a breakdown for each score. 3/4 and 4/4 tracks are kept apart.
- **Mix ordering:** pick a pool, start/end BPM, length and curve shape. Lock tracks, drag to reorder, regenerate.
- **Export:** set list as TXT/CSV, playlist as M3U.

Runs on **Windows 10/11** and **macOS 12 Monterey or newer** (Intel or Apple Silicon).

---

## Download and install

You need **Python 3.13**. Not 3.14: some audio libraries don't support it yet.

### Windows

1. **Install Python 3.13** from [python.org/downloads](https://www.python.org/downloads/). Pick the latest **3.13.x** "Windows installer (64-bit)". On the first screen, tick **"Add python.exe to PATH"**.
2. **Download BPM Monster:** on this GitHub page click **Code → Download ZIP**, then unzip it somewhere permanent, e.g. `Documents\bpm-monster`.
   (If you use Git instead: `git clone https://github.com/hancy13/bpm-monster.git`)
3. **Open PowerShell in that folder.** In File Explorer, open the folder, click the address bar, type `powershell` and press Enter.
4. **Install** (one time; it downloads about 300 MB, so it takes a few minutes):
   ```powershell
   py -3.13 -m venv .venv
   ```
   ```powershell
   .venv\Scripts\python.exe -m pip install -e .
   ```
5. **Start it:**
   ```powershell
   .venv\Scripts\python.exe -m bpmmonster ui
   ```
6. **Desktop icon (optional):** right-click the desktop → **New → Shortcut**, and for the location paste the full path to `.venv\Scripts\bpmmonster-ui.exe` inside the folder, for example
   `C:\Users\YOU\Documents\bpm-monster\.venv\Scripts\bpmmonster-ui.exe`.
   Name it **BPM Monster**. It opens without a console window. You can also right-click it and choose **Pin to taskbar**.

### macOS

1. **Install Python 3.13** from [python.org/downloads](https://www.python.org/downloads/). Pick the latest **3.13.x** "macOS 64-bit universal2 installer" and run it. Afterwards, in the `Applications/Python 3.13` folder, double-click **Install Certificates.command** (needed for the online lookup).
2. **Download BPM Monster:** on this GitHub page click **Code → Download ZIP**. It unzips into Downloads; move the folder to your home folder and rename it `bpm-monster`.
3. **Open Terminal** (Applications → Utilities → Terminal) and go into the folder:
   ```bash
   cd ~/bpm-monster
   ```
4. **Install** (one time, a few minutes):
   ```bash
   python3.13 -m venv .venv
   ```
   ```bash
   .venv/bin/python -m pip install -e .
   ```
5. **Start it:**
   ```bash
   .venv/bin/python -m bpmmonster ui
   ```
6. **Double-click launcher (optional):** this creates **BPM Monster.command** on your Desktop:
   ```bash
   printf '#!/bin/bash\ncd ~/bpm-monster && .venv/bin/bpmmonster-ui\n' > ~/Desktop/BPM\ Monster.command && chmod +x ~/Desktop/BPM\ Monster.command
   ```
   Double-click it to start the app. The first time, macOS may block it: right-click it → **Open** → **Open**. You can drag it into the Dock.

---

## Update to a new version

Your library, playlists and settings are stored outside the app folder (see [Where your data lives](#where-your-data-lives)), so updating never touches them.

1. **Close BPM Monster.**
2. **Get the new code:**
   - **ZIP download:** download the ZIP again and copy its contents **over** your existing folder, replacing files. Keep the `.venv` folder that's already there.
   - **Git:** in the folder, run `git pull`.
3. **Re-run the install step** (it only fetches what changed):
   - Windows: `.venv\Scripts\python.exe -m pip install -e .`
   - macOS: `.venv/bin/python -m pip install -e .`
4. Start the app as usual. Your desktop icon keeps working.

If something breaks after an update, delete the `.venv` folder and do install step 4 again from scratch.

---

## First-time setup in the app

- **Import music:** click **Import folder** and choose your music folder. Analysis runs in the background.
- **Online lookup (optional, free):** get an API key at [getsongbpm.com/api](https://getsongbpm.com/api), then paste it under **⋯ → Settings**. Click **Online lookup** to check your tracks. It goes one track at a time, about one per second.
- **Spotify (optional, free):** click **Spotify** and follow the four steps shown. You create your own app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard), add the redirect URI `http://127.0.0.1:8765/callback`, and paste its Client ID. You log in to Spotify in your browser; BPM Monster never sees your password.
- **Apple Music / iTunes (optional):** in Apple Music choose **File → Library → Export Library…**, then click **Apple Music XML** in BPM Monster and pick the file.

Spotify and Apple Music don't share BPM or key. For streaming-only tracks these come from the online lookup, which knows roughly 1 in 6 songs. Tracks with a local audio file always get a BPM from analysis. Import only the playlists you plan to mix: the lookup is limited to about 3,000 tracks an hour.

## Where your data lives

| | Windows | macOS |
|---|---|---|
| Library and backups | `%LOCALAPPDATA%\bpmmonster\` | `~/Library/Application Support/bpmmonster/` |
| Settings (API key, Spotify login) | `settings.json` in the same folder | same folder |

The app keeps the last 5 library backups in `backups`. Your music files are only read, never changed. Keys and logins stay on your computer and are never part of this repository.

## Data sources

BPM and key data from [GetSongBPM](https://getsongbpm.com).

---

## Development

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m pytest
```

Debug commands: `python -m bpmmonster scan | list | set | lookup | suggestions | accept | golden | ui`.

Design: [docs/spec.md](docs/spec.md) · Plans: [docs/plans/](docs/plans/)
