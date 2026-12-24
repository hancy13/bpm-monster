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

**1. Install Python 3.13** (one time) from [python.org/downloads](https://www.python.org/downloads/). Pick the latest **3.13.x** (not 3.14).
- Windows: on the first screen tick **"Add python.exe to PATH"**.
- Mac: afterwards, open `Applications/Python 3.13` and double-click **Install Certificates.command**.

**2. Download BPM Monster:** on this page click the green **Code** button → **Download ZIP**, and unzip it somewhere you'll keep it (e.g. Documents).

**3. Double-click the installer** in that folder:
- Windows: **`install.bat`**
- Mac: **`install.command`**. The first time, macOS may block it: right-click it → **Open** → **Open**.

It sets everything up (a few minutes the first time), puts a **BPM Monster** icon on your desktop, and opens the app. From then on, just use the desktop icon.

## Updating

When there's a new version, the app shows a blue bar at the top: **"BPM Monster x.y is available"**, with **What's new** to read the changes.

To update, close BPM Monster and double-click **`update.bat`** (Windows) or **`update.command`** (Mac) in the app folder. It downloads the new version and installs it. Your library, playlists and settings are kept.

You can turn the update check off under **⋯ → Settings**. It only reads the public release page on GitHub and sends nothing about you.

<details>
<summary>Manual install (if the installer doesn't work)</summary>

In a terminal inside the app folder:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m bpmmonster ui
```

On a Mac use `python3.13 -m venv .venv`, then `.venv/bin/python -m pip install -e .` and `.venv/bin/python -m bpmmonster ui`.
To update manually, replace the files with a new download (keep `.venv`) and run the `pip install -e .` line again.
If something breaks after an update, delete the `.venv` folder and run the installer again.
</details>

---

## First-time setup in the app

- **Import music:** click **Import**, then **Folder…** for a whole music folder or **Songs…** for individual files. Analysis runs in the background.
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
