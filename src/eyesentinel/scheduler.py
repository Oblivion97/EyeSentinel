from collections import deque
from datetime import datetime, time
from apscheduler.schedulers.background import BackgroundScheduler

from src.eyesentinel.core import log_event
from src.eyesentinel.vision import webcam_available, detect_glasses


def _parse_hhmm(hhmm: str) -> time:
    hh, mm = hhmm.strip().split(":")
    return time(hour=int(hh), minute=int(mm), second=0)


def _in_quiet_hours(settings: dict) -> bool:
    q = settings.get("quiet_hours", {})
    if not q.get("enabled", False):
        return False

    start_t = _parse_hhmm(q.get("start", "22:00"))
    end_t = _parse_hhmm(q.get("end", "07:00"))
    now = datetime.now().time()

    if start_t <= end_t:
        return start_t <= now <= end_t
    else:
        return now >= start_t or now <= end_t


class GlassGuardScheduler:
    def __init__(self, settings: dict, bridge):
        self.settings = settings
        self.bridge = bridge
        self.scheduler = BackgroundScheduler()
        self.is_running = False

        # Rolling history of recent glasses_check results, used for
        # temporal smoothing so a single noisy/misread frame doesn't
        # trigger a notification on its own.
        window = int(self.settings.get("smoothing_window", 3))
        self._recent_results = deque(maxlen=max(1, window))

    def start(self):
        if self.is_running:
            return

        mins = int(self.settings.get("check_interval_minutes", 0))
        secs = int(self.settings.get("check_interval_seconds", 0))

        if mins == 0 and secs == 0:
            secs = 5  # safety fallback

        # Re-apply smoothing window in case settings changed since init
        window = int(self.settings.get("smoothing_window", 3))
        self._recent_results = deque(maxlen=max(1, window))

        self.scheduler.add_job(
            self.run_checks,
            "interval",
            minutes=mins,
            seconds=secs,
            id="checks",
            replace_existing=True
        )

        self.scheduler.start()
        self.is_running = True

        log_event(
            "monitoring_started",
            {
                "interval_minutes": mins,
                "interval_seconds": secs
            }
        )

        self.run_checks()

    def stop(self):
        if not self.is_running:
            return

        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass

        self.scheduler = BackgroundScheduler()
        self.is_running = False
        log_event("monitoring_stopped")

    def run_checks(self):
        if not self.is_running:
            return

        if _in_quiet_hours(self.settings):
            return

        camera_index = int(self.settings.get("camera_index", 0))

        if self.settings.get("enable_webcam_checks", True):
            if not webcam_available(camera_index):
                log_event("webcam_off")
                self.bridge.request_notify.emit(
                    "EyeSentinel",
                    "Webcam is OFF or unavailable."
                )
                return

        if self.settings.get("enable_glasses_checks", True):
            debug = bool(self.settings.get("debug_save_snapshots", False))
            calib = self.settings.get("calibration", {})
            result, conf = detect_glasses(
                camera_index,
                save_debug_snapshot=debug,
                no_glasses_baseline=calib.get("no_glasses"),
                glasses_baseline=calib.get("glasses"),
            )
            log_event("glasses_check", {"result": result, "confidence": conf})

            self._recent_results.append(result)

            min_agree = int(self.settings.get("smoothing_min_agree", 2))
            no_glasses_count = sum(1 for r in self._recent_results if r == "no_glasses")

            # Only notify once enough of the recent checks agree —
            # avoids firing off a single misread frame.
            if no_glasses_count >= min_agree:
                self.bridge.request_notify.emit(
                    "EyeSentinel",
                    "Please wear your glasses 👓"
                )
                # Reset so we don't spam a notification every single
                # check while still not wearing glasses.
                self._recent_results.clear()