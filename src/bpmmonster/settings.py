"""User settings (API keys etc.) stored in the per-user data folder, never in the repo."""
from __future__ import annotations

import json
import os
from pathlib import Path

import platformdirs

ENV_KEY = "BPMMONSTER_GETSONGBPM_KEY"
ENV_SETTINGS = "BPMMONSTER_SETTINGS"  # override the settings file path (tests)


def data_dir() -> Path:
    return Path(platformdirs.user_data_dir("bpmmonster", appauthor=False))


def settings_path() -> Path:
    override = os.environ.get(ENV_SETTINGS)
    return Path(override) if override else data_dir() / "settings.json"


def load() -> dict:
    p = settings_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(data: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def getsongbpm_key() -> str | None:
    return os.environ.get(ENV_KEY) or load().get("getsongbpm_api_key") or None


def set_getsongbpm_key(key: str) -> None:
    data = load()
    data["getsongbpm_api_key"] = key.strip()
    save(data)


STRETCH_MODES = ("pitch", "keylock")


def weights():
    from bpmmonster.harmony.scoring import Weights
    w = load().get("score_weights") or {}
    d = Weights()
    from bpmmonster.harmony.scoring import ENERGY_ENABLED
    out = {k: float(w.get(k, getattr(d, k))) for k in ("key", "bpm", "energy", "tags")}
    if not ENERGY_ENABLED:
        out["energy"] = 0.0
    return Weights(**out)


def set_weights(w) -> None:
    data = load()
    data["score_weights"] = {"key": w.key, "bpm": w.bpm, "energy": w.energy, "tags": w.tags}
    save(data)


def stretch_mode() -> str:
    m = load().get("stretch_mode", "pitch")
    return m if m in STRETCH_MODES else "pitch"


def set_stretch_mode(mode: str) -> None:
    if mode not in STRETCH_MODES:
        raise ValueError(f"stretch mode must be one of {STRETCH_MODES}")
    data = load()
    data["stretch_mode"] = mode
    save(data)


def spotify_client_id() -> str | None:
    return (load().get("spotify_client_id") or "").strip() or None


def set_spotify_client_id(cid: str) -> None:
    data = load()
    data["spotify_client_id"] = cid.strip()
    save(data)


def spotify_tokens() -> dict | None:
    return load().get("spotify_tokens") or None


def set_spotify_tokens(tokens: dict) -> None:
    data = load()
    data["spotify_tokens"] = tokens
    save(data)


def clear_spotify_tokens() -> None:
    data = load()
    data.pop("spotify_tokens", None)
    save(data)


def update_check_enabled() -> bool:
    return bool(load().get("check_for_updates", True))


def set_update_check_enabled(on: bool) -> None:
    data = load()
    data["check_for_updates"] = bool(on)
    save(data)


def skipped_version() -> str | None:
    return load().get("skipped_version") or None


def set_skipped_version(v: str) -> None:
    data = load()
    data["skipped_version"] = v
    save(data)


def analysis_workers() -> int | None:
    """Songs analysed at once, or None for automatic (based on free memory)."""
    v = load().get("analysis_workers")
    return int(v) if isinstance(v, int) and 1 <= v <= 8 else None


def set_analysis_workers(n: int | None) -> None:
    data = load()
    if n:
        data["analysis_workers"] = int(n)
    else:
        data.pop("analysis_workers", None)
    save(data)
