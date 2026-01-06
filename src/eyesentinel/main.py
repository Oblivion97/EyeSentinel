import sys
from PySide6.QtWidgets import QApplication

from src.eyesentinel.storage import load_settings
from src.eyesentinel.bridge import UiBridge
from src.eyesentinel.scheduler import GlassGuardScheduler
from src.eyesentinel.ui_main import MainWindow
from src.eyesentinel.tray import TrayController
from src.eyesentinel.storage import load_settings, ensure_app_dir



def main():
    ensure_app_dir()  # force create %APPDATA%\EyeSentinel
    app = QApplication(sys.argv)

    # load JSON settings
    settings = load_settings()

    # UI ↔ background bridge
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
    main()
