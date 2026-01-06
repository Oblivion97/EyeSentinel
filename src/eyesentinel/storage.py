import json
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Any, Dict

from src.eyesentinel.defaults import DEFAULT_SETTINGS

APP_NAME = "EyeSentinel"


def _documents_dir() -> Path:
    """
    Cross-platform user-visible storage.

    Windows:
        C:\\Users\\<user>\\Documents\\EyeSentinel\\

    macOS:
        ~/Documents/EyeSentinel/

    Linux:
        ~/Documents/EyeSentinel/
    """
    home = Path.home()
    docs = home / "Documents"
    return docs / APP_NAME


def ensure_app_dir() -> Path:
    d = _documents_dir()
    d.mkdir(parents=True, exist_ok=True)

    if not d.exists() or not d.is_dir():
        raise RuntimeError(f"Failed to create storage directory: {d}")

    return d


def settings_path() -> Path:
    return ensure_app_dir() / "settings.json"


def events_path() -> Path:
    return ensure_app_dir() / "events.jsonl"


def _deep_merge(defaults: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(defaults)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> Dict[str, Any]:
    path = settings_path()

    if not path.exists():
        save_settings(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS

    try:
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
    except Exception:
        user = DEFAULT_SETTINGS
        save_settings(user)

    merged = _deep_merge(DEFAULT_SETTINGS, user)
    if merged != user:
        save_settings(merged)

    return merged


def save_settings(settings: Dict[str, Any]) -> None:
    path = settings_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)


def log_event(event_type: str, meta: Dict[str, Any] | None = None) -> None:
    entry = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "type": event_type,
        "meta": meta or {}
    }

    path = events_path()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
