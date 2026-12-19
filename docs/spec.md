# BPM Monster — Design Spec

*Status: draft for review · 2026-12-19*

## 1. Purpose

A personal desktop app that gives reliable BPM / key / energy data for tracks, shows
where each value came from and how sure it is, scores how well two tracks mix, and
orders a whole set automatically (e.g. a slow 43-track climb from 90 to 145 BPM).

Today the mixes are built in **FL Studio**; **Serato** is a later target. The app does
not play or mix audio. It plans: it produces an ordered set list with transition notes
that you follow in FL Studio.

The main pain it removes: hand-fixing analysis (e.g. 17 half/double tempo errors in one day).

## 2. Scope

### v1 (this spec)
- Library built from **local folders**, **Spotify playlists**, and **Apple Music / iTunes XML** exports
- Spotify-style **library sidebar**: your own blank playlists, mixes, imported sources, folders
- Local audio analysis: BPM, key, energy
- **Online lookup** of BPM/key (GetSongBPM first) for every track
- Source + confidence tracking, half/double correction, disagreement warnings, manual overrides
- Time signature flag (3/4 vs 4/4), with 3/4 ↔ 4/4 never suggested
- Pair compatibility score using the **key you actually hear** after tempo stretching
- "Best next tracks" panel
- Automatic mix ordering along a target BPM curve, with locks and regenerate
- Export: set list (TXT/CSV) and M3U
- Search inside playlists finds library tracks **and** songs online (Spotify search)

### Later (not v1)
- v2: Demucs vocal/stem separation, intro/outro detection, vocal-overlap warnings, mix-in point suggestions
- v2+: Serato crate export, more online sources, packaged installers

## 3. Platform & tech

- **Python 3.13** (3.11–3.13 supported; 3.14 not yet, audio libraries lag behind), **PySide6 pinned to Qt 6.8 LTS** (supports macOS 12 Monterey)
- Runs on **Windows 11** and **macOS 12 Intel**. Both are tested early.
- **SQLite** for all data (single file in the user data folder)
- Analysis: **librosa** (tempo, chroma, loudness) + our own key estimation (chroma +
  standard key profiles). Essentia isn't used because it has no Windows build.
- Audio decoding through librosa/soundfile with an ffmpeg fallback for MP3/M4A
- HTTP: `httpx`. Spotify auth: OAuth PKCE (the user registers a free Spotify developer app)
- Later (Demucs): PyTorch. On the Intel Mac, the last supported PyTorch (2.2) is used, or it runs on the PC only.

## 4. Architecture

The engine has no UI code and is fully testable on its own. The Qt app sits on top.

```
bpmmonster/
  model/       Track, Value(value, source, confidence), Playlist, Settings
  store/       SQLite schema + repository functions, startup backup
  importers/   folder scan · Spotify playlists · Apple Music/iTunes XML
  analysis/    tempo · key · energy (local audio only, worker processes)
  lookup/      online BPM/key (GetSongBPM), Spotify search; cached; fuzzy matching
  resolve/     final BPM/key/energy per track + warnings
  harmony/     Camelot math, heard key after stretch
  scoring/     pair score A→B
  ordering/    mix path search
  export/      TXT/CSV set list, M3U
  ui/          PySide6: sidebar, track table, detail panel, mix screen, settings
```

**Data flow:** Import → Analyse (🎵 tracks, background, cached by file hash) →
Lookup (all tracks, cached) → Resolve → Score / Order → Export.
Each step stores its own results with a source label, so changing a rule never requires
redoing slow analysis.

## 5. Data model

### Track
- Identity: title, artist, duration; plus a **file path + content hash** (🎵 *has audio*)
  and/or a **Spotify ID / Apple persistent ID** (☁️ *metadata only*)
- A ☁️ track can later be **linked** to a file (by fuzzy title/artist/duration match or
  manually), which makes it 🎵 and triggers analysis
- Genre (source: file tag, folder name, online, or manual)
- User **tags** (free text, e.g. `latin`, `vocal-heavy`, `peak`)
- **Time signature**: `4/4` (default) or `3/4`; option "allow with hard cut"
- **Stretch mode**: `inherit` (global setting) / `pitch follows tempo` / `key lock`
- Status: ok · missing file · analysis failed (with reason)

### Values with provenance
Each of BPM, key and energy has a list of **candidates**:
`{value, source, confidence 0–1, created_at}`.
Sources: `analysis`, `getsongbpm`, `file_tag`, `spotify_meta`, `manual`.
The **resolved** value and its confidence are stored and recalculated when candidates change.

### Library items
- **Playlist**: user-created, starts empty, freely edited and reordered
- **Mix**: a playlist plus mix settings (start/end BPM, curve, length, pool, locks, energy direction)
- **Imported**: mirror of a Spotify playlist / Apple XML playlist / watched folder.
  Read-only, re-syncable. "Duplicate as playlist" makes an editable copy.
- **Folder**: groups the items above, can be nested one level
- A track exists once and can appear in many playlists. Fixes apply everywhere.

## 6. Resolution rules

### BPM
1. A `manual` value always wins (confidence 1.0).
2. Otherwise, expand every candidate into ×½, ×1, ×2 versions.
3. Score each version:
   - **genre fit**: inside the genre's range in the editable genre table
     (built in, ~40 common genres, e.g. reggaeton 88–100, house 118–128,
     techno 125–145, drum & bass 165–175)
   - **agreement**: other sources within 2% of it
   - **likely zone**: 75–150 BPM, used only when no genre or agreement applies
   - weighted by the source's confidence
4. The highest-scoring version wins. Confidence reflects how strongly sources agreed.
5. If the winner is a ½ or ×2 of the analysis value, flag "half/double applied — confirm".

Genre is matched from the track's genre (tag/online/manual), then the folder name,
using a case-insensitive alias list (e.g. "dembow", "perreo" → reggaeton). You can edit
the table in Settings.

### Key
`manual` > two or more sources agree > the single most confident source.
Stored as Camelot (`1A`–`12B`); shown in Camelot or musical notation (setting).

### Energy
1–10. 🎵: from loudness (RMS), spectral brightness and onset density, scaled across
the library. ☁️: online value when available, otherwise *unknown* (scored neutral).

### Warnings
- BPM disagreement after the half/double fix (> 2%) → "check by ear"
- Key disagreement between sources
- Low confidence (e.g. ☁️ with a single source)
- Half/double applied
- Online match is weak (shown as a suggestion to accept, never applied silently)

Confirming or editing a value creates a `manual` candidate and clears its warnings permanently.

## 7. Harmony & scoring

### Heard key
At a transition A → B, B is stretched to A's tempo.
- Pitch follows tempo: `semitones = 12 · log2(BPM_A / BPM_B)`; each semitone is +7
  steps on the Camelot wheel (mod 12). If the shift is more than 0.3 semitone from a
  whole number, the pair is marked **detuned** and its key score is halved.
- Key lock: the key stays unchanged.

### Pair score A → B (0–100)
| Part | Rule | Default weight |
|---|---|---|
| Key (heard) | same = 100 · ±1 or A↔B (same number) = 85 · +2 = 60 (⚡ energy boost) · anything else = 0 (clash) | 40% |
| BPM | % difference after half/double: ≤ 3% → 100, linear down to 0 at 10% | 30% |
| Energy | 100 − 15 × |ΔE| (min 0); unknown = 50 | 15% |
| Tags/genre | Jaccard overlap of tags ∪ genre × 100 | 15% |

- **Hard rule:** 3/4 ↔ 4/4 is **blocked** (never suggested; shown only with a "3/4" warning),
  unless a track is set to "allow with hard cut".
- Clashes are allowed but shown red.
- Weights are editable in Settings. Hovering a score shows the breakdown.

## 8. Mix ordering

**Input:** a pool (playlist or filtered view, may be bigger than the mix), start BPM,
end BPM, number of tracks, curve shape (`slow climb`, `linear`, `plateau then rise`),
locked tracks/positions, energy direction (default rising).

**Target:** each slot `i` gets a target BPM from the curve.

**Cost of a path** (lower is better):
- Σ (100 − score(Aᵢ → Aᵢ₊₁))
- \+ w_curve · Σ |BPMᵢ − targetᵢ|
- \+ w_back · Σ max(0, BPMᵢ − BPMᵢ₊₁ − tolerance) (tolerance default 2 BPM)
- \+ ∞ for blocked pairs
- energy direction: penalise drops when "rising"

**Search:**
1. Greedy build from the opener (or from the K best openers when none is locked); keep the best.
2. Improvement passes for a time budget (default 2 s): swap two tracks, move one track,
   reverse a short run, replace a track with an unused pool track. Accept improvements,
   plus occasional worse moves early on (simulated annealing) to escape local minima.
   Locked tracks never move.

Target: 43 tracks from a pool of 100 in under 3 seconds.

**Output:** ordered list with, per transition: score, heard key change, stretch %, warnings.
Plus a BPM-curve chart (target vs actual). If the pool can't fill the curve, the mix
still builds and the weak spots are marked, with a note
(e.g. "only 31 tracks fit 90–145; 12 placed off-curve").

**Steering:** drag to reorder, lock/unlock, "Regenerate unlocked".

**Export:** TXT/CSV set list (position, title, artist, BPM, key, heard key, stretch %, notes)
and M3U (file paths for 🎵 tracks; ☁️ tracks listed as comments).

## 9. Importers & online services

- **Folder:** recursive scan of MP3, WAV, FLAC, AIFF, M4A. Reads tags (title, artist,
  genre, BPM, key) as `file_tag` candidates. Folders can be "watched" (re-scan on demand
  and at startup).
- **Apple Music / iTunes:** parse the XML from File → Library → Export Library/Playlist.
  Tracks with a local file path become 🎵, the others ☁️.
- **Spotify:** OAuth PKCE login; list the user's playlists; import tracks as ☁️ with
  Spotify ID, title, artist, duration. Imported playlists can be re-synced.
  Spotify search is also used to add songs to playlists.
  (Spotify no longer gives BPM/key to new apps, so those come from GetSongBPM.)
- **GetSongBPM:** free API key (user registers; the API requires an attribution link,
  shown in the About box). Results are cached permanently per track; failed lookups are
  retried with backoff.
- All online data is cached in SQLite. The app works offline with cached and local data.
- API terms for Spotify and GetSongBPM are re-checked at implementation time.

## 10. UI

- **Library sidebar** (left): "Your library" with Create (playlist / mix / folder), filter chips
  (Playlists, Mixes, Imported, Folders), search, sort (recent/name), pin, folders.
  *All tracks* at the top.
- **Main area**: track table for the selected item. Columns: source badge (🎵/☁️), title, artist,
  BPM (with ½/×2 and 🔒 manual markers), key, heard key (in mixes), energy, time signature,
  tags, check/warnings. Sortable, filterable ("needs checking"), inline editing, multi-select,
  drag and drop between lists, right-click "Add to playlist".
- **Detail panel**: candidates for the selected track with source and confidence, the reason
  for the chosen value, and buttons: Confirm · Use other · Edit. Fields for time signature,
  stretch mode, tags, genre, link to file.
- **Best next tracks**: ranked list for the selected track, with score breakdown on hover.
- **Mix screen**: settings row (from/to BPM, count, curve, pool), BPM curve chart, ordered list
  with transition info, locks, Regenerate unlocked, Export.
- **Settings**: global stretch mode, score weights, genre table, key notation, API keys,
  Spotify connect, watched folders.
- **Progress bar** for background jobs and an **Issues** list (failed files, missing files).

## 11. Errors & edge cases

- Offline / API down / rate limited → queue and retry. Tracks show "online pending". Nothing blocks.
- Weak online match (remix, feat., live, spelling) → fuzzy match on title + artist + duration;
  below threshold it becomes a suggestion.
- Corrupt or unsupported file → skipped and listed in Issues; the scan continues.
- Moved/renamed files → re-linked by content hash. Unmatched tracks are marked "missing", never deleted.
- Analysis runs in worker processes, so a crash on one file affects only that file.
- Spotify token expiry → one-click reconnect. Imported playlists keep the last synced copy.
- Database: automatic backup at startup (keep the last 5). Manual values are never overwritten
  by re-analysis or re-sync.

## 12. Testing

- **Unit tests** (pytest) for harmony, resolution, scoring, ordering. Key properties:
  3/4 never next to 4/4, locks respected, follows the curve within tolerance, heard-key math.
- **Golden set**: the user's 17 hand-fixed tracks plus about 20 more with known BPM/key, stored as
  a CSV of expected values (audio stays local, not in the repo). A script reports accuracy
  (e.g. "BPM 39/40, key 33/40"). Used to tune the analysis.
- **Recorded HTTP responses** for Spotify and GetSongBPM, so tests never call live APIs.
- **UI smoke tests** (pytest-qt): app starts, import folder → table fills → build mix → export.
- Manual check on Windows and the Intel Mac at each milestone.

## 13. Milestones (v1)

1. **Engine core**: model, store, folder import, analysis, BPM/key resolution, harmony math,
   golden-set script (usable via a small debug CLI)
2. **Library UI**: sidebar, playlists/folders, track table, detail panel, overrides, warnings
3. **Online lookup**: GetSongBPM, caching, disagreement warnings, weak-match suggestions
4. **Scoring**: pair score, Best next tracks panel, Settings for weights
5. **Mix ordering**: path search, mix screen, curve chart, locks, export
6. **Streaming sources**: Spotify import + search, Apple Music XML import, link ☁️ to files

Each milestone is usable on its own. **Build order changed (2026-12-19):** 1 → 3 → 2 → 4 → 5 → 6. The real-music test of M1 showed local analysis alone is not reliable enough (1 of 4 BPMs right), so the online lookup comes before the UI.

**Resolution rules added after the M1 real-music test:** the 75–150 "likely zone" bonus always applies, so a genre match alone cannot flip a confident normal-tempo reading; agreeing sources take the more confident source's exact value; ×⅔ and ×1.5 (triplet) versions are considered only when another source supports them, flagged `triplet_relation`.

## 14. Open items to confirm during implementation

- Exact genre table contents (start from the built-in list, then edit as needed)
- Default score weights and BPM tolerance (tune on real mixes)
- Whether local key detection is accurate enough on the golden set; if not, lean more on
  online values or add an optional detector on the Mac
