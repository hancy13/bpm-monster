# src/bpmmonster/library.py
"""What the UI reads and changes, without any Qt, so it is easy to test."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bpmmonster.model.values import FIELDS, Candidate, Flag, Source
from bpmmonster.pipeline import resolve_track, set_manual
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T

if TYPE_CHECKING:
    from bpmmonster.harmony.scoring import PairScore

FLAG_LABELS = {
    Flag.HALF_DOUBLE: "½/×2 applied",
    Flag.DISAGREEMENT: "sources disagree",
    Flag.TRIPLET: "2:3 relation",
    Flag.OUTSIDE_GENRE: "outside genre range",
    Flag.LOW_CONFIDENCE: "low confidence",
}
CHECK_FLAGS = {Flag.HALF_DOUBLE, Flag.DISAGREEMENT, Flag.TRIPLET, Flag.OUTSIDE_GENRE}
SOURCE_LABELS = {
    Source.MANUAL: "You",
    Source.ANALYSIS: "Analysis",
    Source.FILE_TAG: "File tag",
    Source.GETSONGBPM: "GetSongBPM",
    Source.SPOTIFY: "Spotify",
}
TIME_SIGNATURES = ("4/4", "3/4")


@dataclass(frozen=True)
class TrackRow:
    id: int
    artist: str
    title: str
    has_audio: bool
    bpm: str | None
    key: str | None
    energy: str | None
    time_signature: str
    genre: str | None
    status: str
    flags: tuple[str, ...]
    manual: frozenset[str]
    bpm_mark: str | None = None   # "½" or "×2" when the BPM was halved/doubled
    tags: tuple[str, ...] = ()
    album: str | None = None
    allow_hard_cut: bool = False

    @property
    def needs_check(self) -> bool:
        return self.status != "ok" or any(f in CHECK_FLAGS for f in self.flags)


@dataclass(frozen=True)
class FieldDetail:
    field: str
    resolved: str | None
    confidence: float
    flags: tuple[str, ...]
    candidates: list[Candidate]


@dataclass(frozen=True)
class TrackDetail:
    row: TrackRow
    path: str | None
    status_reason: str | None
    fields: dict[str, FieldDetail]
    lookup: L.LookupRecord | None


def _rows(conn: sqlite3.Connection, records: list[sqlite3.Row]) -> list[TrackRow]:
    """_row for many tracks. Use this for lists: reading them one by one makes the window lag."""
    values = T.values_for(conn, (r["id"] for r in records))
    return [_make_row(r, *values[r["id"]]) for r in records]


def _row(conn: sqlite3.Connection, r: sqlite3.Row) -> TrackRow:
    return _rows(conn, [r])[0]


def _make_row(r: sqlite3.Row, res: dict, cands: list[Candidate], tags: list[str]) -> TrackRow:
    flags = tuple(dict.fromkeys(f for v in res.values() for f in v.flags))
    return TrackRow(
        id=r["id"], artist=r["artist"], title=r["title"], has_audio=r["path"] is not None,
        bpm=res["bpm"].value if "bpm" in res else None,
        key=res["key"].value if "key" in res else None,
        energy=res["energy"].value if "energy" in res else None,
        time_signature=r["time_signature"], genre=r["genre"], status=r["status"], flags=flags,
        manual=frozenset(c.field for c in cands if c.source == Source.MANUAL),
        bpm_mark=_bpm_mark(res.get("bpm"), cands),
        tags=tuple(tags), allow_hard_cut=bool(r["allow_hard_cut"]),
        album=r["album"] if "album" in r.keys() else None,
    )


def _bpm_mark(rv, cands) -> str | None:
    if rv is None or rv.value is None or Flag.HALF_DOUBLE not in rv.flags:
        return None
    raw = [float(c.value) for c in cands if c.field == "bpm" and c.source == Source.ANALYSIS]
    if not raw:
        return None
    return "½" if float(rv.value) < raw[0] else "×2"


def _fmt(v: str | float | None) -> str:
    if v is None:
        return "–"
    f = float(v)
    return f"{f:.0f}" if abs(f - round(f)) < 0.05 else f"{f:.1f}"


def explain(detail: "TrackDetail", field: str = "bpm") -> str | None:
    """One sentence saying why a value was flagged, like the mockup's amber note."""
    from bpmmonster.resolve.genres import match_genre
    fd = detail.fields[field]
    if fd.resolved is None or not fd.flags or field not in ("bpm", "key"):
        return None
    by_src = {c.source: c.value for c in fd.candidates}
    genre = match_genre(detail.row.genre, detail.path)
    parts = []
    if field == "bpm":
        val = float(fd.resolved)
        online = by_src.get(Source.GETSONGBPM)
        if Flag.HALF_DOUBLE in fd.flags and Source.ANALYSIS in by_src:
            raw = float(by_src[Source.ANALYSIS])
            verb = "Halved" if val < raw else "Doubled"
            s = f"{verb} {_fmt(raw)} to {_fmt(val)}"
            why = []
            if genre and genre.lo <= val <= genre.hi:
                why.append(f"fits {genre.name} ({_fmt(genre.lo)}–{_fmt(genre.hi)})")
            if online and abs(float(online) - val) / val < 0.02:
                why.append("matches online")
            parts.append(s + (": " + " and ".join(why) if why else ""))
        if Flag.DISAGREEMENT in fd.flags:
            vals = ", ".join(f"{SOURCE_LABELS.get(c.source, c.source)} {_fmt(c.value)}" for c in fd.candidates)
            parts.append(f"Sources disagree ({vals})")
        if Flag.TRIPLET in fd.flags:
            parts.append("Two sources are in a 2:3 ratio, so listen to check which feel is right")
        if Flag.OUTSIDE_GENRE in fd.flags and genre:
            parts.append(f"{_fmt(val)} is outside the usual {genre.name} range "
                         f"({_fmt(genre.lo)}–{_fmt(genre.hi)})")
    else:
        if Flag.DISAGREEMENT in fd.flags:
            vals = ", ".join(f"{SOURCE_LABELS.get(c.source, c.source)} {c.value}" for c in fd.candidates)
            parts.append(f"Sources disagree ({vals})")
    return ". ".join(parts) or None


@dataclass(frozen=True)
class NextTrack:
    row: TrackRow
    score: "PairScore"


def facts(row: TrackRow, stretch_mode: str = "inherit"):
    from bpmmonster.harmony.scoring import ENERGY_ENABLED, TrackFacts
    return TrackFacts(
        bpm=float(row.bpm) if row.bpm else None, key=row.key,
        energy=float(row.energy) if row.energy and ENERGY_ENABLED else None,
        tags=frozenset(row.tags), genre=row.genre, time_signature=row.time_signature,
        allow_hard_cut=row.allow_hard_cut, stretch_mode=stretch_mode)


def style_words(row: TrackRow) -> set[str]:
    """Genre + tags, lower-cased: what 'same style' compares."""
    words = {t.strip().lower() for t in row.tags if t.strip()}
    if row.genre:  # "idm; electronica; electronic" counts as three genres
        import re
        words |= {g.strip().lower() for g in re.split(r"[;,/|]", row.genre) if g.strip()}
    return words


# "Closest BPM + key" sort: a clashing key counts like being this much further away in tempo,
# a partly fitting key like a share of it.
KEY_CLASH_AS_BPM = 0.05


def best_next(conn: sqlite3.Connection, track_id: int, limit: int = 15, weights=None,
              pitch: bool | None = None, pool: set[int] | None = None,
              same_style: bool = False, sort: str = "score") -> list[NextTrack]:
    """Tracks that mix well after `track_id`. `pool` limits where they come from (None = whole
    library); `same_style` keeps only tracks sharing the genre or a tag.
    `sort`: "score"; "bpm" = closest tempo (half/double counts as close); "key" = best fitting key,
    closest tempo among equals; "bpm_key" = closest tempo with keys that don't fit pushed down
    (see KEY_CLASH_AS_BPM)."""
    from bpmmonster import settings
    from bpmmonster.harmony.scoring import score_pair
    weights = weights or settings.weights()
    pitch = (settings.stretch_mode() == "pitch") if pitch is None else pitch
    me_r = T.get_track(conn, track_id)
    me = _row(conn, me_r)
    if me.bpm is None:
        return []
    a = facts(me)
    my_bpm = float(me.bpm)
    mine = style_words(me)
    if same_style and not mine:
        return []
    out, seen = [], {_song_key(me)}
    records = [r for r in T.list_tracks(conn) if r["id"] != track_id and (pool is None or r["id"] in pool)]
    for r, row in zip(records, _rows(conn, records)):
        if row.bpm is None:
            continue
        if same_style and not (mine & style_words(row)):
            continue
        key = _song_key(row)
        if key[1] and key in seen:  # the same song twice (file + Spotify copy) shows once
            continue
        seen.add(key)
        b_bpm = float(row.bpm)
        if min(abs(b_bpm * m - my_bpm) / my_bpm for m in (0.5, 1.0, 2.0)) > 0.10:
            continue
        s = score_pair(a, facts(row, r["stretch_mode"]), weights, pitch)
        out.append(NextTrack(row, s))
    if sort == "bpm":
        out.sort(key=lambda n: (n.score.blocked, round(n.score.bpm_diff or 0.0, 4), -n.score.total))
    elif sort == "bpm_key":
        def distance(n: NextTrack) -> float:
            return (n.score.bpm_diff or 0.0) + KEY_CLASH_AS_BPM * (1 - n.score.key / 100)
        out.sort(key=lambda n: (n.score.blocked, round(distance(n), 4), -n.score.total))
    elif sort == "key":
        out.sort(key=lambda n: (n.score.blocked, -n.score.key, round(n.score.bpm_diff or 0.0, 4), -n.score.total))
    else:
        out.sort(key=lambda n: (n.score.blocked, -n.score.total))
    return out[:limit]


def set_tags(conn: sqlite3.Connection, track_id: int, text: str) -> None:
    with conn:
        T.set_tags(conn, track_id, text.split(","))


def set_allow_hard_cut(conn: sqlite3.Connection, track_id: int, allow: bool) -> None:
    with conn:
        T.set_track_field(conn, track_id, "allow_hard_cut", int(allow))


@dataclass(frozen=True)
class View:
    """What the track table shows: everything, or one sidebar item."""
    kind: str = "all"          # all | checks | list | source
    id: int | None = None


ALL = View()
CHECKS = View("checks")


def view_track_ids(conn: sqlite3.Connection, view: View) -> list[int] | None:
    """Track ids in the view's own order, or None for the whole library."""
    from bpmmonster.store import lists as LS
    if view.kind == "list":
        return LS.list_track_ids(conn, view.id)
    if view.kind == "source":
        return LS.source_track_ids(conn, view.id)
    return None


def _fold(text: str) -> list[str]:
    """'Rosalía – Malamente!' -> ['rosalia', 'malamente']: lower-case, no accents or punctuation."""
    import re
    import unicodedata
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain) or ([text.lower()] if text.strip() else [])


def search_score(query: str, row: TrackRow, typos: bool = True) -> float:
    """How well a track matches what was typed; 0 = not a match.

    Every typed word must match a word of the title, artist, album, genre or tags: as the start
    of a word ("mad" -> Madonna), inside it (3+ letters), or with a small typo (4+ letters).
    Words can be in any order. Title matches rank above artist, artist above the rest."""
    from difflib import SequenceMatcher
    words = _fold(query)
    if not words:
        return 1.0
    fields = [(_fold(row.title), 3.0), (_fold(row.artist), 2.0),
              (_fold(f"{row.album or ''} {row.genre or ''} {' '.join(row.tags)}"), 1.0)]
    total = 0.0
    for w in words:
        best = 0.0
        for toks, weight in fields:
            for t in toks:
                if t == w:
                    m = 1.0
                elif t.startswith(w):
                    m = 0.9
                elif len(w) >= 3 and w in t:
                    m = 0.6
                elif typos and len(w) >= 4 and abs(len(t) - len(w)) <= 2 and SequenceMatcher(None, w, t).ratio() >= 0.8:
                    m = 0.5  # typo: "madona", "burail"
                else:
                    continue
                best = max(best, m * weight)
        if best == 0.0:
            return 0.0
        total += best
    if fields[0][0][:1] and fields[0][0][0].startswith(words[0]):
        total += 1.0  # the title starts with what you typed
    return total


def track_rows(conn: sqlite3.Connection, search: str = "", checks_only: bool = False,
               view: View = ALL) -> list[TrackRow]:
    needle = search.strip()
    checks_only = checks_only or view.kind == "checks"
    ids = view_track_ids(conn, view)
    if ids is None:
        source = T.list_tracks(conn)
    else:
        source = T.get_tracks(conn, ids)
    candidates = [row for row in _rows(conn, source) if not checks_only or row.needs_check]
    if not needle:
        return candidates
    # exact words/starts first; typo-tolerant only if that finds nothing (it's much slower)
    scores = {row.id: search_score(needle, row, typos=False) for row in candidates}
    if not any(v > 0 for v in scores.values()):
        scores = {row.id: search_score(needle, row) for row in candidates}
    rows = [row for row in candidates if scores[row.id] > 0]
    rows.sort(key=lambda r: -scores[r.id])  # best matches first; stable for equal scores
    return rows


def track_detail(conn: sqlite3.Connection, track_id: int) -> TrackDetail:
    r = T.get_track(conn, track_id)
    if r is None:
        raise ValueError(f"no track with id {track_id}")
    res = T.get_resolved(conn, track_id)
    cands = T.get_candidates(conn, track_id)
    fields = {}
    for f in FIELDS:
        rv = res.get(f)
        fields[f] = FieldDetail(f, rv.value if rv else None, rv.confidence if rv else 0.0,
                                rv.flags if rv else (), [c for c in cands if c.field == f])
    return TrackDetail(_row(conn, r), r["path"], r["status_reason"], fields,
                       L.get_lookup(conn, track_id, Source.GETSONGBPM))


def confirm_value(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    rv = T.get_resolved(conn, track_id).get(field)
    if rv is None or rv.value is None:
        raise ValueError(f"track {track_id} has no {field} to confirm")
    set_manual(conn, track_id, field, rv.value)


def use_candidate(conn: sqlite3.Connection, track_id: int, field: str, source: str) -> None:
    match = [c for c in T.get_candidates(conn, track_id, field) if c.source == source]
    if not match:
        raise ValueError(f"track {track_id} has no {field} from {source}")
    set_manual(conn, track_id, field, match[0].value)


def clear_manual(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    with conn:
        T.delete_candidate(conn, track_id, field, Source.MANUAL)
        resolve_track(conn, track_id)


def set_time_signature(conn: sqlite3.Connection, track_id: int, value: str) -> None:
    if value not in TIME_SIGNATURES:
        raise ValueError(f"time signature must be one of {TIME_SIGNATURES}")
    with conn:
        T.set_track_field(conn, track_id, "time_signature", value)


def set_genre(conn: sqlite3.Connection, track_id: int, genre: str) -> None:
    with conn:
        T.set_track_field(conn, track_id, "genre", genre.strip() or None)
        resolve_track(conn, track_id)  # genre changes the half/double decision


@dataclass(frozen=True)
class MixBuild:
    order: list[int]
    targets: list[float]
    notes: list[str]
    skipped_no_bpm: int


def pool_track_ids(conn: sqlite3.Connection, list_id: int, pool: str) -> list[int]:
    from bpmmonster.store import lists as LS
    if pool == "self":
        return LS.list_track_ids(conn, list_id)
    if pool == "all":
        return [r["id"] for r in T.list_tracks(conn)]
    kind, _, ident = pool.partition(":")
    if kind == "list":
        return LS.list_track_ids(conn, int(ident))
    if kind == "source":
        return LS.source_track_ids(conn, int(ident))
    raise ValueError(f"unknown pool {pool!r}")


def _facts_for(conn: sqlite3.Connection, ids: list[int]) -> dict:
    records = T.get_tracks(conn, ids)
    return {r["id"]: facts(row, r["stretch_mode"]) for r, row in zip(records, _rows(conn, records))}


def _song_key(row: TrackRow) -> tuple[str, str]:
    from bpmmonster.lookup.matching import normalize_artist, normalize_title
    return normalize_artist(row.artist), normalize_title(row.title)


def _one_per_song(conn: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Duplicate files of the same song count once. Earlier ids win (locks come first)."""
    seen, out = set(), []
    for row in _rows(conn, T.get_tracks(conn, dict.fromkeys(ids))):
        tid, key = row.id, _song_key(row)
        if key[1] and key in seen:
            continue
        seen.add(key)
        out.append(tid)
    return out


def build_mix(conn: sqlite3.Connection, list_id: int, s, budget_s: float = 2.0, seed: int = 0,
              weights=None, pitch: bool | None = None) -> MixBuild:
    """Order tracks from the pool along the curve and save the result as the mix's track list."""
    from bpmmonster import settings as S
    from bpmmonster.ordering.search import MixRequest, build_order
    from bpmmonster.store import mixes as M
    weights = weights or S.weights()
    pitch = (S.stretch_mode() == "pitch") if pitch is None else pitch
    M.save_settings(conn, list_id, s)
    locks = M.locks(conn, list_id)
    ids = _one_per_song(conn, list(locks.values()) + pool_track_ids(conn, list_id, s.pool))
    pool = _facts_for(conn, ids)
    skipped = sum(1 for f in pool.values() if not f.bpm)
    req = MixRequest(s.start_bpm, s.end_bpm, s.length, s.shape, s.energy_rising, locks,
                     budget_s=budget_s, seed=seed)
    res = build_order(pool, req, weights, pitch)
    M.set_order(conn, list_id, res.order)
    for t in locks.values():  # set_order keeps locks only for tracks still in the mix
        M.set_lock(conn, list_id, t, True)
    notes = list(res.notes) + ([f"{skipped} pool tracks have no BPM and were skipped"] if skipped else [])
    return MixBuild(res.order, res.targets, notes, skipped)


def mix_transitions(conn: sqlite3.Connection, list_id: int, weights=None, pitch: bool | None = None):
    from bpmmonster import settings as S
    from bpmmonster.ordering.transitions import transitions
    from bpmmonster.store import lists as LS
    weights = weights or S.weights()
    pitch = (S.stretch_mode() == "pitch") if pitch is None else pitch
    order = [t for t in LS.list_track_ids(conn, list_id)]
    facts_ = _facts_for(conn, order)
    order = [t for t in order if facts_.get(t) and facts_[t].bpm]
    return transitions(order, facts_, weights, pitch)


def set_rows(conn: sqlite3.Connection, list_id: int):
    from bpmmonster.export import SetRow
    from bpmmonster.store import lists as LS
    order = LS.list_track_ids(conn, list_id)
    trans = {t.to_id: t for t in mix_transitions(conn, list_id)}
    rows = []
    for i, tid in enumerate(order, start=1):
        r = T.get_track(conn, tid)
        row = _row(conn, r)
        t = trans.get(tid)
        notes = "" if t is None else " · ".join((f"score {t.score.total}",) + t.warnings)
        rows.append(SetRow(i, row.title, row.artist, _fmt(row.bpm) if row.bpm else None, row.key,
                           t.heard_key if t else row.key, t.stretch_pct if t else None, notes, r["path"]))
    return rows
