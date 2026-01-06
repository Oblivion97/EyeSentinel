from PySide6.QtCore import QObject, Signal


class UiBridge(QObject):
    # Thread-safe signals
    request_overlay = Signal(int, str)     # duration_seconds, message
    request_notify = Signal(str, str)      # title, message
