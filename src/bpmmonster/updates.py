"""Check GitHub for a newer release. Only reads a public page; sends nothing about the user."""
from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from bpmmonster import __version__

REPO = "hancy13/bpm-monster"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
UPDATE_HELP_URL = f"https://github.com/{REPO}#update-to-a-new-version"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    notes: str


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.10.2' -> (0, 10, 2). Anything after the numbers (e.g. '-beta') is ignored."""
    m = re.match(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else (0,)


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def latest_release(transport: httpx.BaseTransport | None = None, timeout: float = 8) -> Release | None:
    """The latest published release, or None if there is none or GitHub can't be reached."""
    try:
        with httpx.Client(transport=transport, timeout=timeout,
                          headers={"Accept": "application/vnd.github+json",
                                   "User-Agent": "bpm-monster-update-check"}) as http:
            r = http.get(LATEST_URL)
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    d = r.json()
    if d.get("draft") or d.get("prerelease") or not d.get("tag_name"):
        return None
    return Release(d["tag_name"].lstrip("v"), d.get("html_url", ""), d.get("body") or "")


def check_for_update(current: str = __version__, skipped: str | None = None,
                     transport: httpx.BaseTransport | None = None) -> Release | None:
    """A release newer than `current` that the user hasn't dismissed, else None."""
    rel = latest_release(transport)
    if rel is None or not is_newer(rel.version, current):
        return None
    if skipped and not is_newer(rel.version, skipped):
        return None
    return rel
