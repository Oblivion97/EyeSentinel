from PySide6.QtWidgets import (
    QMainWindow, QWidget, QTabWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFormLayout, QSpinBox, QCheckBox, QMessageBox,
    QTextEdit
)
from PySide6.QtCore import QTimer

from src.eyesentinel.storage import save_settings, log_event
from src.eyesentinel.stats import compute_basic_stats
from src.eyesentinel.overlay import BreakOverlay
from src.eyesentinel.notify import notify


class MainWindow(QMainWindow):
    def __init__(self, settings: dict, scheduler, bridge):
        super().__init__()
        self.settings = settings
        self.scheduler = scheduler
        self.bridge = bridge

        self.setWindowTitle("EyeSentinel")
        self.setMinimumWidth(650)

        self.overlay = BreakOverlay()

        # 🔗 connect bridge signals
        self.bridge.request_overlay.connect(self._on_overlay_request)
        self.bridge.request_notify.connect(self._on_notify_request)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.tab_status = QWidget()
        self.tab_settings = QWidget()
        self.tab_stats = QWidget()

        self.tabs.addTab(self.tab_status, "Status")
        self.tabs.addTab(self.tab_settings, "Settings")
        self.tabs.addTab(self.tab_stats, "Stats")

        self._build_status_tab()
        self._build_settings_tab()
        self._build_stats_tab()

        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self.refresh_stats)
        self.stats_timer.start(10_000)

        self.refresh_status()
        self.refresh_stats()

    # -------------------- Bridge handlers --------------------
    def _on_overlay_request(self, duration_seconds: int, message: str):
        log_event("overlay_shown", {"duration_seconds": duration_seconds})
        self.overlay.show_overlay(duration_seconds, message)

    def _on_notify_request(self, title: str, message: str):
        notify(title, message)

    # -------------------- Status Tab --------------------
    def _build_status_tab(self):
        layout = QVBoxLayout()

        self.status_label = QLabel("Status: Unknown")
        self.status_label.setStyleSheet("font-size: 16px; font-weight: 600;")

        btn_row = QHBoxLayout()
        self.btn_start = QPushButton("Start Monitoring")
        self.btn_stop = QPushButton("Stop Monitoring")
        self.btn_start.clicked.connect(self.start_monitoring)
        self.btn_stop.clicked.connect(self.stop_monitoring)

        btn_row.addWidget(self.btn_start)
        btn_row.addWidget(self.btn_stop)

        hint = QLabel("Tip: Use the tray icon to show/hide the app anytime.")

        layout.addWidget(self.status_label)
        layout.addLayout(btn_row)
        layout.addWidget(hint)

        self.tab_status.setLayout(layout)

    def refresh_status(self):
        running = getattr(self.scheduler, "is_running", False)
        self.status_label.setText(f"Status: {'Running' if running else 'Stopped'}")

    def start_monitoring(self):
        if getattr(self.scheduler, "is_running", False):
            QMessageBox.information(self, "EyeSentinel", "Monitoring is already running.")
            return
        self.scheduler.start()
        log_event("ui_start_clicked")
        self.refresh_status()

    def stop_monitoring(self):
        if not getattr(self.scheduler, "is_running", False):
            QMessageBox.information(self, "EyeSentinel", "Monitoring is already stopped.")
            return
        self.scheduler.stop()
        log_event("ui_stop_clicked")
        self.refresh_status()

    # -------------------- Settings Tab --------------------
    def _build_settings_tab(self):
        layout = QVBoxLayout()
        form = QFormLayout()

        # ⏱ Interval minutes
        self.spin_check_minutes = QSpinBox()
        self.spin_check_minutes.setRange(0, 120)
        self.spin_check_minutes.setValue(
            int(self.settings.get("check_interval_minutes", 5))
        )

        # ⏱ Interval seconds (NEW)
        self.spin_check_seconds = QSpinBox()
        self.spin_check_seconds.setRange(0, 59)
        self.spin_check_seconds.setValue(
            int(self.settings.get("check_interval_seconds", 0))
        )

        self.chk_webcam = QCheckBox("Enable webcam availability checks")
        self.chk_webcam.setChecked(
            bool(self.settings.get("enable_webcam_checks", True))
        )

        self.chk_glasses = QCheckBox("Enable glasses checks")
        self.chk_glasses.setChecked(
            bool(self.settings.get("enable_glasses_checks", True))
        )

        breaks = self.settings.get("breaks", {})

        self.chk_breaks = QCheckBox("Enable break reminders")
        self.chk_breaks.setChecked(bool(breaks.get("enabled", True)))

        self.spin_micro_every = QSpinBox()
        self.spin_micro_every.setRange(1, 240)
        self.spin_micro_every.setValue(
            int(breaks.get("micro_break_every_minutes", 20))
        )

        self.spin_long_every = QSpinBox()
        self.spin_long_every.setRange(5, 600)
        self.spin_long_every.setValue(
            int(breaks.get("long_break_every_minutes", 60))
        )

        self.chk_enforce = QCheckBox("Enforced long breaks (screen overlay)")
        self.chk_enforce.setChecked(
            bool(breaks.get("enforced_breaks", False))
        )

        self.btn_save = QPushButton("Save Settings")
        self.btn_save.clicked.connect(self.save_settings_clicked)

        form.addRow("Check interval (minutes):", self.spin_check_minutes)
        form.addRow("Check interval (seconds):", self.spin_check_seconds)
        form.addRow("", self.chk_webcam)
        form.addRow("", self.chk_glasses)
        form.addRow("", self.chk_breaks)
        form.addRow("Micro-break every (minutes):", self.spin_micro_every)
        form.addRow("Long break every (minutes):", self.spin_long_every)
        form.addRow("", self.chk_enforce)

        layout.addLayout(form)
        layout.addWidget(self.btn_save)
        self.tab_settings.setLayout(layout)

    def save_settings_clicked(self):
        self.settings["check_interval_minutes"] = int(self.spin_check_minutes.value())
        self.settings["check_interval_seconds"] = int(self.spin_check_seconds.value())

        self.settings["enable_webcam_checks"] = bool(self.chk_webcam.isChecked())
        self.settings["enable_glasses_checks"] = bool(self.chk_glasses.isChecked())

        if "breaks" not in self.settings:
            self.settings["breaks"] = {}

        self.settings["breaks"]["enabled"] = bool(self.chk_breaks.isChecked())
        self.settings["breaks"]["micro_break_every_minutes"] = int(self.spin_micro_every.value())
        self.settings["breaks"]["long_break_every_minutes"] = int(self.spin_long_every.value())
        self.settings["breaks"]["enforced_breaks"] = bool(self.chk_enforce.isChecked())

        save_settings(self.settings)

        log_event(
            "settings_saved_from_ui",
            {
                "check_interval_minutes": self.settings["check_interval_minutes"],
                "check_interval_seconds": self.settings["check_interval_seconds"],
            }
        )

        QMessageBox.information(
            self,
            "EyeSentinel",
            "Settings saved.\n\nIf monitoring is running, stop and start it to apply interval changes."
        )

    # -------------------- Stats Tab --------------------
    def _build_stats_tab(self):
        layout = QVBoxLayout()

        self.stats_box = QTextEdit()
        self.stats_box.setReadOnly(True)

        self.btn_refresh_stats = QPushButton("Refresh Stats")
        self.btn_refresh_stats.clicked.connect(self.refresh_stats)

        layout.addWidget(self.stats_box)
        layout.addWidget(self.btn_refresh_stats)

        self.tab_stats.setLayout(layout)

    def refresh_stats(self):
        stats = compute_basic_stats(days=7)
        text = (
            f"Last {stats['days']} days:\n"
            f"- Webcam off: {stats['webcam_off']}\n"
            f"- Glasses checks: {stats['glasses_checks']}\n"
            f"- No-glasses detected: {stats['no_glasses']}\n"
            f"- Micro breaks due: {stats['micro_breaks']}\n"
            f"- Long breaks due: {stats['long_breaks']}\n"
        )
        self.stats_box.setPlainText(text)
