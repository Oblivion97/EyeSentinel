"""
core.py
Non-UI plumbing for EyeSentinel: default settings, on-disk storage,
usage stats, the UI<->background signal bridge, OS notifications,
log rotation, and Windows autostart registration.
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any, Dict

from PySide6.QtCore import QObject, Signal
from plyer import notification


# ============================================================
# Defaults
# ============================================================

DEFAULT_SETTINGS = {
    # Core check interval
    "check_interval_minutes": 5,
    "check_interval_seconds": 0,

    # Webcam + glasses checks
    "enable_webcam_checks": True,
    "enable_glasses_checks": True,

    # How to behave when glasses detection returns "unknown"
    # options: "silent" | "notify"
    "unknown_glasses_behavior": "silent",

    # Camera index (0 is default camera)
    "camera_index": 0,

    # If true, saves an annotated snapshot of every glasses check to
    # Documents/EyeSentinel/debug_frames/ so you can visually verify
    # what the detector saw. Turn off once you trust the results —
    # this writes an image file on every check.
    "debug_save_snapshots": False,

    # Temporal smoothing: don't fire a "no glasses" notification off a
    # single noisy check. Require a majority of the last N checks to
    # agree before notifying.
    "smoothing_window": 3,
    "smoothing_min_agree": 2,

    # Per-user two-point calibration, now captured PER FACE REGION
    # (left eye, right eye, nose bridge) independently rather than one
    # merged reading — this lets detection vote per-region instead of
    # one shadow/glare spot over a single eye skewing everything.
    # Captured once with no glasses on, and once with glasses on.
    "calibration": {
        "no_glasses": {"left_eye": None, "right_eye": None, "bridge": None},
        "glasses": {"left_eye": None, "right_eye": None, "bridge": None},
    },

    # Start EyeSentinel automatically when Windows logs in.
    "autostart_enabled": False,

    # Break reminders
    "breaks": {
        "enabled": True,

        "micro_break_every_minutes": 20,
        "micro_break_duration_seconds": 20,

        "long_break_every_minutes": 60,
        "long_break_duration_minutes": 5,

        "pre_break_warning_seconds": 10,
        "allow_postpone": True,
        "allow_skip": True,
        "postpone_minutes": 5
    },

    # Optional quiet hours
    "quiet_hours": {
        "enabled": False,
        "start": "22:00",
        "end": "07:00"
    },

    # Privacy
    "privacy": {
        "store_frames": False
    }
}


# ============================================================
# Storage
# ============================================================

APP_NAME = "EyeSentinel"
_MAX_EVENTS_LOG_BYTES = 5 * 1024 * 1024  # 5 MB, then rotate


def _documents_dir() -> Path:
    """
    Cross-platform user-visible storage.

    Windows: C:\\Users\\<user>\\Documents\\EyeSentinel\\
    macOS:   ~/Documents/EyeSentinel/
    Linux:   ~/Documents/EyeSentinel/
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


def _rotate_events_log_if_needed() -> None:
    """
    events.jsonl grows forever otherwise. Once it crosses
    _MAX_EVENTS_LOG_BYTES, archive it with a timestamp suffix and
    start a fresh file. Keeps at most a handful of archives.
    """
    path = events_path()
    if not path.exists():
        return

    try:
        if path.stat().st_size < _MAX_EVENTS_LOG_BYTES:
            return

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_path = path.parent / f"events_{ts}.jsonl"
        path.rename(archive_path)

        # Keep only the 5 most recent archives to avoid unbounded disk use
        archives = sorted(path.parent.glob("events_*.jsonl"))
        for old in archives[:-5]:
            old.unlink(missing_ok=True)
    except Exception as e:
        print(f"[core] log rotation failed: {e}")


def log_event(event_type: str, meta: Dict[str, Any] | None = None) -> None:
    _rotate_events_log_if_needed()

    entry = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "type": event_type,
        "meta": meta or {}
    }

    path = events_path()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ============================================================
# Stats
# ============================================================

def _parse_ts(ts: str) -> datetime | None:
    # format: "2026-01-05T10:11:12.123Z"
    try:
        if ts.endswith("Z"):
            ts = ts[:-1]
        return datetime.fromisoformat(ts)
    except Exception:
        return None


def _iter_recent_events(days: int):
    """Yields parsed event dicts (with a 'ts_dt' datetime added) from the
    current events log AND any rotated archives, within the cutoff window."""
    cutoff = datetime.utcnow() - timedelta(days=days)
    paths = [events_path()] + sorted(events_path().parent.glob("events_*.jsonl"))

    for path in paths:
        if not path.exists():
            continue
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue

                ts = _parse_ts(ev.get("ts", ""))
                if ts is None or ts < cutoff:
                    continue

                ev["ts_dt"] = ts
                yield ev


def compute_basic_stats(days: int = 7) -> dict:
    stats = {
        "days": days,
        "webcam_off": 0,
        "glasses_checks": 0,
        "no_glasses": 0,
        "glasses_on": 0,
        "unknown": 0,
        "micro_breaks": 0,
        "long_breaks": 0,
    }

    for ev in _iter_recent_events(days):
        t = ev.get("type")
        if t == "webcam_off":
            stats["webcam_off"] += 1
        elif t == "glasses_check":
            stats["glasses_checks"] += 1
            result = ev.get("meta", {}).get("result")
            if result == "no_glasses":
                stats["no_glasses"] += 1
            elif result == "glasses_on":
                stats["glasses_on"] += 1
            elif result and result.startswith("unknown"):
                stats["unknown"] += 1
        elif t == "micro_break_due":
            stats["micro_breaks"] += 1
        elif t == "long_break_due":
            stats["long_breaks"] += 1

    return stats


def compute_daily_breakdown(days: int = 7) -> dict:
    """
    Returns per-day counts for plotting:
      { "labels": ["06-13", "06-14", ...],
        "glasses_checks": [..], "no_glasses": [..],
        "glasses_on": [..], "unknown": [..] }
    """
    today = datetime.utcnow().date()
    day_keys = [(today - timedelta(days=i)) for i in range(days - 1, -1, -1)]
    buckets = {d: {"glasses_checks": 0, "no_glasses": 0, "glasses_on": 0, "unknown": 0} for d in day_keys}

    for ev in _iter_recent_events(days):
        d = ev["ts_dt"].date()
        if d not in buckets:
            continue
        if ev.get("type") == "glasses_check":
            buckets[d]["glasses_checks"] += 1
            result = ev.get("meta", {}).get("result")
            if result == "no_glasses":
                buckets[d]["no_glasses"] += 1
            elif result == "glasses_on":
                buckets[d]["glasses_on"] += 1
            elif result and result.startswith("unknown"):
                buckets[d]["unknown"] += 1

    return {
        "labels": [d.strftime("%m-%d") for d in day_keys],
        "glasses_checks": [buckets[d]["glasses_checks"] for d in day_keys],
        "no_glasses": [buckets[d]["no_glasses"] for d in day_keys],
        "glasses_on": [buckets[d]["glasses_on"] for d in day_keys],
        "unknown": [buckets[d]["unknown"] for d in day_keys],
    }


# ============================================================
# UI <-> background bridge
# ============================================================

class UiBridge(QObject):
    # Thread-safe signals
    request_overlay = Signal(int, str)     # duration_seconds, message
    request_notify = Signal(str, str)      # title, message


# ============================================================
# OS notifications
# ============================================================

def notify(title: str, message: str) -> None:
    # Cross-platform notifications via plyer.
    # Wrapped in try/except: plyer's Windows backend can fail silently
    # (missing app_name, missing AppUserModelID, etc.) and an uncaught
    # exception inside a Qt-signal-triggered slot can disappear instead
    # of crashing or printing — so we log it ourselves to be sure we see it.
    try:
        notification.notify(
            title=title,
            message=message,
            app_name=APP_NAME,
            timeout=10
        )
    except Exception as e:
        log_event("notify_failed", {"title": title, "message": message, "error": str(e)})
        print(f"[notify] FAILED: {e}")


# ============================================================
# Windows autostart
# ============================================================

def _run_key_path() -> str:
    return r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(enabled: bool) -> bool:
    """
    Registers (or removes) EyeSentinel in the current user's Windows
    autostart registry key. No-ops with a warning on non-Windows platforms.
    Returns True on success, False on failure.
    """
    if sys.platform != "win32":
        print("[core] autostart is only supported on Windows; skipping.")
        return False

    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _run_key_path(),
            0,
            winreg.KEY_SET_VALUE
        )

        if enabled:
            # Launch via pythonw (no console window) running this package.
            exe = sys.executable.replace("python.exe", "pythonw.exe")
            cmd = f'"{exe}" -m src.eyesentinel'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass

        winreg.CloseKey(key)
        log_event("autostart_changed", {"enabled": enabled})
        return True
    except Exception as e:
        print(f"[core] set_autostart failed: {e}")
        log_event("autostart_change_failed", {"enabled": enabled, "error": str(e)})
        return False