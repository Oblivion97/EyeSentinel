import json
from datetime import datetime, timedelta
from pathlib import Path

from src.eyesentinel.storage import events_path



def _parse_ts(ts: str) -> datetime | None:
    # format: "2026-01-05T10:11:12.123Z"
    try:
        if ts.endswith("Z"):
            ts = ts[:-1]
        return datetime.fromisoformat(ts)
    except Exception:
        return None


def compute_basic_stats(days: int = 7) -> dict:
    path: Path = events_path()
    cutoff = datetime.utcnow() - timedelta(days=days)

    stats = {
        "days": days,
        "webcam_off": 0,
        "glasses_checks": 0,
        "no_glasses": 0,
        "micro_breaks": 0,
        "long_breaks": 0,
    }

    if not path.exists():
        return stats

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

            t = ev.get("type")
            if t == "webcam_off":
                stats["webcam_off"] += 1
            elif t == "glasses_check":
                stats["glasses_checks"] += 1
                if ev.get("meta", {}).get("result") == "no_glasses":
                    stats["no_glasses"] += 1
            elif t == "micro_break_due":
                stats["micro_breaks"] += 1
            elif t == "long_break_due":
                stats["long_breaks"] += 1

    return stats
