DEFAULT_SETTINGS = {
    # Core check interval
    "check_interval_minutes": 5,
    "check_interval_seconds": 0,   # ✅ NEW

    # Webcam + glasses checks
    "enable_webcam_checks": True,
    "enable_glasses_checks": True,

    # How to behave when glasses detection returns "unknown"
    # options: "silent" | "notify"
    "unknown_glasses_behavior": "silent",

    # Camera index (0 is default camera)
    "camera_index": 0,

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
