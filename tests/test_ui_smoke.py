from dataclasses import dataclass

from bpmmonster import library as lib
from bpmmonster.model.values import Candidate, Source
from bpmmonster.pipeline import resolve_track
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect
from bpmmonster.ui.main_window import MainWindow


@dataclass
class Info:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None = None
    genre: str | None = None


def make_db(tmp_path):
    db = tmp_path / "lib.sqlite"
    conn = connect(db)
    a, _ = T.upsert_file_track(conn, Info(str(tmp_path / "a.wav"), "h1", "Track One", "DJ A", genre="Reggaeton"))
    b, _ = T.upsert_file_track(conn, Info(str(tmp_path / "b.wav"), "h2", "Track Two", "DJ B"))
    T.set_candidate(conn, a, Candidate("bpm", "184.10", Source.ANALYSIS, 0.62))  # → halved to 92.05, flagged
    T.set_candidate(conn, b, Candidate("bpm", "124.00", Source.ANALYSIS, 0.7))
    resolve_track(conn, a)
    resolve_track(conn, b)
    conn.commit()
    conn.close()
    return db, a


def test_window_lists_filters_and_fixes(tmp_path, qtbot):
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    assert win.proxy.rowCount() == 2

    win.search.setText("track one")
    assert win.proxy.rowCount() == 1
    win.search.setText("")

    win.checks_only.setChecked(True)
    assert win.proxy.rowCount() == 1  # only the halved track needs checking

    win.select_track(a)
    assert win.detail.track_id == a
    assert lib.track_detail(win.conn, a).fields["bpm"].resolved == "92.05"
    assert "Halved" in win.detail.reason.text()
    assert win.next_card is not None

    win.detail.confirm("bpm")
    assert lib.track_detail(win.conn, a).row.manual == frozenset({"bpm"})
    assert win.proxy.rowCount() == 0  # confirmed → no longer needs checking
    win.close()


def test_sidebar_playlists(tmp_path, qtbot):
    from bpmmonster.store import lists as LS
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    lid = win.sidebar.create("playlist", name="Warmup")
    assert win.view_title.text() == "Warmup"
    assert win.proxy.rowCount() == 0
    win.sidebar.add_tracks_to(lid, [a])
    assert win.proxy.rowCount() == 1
    win.sidebar.select(lib.CHECKS)
    assert win.view_title.text() == "Needs checking"
    win._remove_from_view  # exists
    win.sidebar.select(lib.View("list", lid))
    win._remove_from_view([a])
    assert LS.list_track_ids(win.conn, lid) == []
    win.close()


def test_tags_hard_cut_and_settings_dialog(tmp_path, qtbot, monkeypatch):
    from bpmmonster import settings
    from bpmmonster.harmony.scoring import Weights
    from bpmmonster.ui.settings_dialog import SettingsDialog
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.select_track(a)
    win.detail.tags_edit.setText("latin, peak")
    win.detail.tags_edit.editingFinished.emit()
    assert lib.track_detail(win.conn, a).row.tags == ("latin", "peak")
    win.detail.hard_cut.setChecked(True)
    assert lib.track_detail(win.conn, a).row.allow_hard_cut

    dlg = SettingsDialog()
    qtbot.addWidget(dlg)
    dlg.spins["key"].setValue(55)
    dlg.keylock.setChecked(True)
    dlg.save()
    assert settings.weights() == Weights(key=55, bpm=30, energy=0, tags=15)  # energy is switched off
    assert settings.stretch_mode() == "keylock"
    win.close()


def test_build_mix_from_ui(tmp_path, qtbot):
    from bpmmonster.store import lists as LS
    from bpmmonster.store import mixes as M
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    mix = win.sidebar.create("mix", name="Friday")
    win.sidebar.add_tracks_to(mix, [r.id for r in lib.track_rows(win.conn)])
    win.sidebar.select(lib.View("list", mix))
    s = M.MixSettings(start_bpm=90, end_bpm=125, length=2, pool="self")
    win.run_mix_build(mix, s, budget_s=0.2, wait=True)   # synchronous for tests
    assert len(LS.list_track_ids(win.conn, mix)) == 2
    assert win.card_stack.currentWidget() is win.next_card  # best next stays visible in mixes
    assert not win.act_curve.isHidden()
    win.show_curve()
    assert not win.curve_window.isHidden()
    assert win.model.columns()[0] == "#"
    assert win.model.columnCount() == len(win.model.columns())
    first = LS.list_track_ids(win.conn, mix)[0]
    M.set_lock(win.conn, mix, first, True)
    win.refresh()
    assert M.locks(win.conn, mix) == {0: first}
    assert win.model.data(win.model.index(0, win.model.columns().index(""))) == "🔒"
    rows = lib.set_rows(win.conn, mix)
    assert rows[0].position == 1 and len(rows) == 2
    win.close()


def test_streaming_sources_show_in_sidebar(tmp_path, qtbot):
    from bpmmonster.importers.spotify import SpotifyPlaylist, SpotifyTrack
    from bpmmonster.pipeline import import_spotify_playlist
    from bpmmonster.store import lists as LS
    from bpmmonster.ui.import_dialogs import PlaylistPicker
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    import_spotify_playlist(win.conn, SpotifyPlaylist("abc", "Steroids", "s1", 1, "me"),
                            [SpotifyTrack("t1", "Bruja", "Artist A", 201.0)])
    win.sidebar.reload()
    sid = next(s.id for s in LS.all_sources(win.conn) if s.kind == "spotify")
    win.sidebar.select(lib.View("source", sid))
    assert win.view_title.text() == "Steroids"
    assert win.proxy.rowCount() == 1
    assert "without BPM" in win.count_label.text()

    picker = PlaylistPicker([("p1", "One · 3 tracks", False), ("p2", "Two · 1 track", True)])
    qtbot.addWidget(picker)
    assert picker.selected_ids() == ["p2"]
    picker.set_all(True)
    assert picker.selected_ids() == ["p1", "p2"]
    win.close()


def test_update_banner(tmp_path, qtbot, monkeypatch):
    from bpmmonster import settings, updates
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.show()
    assert win.update_banner.isHidden()
    win.update_banner.show_release(updates.Release("9.0.0", "https://example.invalid/r", "notes"))
    assert win.update_banner.isVisible() and "9.0.0" in win.update_banner.label.text()
    win.update_banner._skip()
    assert win.update_banner.isHidden() and settings.skipped_version() == "9.0.0"
    win.close()


def test_chained_jobs_start_without_busy_popup(tmp_path, qtbot, monkeypatch):
    """A step that starts the next step from its done-handler must not hit 'Another job is still running'."""
    from PySide6.QtWidgets import QMessageBox
    popups = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: popups.append(a))
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    ran = []

    def second_done(msg, ok):
        ran.append(msg)
        win._job_done(msg, ok)

    def first_done(msg, ok):
        win._job_done(msg, ok)
        win._run(lambda conn, p: "two", "step 2", on_done=second_done)

    win._run(lambda conn, p: "one", "step 1", on_done=first_done)
    qtbot.waitUntil(lambda: ran == ["two"], timeout=5000)
    assert popups == []
    assert not win._busy()
    win.close()


def test_import_songs_goes_into_the_open_playlist(tmp_path, qtbot, monkeypatch):
    from bpmmonster.store import lists as LS
    from bpmmonster.ui import main_window as MW
    db, _ = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    pl = LS.create_list(win.conn, "Set", "playlist")
    seen = []
    monkeypatch.setattr(MW.QFileDialog, "getOpenFileNames", lambda *a, **k: (["x.mp3"], ""))
    monkeypatch.setattr(MW, "add_songs_job", lambda paths, lid: seen.append((paths, lid)))
    monkeypatch.setattr(win, "_run", lambda *a, **k: None)
    win.import_songs()
    win._view_changed(lib.View("list", pl))
    win.import_songs()
    assert seen == [(["x.mp3"], None), (["x.mp3"], pl)]


def test_remove_from_library_asks_first(tmp_path, qtbot, monkeypatch):
    from bpmmonster.ui import main_window as MW
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.select_track(a)
    monkeypatch.setattr(MW.QMessageBox, "question", lambda *x, **k: MW.QMessageBox.No)
    win._remove_from_library([a])
    assert win.proxy.rowCount() == 2
    monkeypatch.setattr(MW.QMessageBox, "question", lambda *x, **k: MW.QMessageBox.Yes)
    win._remove_from_library([a])
    assert win.proxy.rowCount() == 1
    assert T.get_track(win.conn, a) is None


def test_opening_the_app_drops_an_impossible_saved_bpm(tmp_path, qtbot):
    db, a = make_db(tmp_path)
    conn = connect(db)
    with conn:
        conn.execute("UPDATE candidates SET value = '486.00', source = 'getsongbpm' WHERE track_id = ?", (a,))
        conn.execute("UPDATE resolved SET value = '486.00' WHERE track_id = ? AND field = 'bpm'", (a,))
    conn.close()
    win = MainWindow(db)
    qtbot.addWidget(win)
    assert lib.track_detail(win.conn, a).fields["bpm"].resolved is None


def test_best_next_shows_artist_and_a_long_list(tmp_path, qtbot):
    from PySide6.QtWidgets import QLabel
    db, a = make_db(tmp_path)
    conn = connect(db)
    with conn:
        for i in range(210):
            t = conn.execute("INSERT INTO tracks (title, artist, spotify_id) VALUES (?, ?, ?)",
                             (f"Song {i} " + "very long " * 12, f"Artist {i}", f"next{i}")).lastrowid
            conn.execute("INSERT INTO candidates (track_id, field, source, value, confidence) "
                         "VALUES (?, 'bpm', 'manual', '100', 1)", (t,))
            conn.execute("INSERT INTO candidates (track_id, field, source, value, confidence) "
                         "VALUES (?, 'bpm', 'manual', '100', 1) ON CONFLICT DO UPDATE SET value = '100'", (a,))
    from bpmmonster.pipeline import resolve_track
    with conn:
        for (t,) in conn.execute("SELECT id FROM tracks").fetchall():
            resolve_track(conn, t)
    conn.close()
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.resize(1400, 860)
    win.show()
    win.next_card.show_track(a)
    qtbot.wait(50)
    grid = win.next_card.grid
    assert grid.rowCount() == 201  # header + 200 songs, the most it shows
    assert grid.itemAtPosition(200, 0).widget().isVisible()
    assert grid.itemAtPosition(0, 1).widget().text() == "Artist"
    assert grid.itemAtPosition(1, 1).widget().full_text.startswith("Artist ")
    title = grid.itemAtPosition(1, 0).widget()
    assert title.text().endswith("…") and "very long" in title.toolTip()
    assert win.next_card.height() > win.table.height()
    sort = win.next_card.sort
    assert [sort.itemData(i) for i in range(sort.count())] == ["score", "bpm_key", "bpm", "key"]
    for i in range(sort.count()):
        sort.setCurrentIndex(i)
    win.next_card.sort.setCurrentIndex(win.next_card.sort.findData("bpm"))
    assert win.next_card.grid.itemAtPosition(1, 0) is not None and win.next_card.track_id == a


def test_album_message_clears_and_albumless_file_is_read_once(tmp_path, qtbot, monkeypatch):
    db, a = make_db(tmp_path)
    conn = connect(db)
    with conn:
        conn.execute("UPDATE tracks SET album = 'x'")
        conn.execute("UPDATE tracks SET album = NULL, path = 'C:/none.wav', status = 'ok' WHERE id = ?", (a,))
    conn.close()
    from types import SimpleNamespace
    monkeypatch.setattr("bpmmonster.importers.folder.read_file_info", lambda p: SimpleNamespace(album=None))
    win = MainWindow(db)
    qtbot.addWidget(win)
    win.backfill_albums_if_needed()
    assert "Reading album names" in win.status_label.text()
    qtbot.waitUntil(lambda: not win._job_active, timeout=5000)
    assert win.status_label.text() == ""
    win.backfill_albums_if_needed()
    assert not win._job_active  # nothing left to read
