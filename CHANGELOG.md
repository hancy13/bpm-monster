# Changelog

## 0.3.3 — 2026-12-27

**New**
- **Longer Best next tracks list.** It shows up to 200 songs, takes up more of the window, and has an Artist column.
- **More ways to sort it.** Best match, Closest BPM + key, Closest BPM, or Closest key.

**Fixed**
- **Much less lag.** Clicking songs, refreshing and the sidebar are several times faster in big libraries.
- "Reading album names…" no longer stays on screen after it's done, and files without an album are only read once.

## 0.3.2 — 2026-12-25

**Fixed**
- **Long mixes stay smooth to the end.** Build mix order no longer piles the songs that don't fit at the end of the mix, and it avoids big BPM jumps. Mixes over 60 songs get more search time, so they take a few seconds longer to build.
- **Impossible BPMs are ignored.** Online or tag values outside 40–220 (one song came back as 486) no longer count, and ones already saved are cleared. A BPM you type in yourself is always kept.
- "Best match" mixes no longer show a message about tracks being off the curve.

To improve a mix you already have, open it and click **Build mix order** again.

## 0.3.1 — 2026-12-24

**New**
- **Add individual songs:** Import → **Songs…** adds just the files you pick. If a playlist or mix is open, they go into it too.
- **Remove songs:** right-click → **Remove from library…**. Your music files are not deleted.
- **Rename imports:** right-click an imported playlist or folder → **Rename…**. The name stays when you re-sync.

**Changed**
- The window opens wider so the Check column fits.
- New playlists can't be created any more, only mixes (existing playlists still work).

## 0.3.0 — 2026-12-19

**New**
- **Best next tracks** is bigger and smarter: pick where suggestions come from (whole library, the list you're viewing, any playlist, mix or import), filter to the same genre or tags, up to 15 suggestions, and a **+** button that puts a suggestion right after the selected song in your playlist or mix (✓ = already in it, click to move it there).
- **Mix order:** two new shapes, *best match (any BPM)* and *best match, BPM only rising*, that chain tracks by how well they mix without a start/end BPM.
- **BPM curve** opens in its own window (📈 button in a mix), so suggestions stay visible.
- **Album** column; albums are read from your files, Spotify and Apple Music.
- **Smarter search:** word starts, any order, album, accents ignored, small typos forgiven, best matches first.
- **Online lookup** asks what to look up (library, current list or selected songs). Right-click songs for **Look up online** and **Analyze audio** on just those.
- **Settings:** choose how many songs are analysed at once.
- A proper app **icon** for the window, taskbar and desktop launcher.
- Uses the **Expressway** font if you have it installed, with slightly larger text.

**Fixed**
- Intel Macs: install no longer tries to compile audio libraries.
- Online lookup finds far more songs: Spotify titles are cleaned up ("feat.", "(with …)", "- Remix") and the main artist is used; same-titled songs by other artists are rejected.
- Analysis no longer fails with "MemoryError" when memory is low; those tracks are retried automatically.
- No more false "Another job is still running" when one step starts the next.

**Changed**
- Energy is no longer shown or used in scores (the estimate wasn't reliable).
- Time signature only shows when a track is 3/4; Heard key and Time moved into the song card.
- Folders can't be created any more (existing ones still work); sidebar filters are Mixes and Imported.

## 0.2.0 — 2026-12-19

First version for other people to try.

- **Double-click install and update:** `install.bat` / `update.bat` on Windows, `install.command` / `update.command` on Mac. The installer adds a desktop icon.
- **Update notice:** the app tells you when a new version is out (can be turned off in Settings).
- **Library:** import music folders, Spotify playlists and Apple Music / iTunes playlists; your own playlists, mixes and folders in a Spotify-style sidebar.
- **BPM, key and energy:** local analysis plus GetSongBPM lookup, half/double fixes, "needs checking" flags, one-click Confirm / Use / Edit.
- **Pair scores:** heard key after stretching, BPM, energy and tags; 3/4 and 4/4 kept apart; adjustable weights.
- **Mix ordering:** build a set along a BPM curve, lock tracks, drag to reorder, regenerate; export TXT, CSV and M3U.
- Imports run step by step: playlists appear first, then BPMs are looked up one track at a time.
