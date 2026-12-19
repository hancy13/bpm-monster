"""SQLite connection and schema."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  artist TEXT NOT NULL DEFAULT '',
  album TEXT,
  duration REAL,
  path TEXT UNIQUE,
  file_hash TEXT,
  analyzed_hash TEXT,
  spotify_id TEXT UNIQUE,
  apple_id TEXT UNIQUE,
  genre TEXT,
  time_signature TEXT NOT NULL DEFAULT '4/4' CHECK (time_signature IN ('4/4', '3/4')),
  allow_hard_cut INTEGER NOT NULL DEFAULT 0,
  stretch_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (stretch_mode IN ('inherit', 'pitch', 'keylock')),
  status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'missing', 'failed')),
  status_reason TEXT,
  energy_raw REAL,
  added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_tracks_hash ON tracks(file_hash);
CREATE TABLE IF NOT EXISTS candidates (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  field TEXT NOT NULL CHECK (field IN ('bpm', 'key', 'energy')),
  source TEXT NOT NULL,
  value TEXT NOT NULL,
  confidence REAL NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (track_id, field, source)
);
CREATE TABLE IF NOT EXISTS resolved (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  field TEXT NOT NULL,
  value TEXT,
  confidence REAL NOT NULL,
  flags TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (track_id, field)
);
CREATE TABLE IF NOT EXISTS lookups (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  source TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('matched', 'suggested', 'no_match', 'error')),
  match_score REAL,
  hit_title TEXT,
  hit_artist TEXT,
  hit_bpm REAL,
  hit_key TEXT,
  error TEXT,
  fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (track_id, source)
);
CREATE TABLE IF NOT EXISTS lists (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('playlist', 'mix', 'folder')),
  parent_id INTEGER REFERENCES lists(id) ON DELETE CASCADE,
  pinned INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS list_tracks (
  list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  PRIMARY KEY (list_id, track_id)
);
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('folder', 'spotify', 'apple')),
  location TEXT NOT NULL,
  name TEXT NOT NULL,
  meta TEXT NOT NULL DEFAULT '{}',
  UNIQUE (kind, location)
);
CREATE TABLE IF NOT EXISTS track_tags (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  tag TEXT NOT NULL,
  PRIMARY KEY (track_id, tag)
);
CREATE TABLE IF NOT EXISTS mix_settings (
  list_id INTEGER PRIMARY KEY REFERENCES lists(id) ON DELETE CASCADE,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mix_locks (
  list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  PRIMARY KEY (list_id, track_id)
);
CREATE TABLE IF NOT EXISTS source_tracks (
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  PRIMARY KEY (source_id, track_id)
);
PRAGMA user_version = 6;
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sources)")}
    if "meta" not in cols:
        conn.execute("ALTER TABLE sources ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")
        conn.commit()
    if "album" not in {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}:
        conn.execute("ALTER TABLE tracks ADD COLUMN album TEXT")
        conn.commit()
    return conn
