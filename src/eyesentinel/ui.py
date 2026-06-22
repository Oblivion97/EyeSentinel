"""
ui.py
All PySide6 UI for EyeSentinel: the fullscreen break overlay,
the main window (status/settings/stats tabs), a camera test/preview
dialog, and the system tray controller.
"""

from pathlib import Path

import cv2
from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout,
    QMainWindow, QTabWidget, QPushButton, QFormLayout,
    QSpinBox, QCheckBox, QMessageBox, QTextEdit,
    QSystemTrayIcon, QMenu, QDialog
)
from PySide6.QtGui import QAction, QIcon, QImage, QPixmap
from PySide6.QtCore import Qt, QTimer

from src.eyesentinel.core import (
    save_settings, log_event, compute_basic_stats, compute_daily_breakdown,
    notify, set_autostart
)
from src.eyesentinel.vision import detect_glasses, measure_baseline
from src.eyesentinel import theme

try:
    import matplotlib
    matplotlib.use("QtAgg")
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from matplotlib.figure import Figure
    _MATPLOTLIB_AVAILABLE = True
except Exception:
    _MATPLOTLIB_AVAILABLE = False


def _icon_path() -> Path | None:
    p = Path(__file__).parent / "icon.ico"
    return p if p.exists() else None


def _logo_png_path() -> Path | None:
    p = Path(__file__).parent / "icon.png"
    return p if p.exists() else None


# ============================================================
# Break overlay
# ============================================================

class BreakOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, False)

        self.label = QLabel("")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet(
            f"font-size: 30px; font-weight: 700; padding: 24px; "
            f"color: {theme.ACCENT_CYAN}; background-color: {theme.BG_DARKEST};"
        )
        self.setStyleSheet(f"background-color: {theme.BG_DARKEST};")

        layout = QVBoxLayout()
        layout.addWidget(self.label)
        self.setLayout(layout)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide_overlay)

    def show_overlay(self, duration_seconds: int, message: str):
        self.label.setText(message)
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self._timer.start(max(1, int(duration_seconds)) * 1000)

    def hide_overlay(self):
        self.hide()


# ============================================================
# Camera test / preview dialog
# ============================================================

class CameraTestDialog(QDialog):
    """
    Lets the user see a live-ish camera preview, run a single
    glasses-detection pass on demand, and CALIBRATE a per-user baseline
    (captured with no glasses on) that detection compares against —
    far more reliable than fixed thresholds across different cameras,
    lighting, and sitting distances.
    """

    def __init__(self, settings: dict, on_settings_changed, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Camera Test & Calibration")
        self.setMinimumSize(540, 580)
        icon = _icon_path()
        if icon:
            self.setWindowIcon(QIcon(str(icon)))
        self.settings = settings
        self.on_settings_changed = on_settings_changed
        self.camera_index = int(settings.get("camera_index", 0))

        self.preview_label = QLabel("Starting camera preview…")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumHeight(320)
        self.preview_label.setStyleSheet(theme.PREVIEW_LABEL_STYLE)

        self.result_label = QLabel("Click \"Run Detection Now\" to test glasses detection.")
        self.result_label.setWordWrap(True)

        calib = self.settings.get("calibration", {})
        ng = calib.get("no_glasses", {})
        g = calib.get("glasses", {})
        self.calib_label = QLabel(self._calib_status_text(ng, g))
        self.calib_label.setWordWrap(True)
        self.calib_label.setStyleSheet(theme.CALIB_LABEL_STYLE)

        self.btn_run = QPushButton("Run Detection Now")
        self.btn_run.clicked.connect(self._run_detection)

        self.btn_calibrate_no_glasses = QPushButton("Calibrate — No Glasses")
        self.btn_calibrate_no_glasses.clicked.connect(lambda: self._run_calibration("no_glasses"))

        self.btn_calibrate_glasses = QPushButton("Calibrate — With Glasses")
        self.btn_calibrate_glasses.clicked.connect(lambda: self._run_calibration("glasses"))

        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.btn_run)
        btn_row.addWidget(self.btn_close)

        calib_btn_row = QHBoxLayout()
        calib_btn_row.addWidget(self.btn_calibrate_no_glasses)
        calib_btn_row.addWidget(self.btn_calibrate_glasses)

        layout = QVBoxLayout()
        layout.addWidget(self.preview_label)
        layout.addWidget(self.result_label)
        layout.addWidget(self.calib_label)
        layout.addLayout(calib_btn_row)
        layout.addLayout(btn_row)
        self.setLayout(layout)

        self._cap = cv2.VideoCapture(self.camera_index)
        self._preview_timer = QTimer(self)
        self._preview_timer.timeout.connect(self._update_preview_frame)
        self._preview_timer.start(200)  # ~5 fps preview, light on CPU

    def _update_preview_frame(self):
        if self._cap is None or not self._cap.isOpened():
            self.preview_label.setText("Camera unavailable.")
            return

        ok, frame = self._cap.read()
        if not ok or frame is None:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(qimg).scaled(
            self.preview_label.width(), self.preview_label.height(),
            Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.preview_label.setPixmap(pixmap)

    def _pause_preview(self):
        self._preview_timer.stop()
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def _resume_preview(self):
        self._cap = cv2.VideoCapture(self.camera_index)
        self._preview_timer.start(200)

    def _calib_status_text(self, ng: dict, g: dict) -> str:
        regions = ["left_eye", "right_eye", "bridge"]
        ng_done = any(ng.get(r) is not None for r in regions)
        g_done = any(g.get(r) is not None for r in regions)

        if ng_done and g_done:
            lines = ["Calibrated both states, per region:"]
            for r in regions:
                ng_val = ng.get(r)
                g_val = g.get(r)
                if ng_val is not None and g_val is not None:
                    gap = abs(g_val - ng_val)
                    lines.append(f"  {r}: no-glasses={ng_val:.3f}  glasses={g_val:.3f}  gap={gap:.3f}")
            return "\n".join(lines)
        elif ng_done and not g_done:
            return "No-glasses captured. Now put your glasses ON and click 'Calibrate — With Glasses'."
        elif g_done and not ng_done:
            return "Glasses captured. Now take your glasses OFF and click 'Calibrate — No Glasses'."
        else:
            return "Not calibrated yet. Click both buttons below (once without glasses, once with) for best accuracy."

    def _run_detection(self):
        self.btn_run.setEnabled(False)
        self._set_calib_buttons_enabled(False)
        self.result_label.setText("Running detection…")
        self._pause_preview()

        calib = self.settings.get("calibration", {})
        result, conf = detect_glasses(
            self.camera_index,
            save_debug_snapshot=True,
            no_glasses_baseline=calib.get("no_glasses"),
            glasses_baseline=calib.get("glasses"),
        )

        self.result_label.setText(
            f"Result: {result}  (confidence {conf:.2f})\n"
            f"A debug snapshot was saved to Documents/EyeSentinel/debug_frames/"
        )

        self._resume_preview()
        self.btn_run.setEnabled(True)
        self._set_calib_buttons_enabled(True)

    def _set_calib_buttons_enabled(self, enabled: bool):
        self.btn_calibrate_no_glasses.setEnabled(enabled)
        self.btn_calibrate_glasses.setEnabled(enabled)

    def _run_calibration(self, which: str):
        """which is 'no_glasses' or 'glasses'."""
        self.btn_run.setEnabled(False)
        self._set_calib_buttons_enabled(False)

        label = "NO glasses" if which == "no_glasses" else "glasses ON"
        self.calib_label.setText(f"Calibrating ({label})… make sure you're well-lit and facing the camera.")
        self._pause_preview()

        baseline = measure_baseline(self.camera_index, samples=4)

        if baseline is None:
            self.calib_label.setText("Calibration failed — no face detected. Make sure you're well-lit and facing the camera, then try again.")
        else:
            if "calibration" not in self.settings:
                self.settings["calibration"] = {"no_glasses": {}, "glasses": {}}
            self.settings["calibration"][which] = baseline
            save_settings(self.settings)

            ng = self.settings["calibration"].get("no_glasses", {})
            g = self.settings["calibration"].get("glasses", {})
            self.calib_label.setText(self._calib_status_text(ng, g))

        self._resume_preview()
        self.btn_run.setEnabled(True)
        self._set_calib_buttons_enabled(True)

    def closeEvent(self, event):
        self._preview_timer.stop()
        if self._cap is not None:
            self._cap.release()
        super().closeEvent(event)


# ============================================================
# Main window
# ============================================================

class MainWindow(QMainWindow):
    def __init__(self, settings: dict, scheduler, bridge):
        super().__init__()
        self.settings = settings
        self.scheduler = scheduler
        self.bridge = bridge

        self.setWindowTitle("EyeSentinel")
        self.setMinimumWidth(680)
        self.setMinimumHeight(560)

        icon = _icon_path()
        if icon:
            self.setWindowIcon(QIcon(str(icon)))

        self.overlay = BreakOverlay()

        # connect bridge signals
        self.bridge.request_overlay.connect(self._on_overlay_request)
        self.bridge.request_notify.connect(self._on_notify_request)

        central = QWidget()
        central_layout = QVBoxLayout()
        central_layout.setContentsMargins(16, 14, 16, 16)
        central_layout.setSpacing(10)
        central.setLayout(central_layout)
        self.setCentralWidget(central)

        # ---- Header: logo + title ----
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        logo_path = _logo_png_path()
        if logo_path:
            logo_label = QLabel()
            logo_pixmap = QPixmap(str(logo_path)).scaled(
                36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            logo_label.setPixmap(logo_pixmap)
            header_row.addWidget(logo_label)

        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_label = QLabel("EYESENTINEL")
        title_label.setStyleSheet(theme.TITLE_LABEL_STYLE)
        subtitle_label = QLabel("VISION-BASED MONITORING")
        subtitle_label.setStyleSheet(theme.SUBTITLE_LABEL_STYLE)
        title_box.addWidget(title_label)
        title_box.addWidget(subtitle_label)
        header_row.addLayout(title_box)
        header_row.addStretch()

        central_layout.addLayout(header_row)

        self.tabs = QTabWidget()
        central_layout.addWidget(self.tabs)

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
        layout.setSpacing(14)
        layout.setContentsMargins(20, 24, 20, 20)

        self.status_label = QLabel("● STATUS: UNKNOWN")
        self.status_label.setStyleSheet(theme.STATUS_LABEL_STOPPED)

        btn_row = QHBoxLayout()
        self.btn_start = QPushButton("▶  Start Monitoring")
        self.btn_stop = QPushButton("■  Stop Monitoring")
        self.btn_start.clicked.connect(self.start_monitoring)
        self.btn_stop.clicked.connect(self.stop_monitoring)

        btn_row.addWidget(self.btn_start)
        btn_row.addWidget(self.btn_stop)

        hint = QLabel("Tip: Use the tray icon to show/hide the app anytime.")
        hint.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11px;")

        layout.addWidget(self.status_label)
        layout.addLayout(btn_row)
        layout.addStretch()
        layout.addWidget(hint)

        self.tab_status.setLayout(layout)

    def refresh_status(self):
        running = getattr(self.scheduler, "is_running", False)
        if running:
            self.status_label.setText("●  STATUS: RUNNING")
            self.status_label.setStyleSheet(theme.STATUS_LABEL_RUNNING)
        else:
            self.status_label.setText("●  STATUS: STOPPED")
            self.status_label.setStyleSheet(theme.STATUS_LABEL_STOPPED)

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

        # Interval minutes
        self.spin_check_minutes = QSpinBox()
        self.spin_check_minutes.setRange(0, 120)
        self.spin_check_minutes.setValue(
            int(self.settings.get("check_interval_minutes", 5))
        )

        # Interval seconds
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

        self.chk_debug_snapshots = QCheckBox("Save debug snapshot on every check (Documents/EyeSentinel/debug_frames)")
        self.chk_debug_snapshots.setChecked(
            bool(self.settings.get("debug_save_snapshots", False))
        )

        self.chk_autostart = QCheckBox("Start EyeSentinel automatically when Windows logs in")
        self.chk_autostart.setChecked(
            bool(self.settings.get("autostart_enabled", False))
        )

        self.spin_smoothing_window = QSpinBox()
        self.spin_smoothing_window.setRange(1, 10)
        self.spin_smoothing_window.setValue(
            int(self.settings.get("smoothing_window", 3))
        )

        self.spin_smoothing_min_agree = QSpinBox()
        self.spin_smoothing_min_agree.setRange(1, 10)
        self.spin_smoothing_min_agree.setValue(
            int(self.settings.get("smoothing_min_agree", 2))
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

        self.btn_test_camera = QPushButton("Test Camera / Run Detection Now")
        self.btn_test_camera.clicked.connect(self.open_camera_test)

        self.btn_save = QPushButton("Save Settings")
        self.btn_save.clicked.connect(self.save_settings_clicked)

        form.addRow("Check interval (minutes):", self.spin_check_minutes)
        form.addRow("Check interval (seconds):", self.spin_check_seconds)
        form.addRow("", self.chk_webcam)
        form.addRow("", self.chk_glasses)
        form.addRow("", self.chk_debug_snapshots)
        form.addRow("", self.chk_autostart)
        form.addRow("Smoothing window (checks):", self.spin_smoothing_window)
        form.addRow("Smoothing min. agreement:", self.spin_smoothing_min_agree)
        form.addRow("", self.chk_breaks)
        form.addRow("Micro-break every (minutes):", self.spin_micro_every)
        form.addRow("Long break every (minutes):", self.spin_long_every)
        form.addRow("", self.chk_enforce)

        layout.addLayout(form)
        layout.addWidget(self.btn_test_camera)
        layout.addWidget(self.btn_save)
        self.tab_settings.setLayout(layout)

    def open_camera_test(self):
        dialog = CameraTestDialog(self.settings, on_settings_changed=None, parent=self)
        dialog.exec()

    def save_settings_clicked(self):
        self.settings["check_interval_minutes"] = int(self.spin_check_minutes.value())
        self.settings["check_interval_seconds"] = int(self.spin_check_seconds.value())

        self.settings["enable_webcam_checks"] = bool(self.chk_webcam.isChecked())
        self.settings["enable_glasses_checks"] = bool(self.chk_glasses.isChecked())
        self.settings["debug_save_snapshots"] = bool(self.chk_debug_snapshots.isChecked())
        self.settings["smoothing_window"] = int(self.spin_smoothing_window.value())
        self.settings["smoothing_min_agree"] = int(self.spin_smoothing_min_agree.value())

        autostart_wanted = bool(self.chk_autostart.isChecked())
        if autostart_wanted != bool(self.settings.get("autostart_enabled", False)):
            ok = set_autostart(autostart_wanted)
            if not ok:
                QMessageBox.warning(
                    self, "EyeSentinel",
                    "Couldn't update autostart setting (see console/log for details)."
                )
            else:
                self.settings["autostart_enabled"] = autostart_wanted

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
            "Settings saved.\n\nIf monitoring is running, stop and start it to apply interval/smoothing changes."
        )

    # -------------------- Stats Tab --------------------
    def _build_stats_tab(self):
        layout = QVBoxLayout()

        self.stats_box = QTextEdit()
        self.stats_box.setReadOnly(True)
        self.stats_box.setMaximumHeight(140)
        self.stats_box.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 12px; "
            f"color: {theme.ACCENT_CYAN}; background-color: {theme.BG_PANEL_ALT};"
        )

        self.btn_refresh_stats = QPushButton("Refresh Stats")
        self.btn_refresh_stats.clicked.connect(self.refresh_stats)

        layout.addWidget(self.stats_box)

        if _MATPLOTLIB_AVAILABLE:
            self.figure = Figure(figsize=(5, 3))
            self.figure.patch.set_facecolor(theme.BG_PANEL)
            self.canvas = FigureCanvasQTAgg(self.figure)
            self.canvas.setStyleSheet(f"background-color: {theme.BG_PANEL};")
            layout.addWidget(self.canvas)
        else:
            self.figure = None
            self.canvas = None
            layout.addWidget(QLabel("(Install matplotlib to see a usage graph here.)"))

        layout.addWidget(self.btn_refresh_stats)

        self.tab_stats.setLayout(layout)

    def refresh_stats(self):
        stats = compute_basic_stats(days=7)
        text = (
            f"Last {stats['days']} days:\n"
            f"- Webcam off: {stats['webcam_off']}\n"
            f"- Glasses checks: {stats['glasses_checks']}\n"
            f"- Glasses on (detected): {stats['glasses_on']}\n"
            f"- No-glasses detected: {stats['no_glasses']}\n"
            f"- Unknown / inconclusive: {stats['unknown']}\n"
            f"- Micro breaks due: {stats['micro_breaks']}\n"
            f"- Long breaks due: {stats['long_breaks']}\n"
        )
        self.stats_box.setPlainText(text)

        if self.figure is not None:
            breakdown = compute_daily_breakdown(days=7)
            self.figure.clear()
            ax = self.figure.add_subplot(111)
            x = list(range(len(breakdown["labels"])))

            # Stacked bar: glasses_on (green) + no_glasses (red) + unknown (gray)
            ax.bar(x, breakdown["glasses_on"], label="Glasses on", color=theme.ACCENT_GREEN)
            ax.bar(x, breakdown["no_glasses"], bottom=breakdown["glasses_on"], label="No glasses", color=theme.ACCENT_RED)
            bottom_unknown = [g + n for g, n in zip(breakdown["glasses_on"], breakdown["no_glasses"])]
            ax.bar(x, breakdown["unknown"], bottom=bottom_unknown, label="Unknown", color=theme.ACCENT_GRAY)

            ax.set_xticks(x)
            ax.set_xticklabels(breakdown["labels"], rotation=45, ha="right", fontsize=8)
            ax.set_ylabel("Count")
            ax.set_title("Glasses checks, last 7 days")
            ax.legend(fontsize=8)

            theme.style_matplotlib_figure(self.figure)
            self.figure.tight_layout()
            self.canvas.draw()


# ============================================================
# System tray controller
# ============================================================

class TrayController:
    def __init__(self, app, window, scheduler):
        self.app = app
        self.window = window
        self.scheduler = scheduler

        self.tray = QSystemTrayIcon()
        icon = _icon_path()
        if icon:
            self.tray.setIcon(QIcon(str(icon)))
        else:
            # Fall back to the app's own window icon (or Qt's default)
            # rather than shipping with no icon at all.
            self.tray.setIcon(self.app.windowIcon())
        self.tray.setToolTip("EyeSentinel")

        menu = QMenu()

        self.action_show = QAction("Show / Hide")
        self.action_show.triggered.connect(self.toggle_window)

        self.action_start = QAction("Start Monitoring")
        self.action_start.triggered.connect(self.start_monitoring)

        self.action_stop = QAction("Stop Monitoring")
        self.action_stop.triggered.connect(self.stop_monitoring)

        self.action_quit = QAction("Quit")
        self.action_quit.triggered.connect(self.quit_app)

        menu.addAction(self.action_show)
        menu.addSeparator()
        menu.addAction(self.action_start)
        menu.addAction(self.action_stop)
        menu.addSeparator()
        menu.addAction(self.action_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_click)

    def show(self):
        self.tray.show()
        log_event("tray_started")

    def _on_tray_click(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_window()

    def toggle_window(self):
        if self.window.isVisible():
            self.window.hide()
            log_event("ui_hidden_from_tray")
        else:
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            log_event("ui_shown_from_tray")

    def start_monitoring(self):
        if not getattr(self.scheduler, "is_running", False):
            self.scheduler.start()
            self.window.refresh_status()
            self.tray.showMessage("EyeSentinel", "Monitoring started.")
            log_event("tray_start_clicked")

    def stop_monitoring(self):
        if getattr(self.scheduler, "is_running", False):
            self.scheduler.stop()
            self.window.refresh_status()
            self.tray.showMessage("EyeSentinel", "Monitoring stopped.")
            log_event("tray_stop_clicked")

    def quit_app(self):
        try:
            if getattr(self.scheduler, "is_running", False):
                self.scheduler.stop()
        except Exception:
            pass
        log_event("tray_quit_clicked")
        self.tray.hide()
        self.app.quit()