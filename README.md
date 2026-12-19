# BPM Monster

A personal desktop tool for planning DJ mixes. It gives reliable BPM, key and energy for every track in a music library, shows where each value came from and how confident it is, and (in later milestones) scores how well tracks mix together and orders a whole set automatically.

## Status

Early development. The engine and a debug command line work today; the desktop UI is next.

- Scans a folder of audio files (MP3, WAV, FLAC, AIFF, M4A) and analyses BPM, key (Camelot) and energy
- Fixes half/double tempo errors using genre ranges and agreement between sources
- Cross-checks every track against an online BPM/key database and warns when sources disagree
- Manual corrections always win and survive re-scans and moved files

## Data sources

BPM and key data from [GetSongBPM](https://getsongbpm.com).

## Development

Requires Python 3.11–3.13.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```

Commands:

```powershell
python -m bpmmonster scan "C:\path\to\music"
python -m bpmmonster list --checks
python -m bpmmonster set-key YOUR_GETSONGBPM_KEY
python -m bpmmonster lookup
```

Design: [docs/spec.md](docs/spec.md) · Plans: [docs/plans/](docs/plans/)
