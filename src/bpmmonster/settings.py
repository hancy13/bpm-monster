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
