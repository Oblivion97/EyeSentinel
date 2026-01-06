from datetime import datetime, timedelta, time
from apscheduler.schedulers.background import BackgroundScheduler

from src.eyesentinel.storage import log_event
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

    def start(self):
        if self.is_running:
            return

        mins = int(self.settings.get("check_interval_minutes", 0))
        secs = int(self.settings.get("check_interval_seconds", 0))

        if mins == 0 and secs == 0:
            secs = 5  # safety fallback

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
            result, conf = detect_glasses(camera_index)
            log_event("glasses_check", {"result": result, "confidence": conf})

            if result == "no_glasses":
                self.bridge.request_notify.emit(
                    "EyeSentinel",
                    "Please wear your glasses 👓"
                )
