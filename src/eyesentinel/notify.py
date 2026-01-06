from plyer import notification


def notify(title: str, message: str) -> None:
    # Cross-platform notifications via plyer
    notification.notify(
        title=title,
        message=message,
        timeout=10
    )
