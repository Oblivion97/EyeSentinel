from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from PySide6.QtGui import QAction, QIcon

from src.eyesentinel.storage import log_event



class TrayController:
    def __init__(self, app, window, scheduler):
        self.app = app
        self.window = window
        self.scheduler = scheduler

        self.tray = QSystemTrayIcon()
        # If you want an icon later, you can set it here:
        # self.tray.setIcon(QIcon("icon.png"))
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
        # Left-click toggles window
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
