import sys
import multiprocessing
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from src.eyesentinel.core import load_settings, ensure_app_dir, UiBridge
from src.eyesentinel.scheduler import GlassGuardScheduler
from src.eyesentinel.ui import MainWindow, TrayController
from src.eyesentinel.theme import QSS


def main():
    ensure_app_dir()  # force create %APPDATA%-equivalent (Documents\EyeSentinel)
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)

    icon_path = Path(__file__).parent / "icon.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # load JSON settings
    settings = load_settings()

    # UI <-> background bridge
    bridge = UiBridge()

    # background scheduler
    scheduler = GlassGuardScheduler(
        settings=settings,
        bridge=bridge
    )

    # main window
    window = MainWindow(
        settings=settings,
        scheduler=scheduler,
        bridge=bridge
    )

    # system tray
    tray = TrayController(
        app=app,
        window=window,
        scheduler=scheduler
    )
    tray.show()

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    # Required on Windows: mediapipe/TF Lite can spawn worker processes
    # during model loading; without this guard those child processes
    # can interfere with the real app starting properly.
    multiprocessing.freeze_support()
    main()