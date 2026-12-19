"""Spotify: OAuth PKCE login (user's own developer app) and playlist reading.

Checked against Spotify's Web API docs on 2026-12-19: playlist items are read from
GET /v1/playlists/{id}/items (the /tracks path is deprecated), each entry's object is in
"item" (formerly "track"), and a playlist's track count is in "items.total" (formerly
"tracks.total"). The old names are still read as a fallback.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

AUTH = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = "playlist-read-private playlist-read-collaborative"


class SpotifyError(Exception):
    pass


@dataclass(frozen=True)
class SpotifyPlaylist:
    id: str
    name: str
    snapshot_id: str
    total: int
    owner: str


@dataclass(frozen=True)
class SpotifyTrack:
    id: str
    title: str
    artist: str
    duration: float | None
    album: str | None = None


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(client_id: str, challenge: str, state: str, port: int = PORT) -> str:
    return AUTH + "?" + urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": f"http://127.0.0.1:{port}/callback",
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state, "scope": SCOPES})


def wait_for_code(state: str, port: int = PORT, timeout: float = 180) -> str:
    """Serve one request on the loopback redirect and return the auth code."""
    box: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            box.update({k: v[0] for k, v in q.items()})
            ok = q.get("state", [""])[0] == state and "code" in q
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "BPM Monster is connected to Spotify. You can close this tab." if ok else \
                  "Spotify login failed. Go back to BPM Monster and try again."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><p>{msg}</p></body></html>".encode())

        def log_message(self, *args):  # keep the console quiet (and codes out of logs)
            pass

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 0.5
    deadline = time.monotonic() + timeout
    try:
        while not box and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if not box:
        raise SpotifyError("timed out waiting for the Spotify login")
    if box.get("state") != state:
        raise SpotifyError("login state didn't match; please try again")
    if "error" in box or "code" not in box:
        raise SpotifyError(f"Spotify login was cancelled ({box.get('error', 'no code')})")
    return box["code"]


def exchange_code(client_id: str, code: str, verifier: str, port: int = PORT,
                  transport: httpx.BaseTransport | None = None) -> dict:
    with httpx.Client(transport=transport, timeout=20) as http:
        r = http.post(TOKEN, data={"grant_type": "authorization_code", "code": code,
                                   "redirect_uri": f"http://127.0.0.1:{port}/callback",
                                   "client_id": client_id, "code_verifier": verifier})
    if r.status_code != 200:
        raise SpotifyError(f"token exchange failed ({r.status_code})")
    d = r.json()
    return {"access_token": d["access_token"], "refresh_token": d.get("refresh_token"),
            "expires_at": time.time() + d.get("expires_in", 3600) - 60}


class SpotifyClient:
    def __init__(self, client_id: str, tokens: dict, on_tokens: Callable[[dict], None],
                 transport: httpx.BaseTransport | None = None):
        self.client_id = client_id
        self.tokens = dict(tokens)
        self.on_tokens = on_tokens
        self.http = httpx.Client(transport=transport, timeout=20)
        self._lock = threading.Lock()

    def _refresh(self) -> None:
        r = self.http.post(TOKEN, data={"grant_type": "refresh_token", "refresh_token": self.tokens["refresh_token"],
                                        "client_id": self.client_id})
        if r.status_code != 200:
            raise SpotifyError("Spotify login expired; connect again in Settings")
        d = r.json()
        self.tokens.update(access_token=d["access_token"], expires_at=time.time() + d.get("expires_in", 3600) - 60)
        if d.get("refresh_token"):
            self.tokens["refresh_token"] = d["refresh_token"]
        self.on_tokens(dict(self.tokens))

    def _get(self, url: str, params: dict | None = None) -> dict:
        with self._lock:
            if time.time() >= self.tokens.get("expires_at", 0):
                self._refresh()
        for attempt in range(3):
            r = self.http.get(url, params=params, headers={"Authorization": f"Bearer {self.tokens['access_token']}"})
            if r.status_code == 429:
                time.sleep(min(10, int(r.headers.get("Retry-After", "1"))))
                continue
            if r.status_code == 401 and attempt == 0 and self.tokens.get("refresh_token"):
                self._refresh()
                continue
            if r.status_code != 200:
                raise SpotifyError(f"Spotify returned {r.status_code} for {urlparse(url).path}")
            return r.json()
        raise SpotifyError("Spotify is rate-limiting; try again in a minute")

    def _pages(self, url: str, params: dict):
        data = self._get(url, params)
        while True:
            yield from data.get("items", [])
            if not data.get("next"):
                return
            data = self._get(data["next"])

    def playlists(self) -> list[SpotifyPlaylist]:
        out = []
        for p in self._pages(f"{API}/me/playlists", {"limit": 50}):
            if not p:
                continue
            counts = p.get("items") if isinstance(p.get("items"), dict) else p.get("tracks")
            out.append(SpotifyPlaylist(p["id"], p.get("name", ""), p.get("snapshot_id", ""),
                                       (counts or {}).get("total", 0),
                                       (p.get("owner") or {}).get("display_name") or ""))
        return out

    def playlist_tracks(self, playlist_id: str) -> list[SpotifyTrack]:
        out = []
        for entry in self._pages(f"{API}/playlists/{playlist_id}/items", {"limit": 100}):
            entry = entry or {}
            t = entry.get("item") if "item" in entry else entry.get("track")
            if not t or t.get("type") != "track" or t.get("is_local") or not t.get("id"):
                continue
            artists = ", ".join(a["name"] for a in t.get("artists", []) if a.get("name"))
            ms = t.get("duration_ms")
            album = (t.get("album") or {}).get("name") or None
            out.append(SpotifyTrack(t["id"], t.get("name", ""), artists, ms / 1000.0 if ms else None, album))
        return out
