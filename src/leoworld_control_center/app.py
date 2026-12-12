from pathlib import Path
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from leoworld_control_center import APP_ID, __version__
from leoworld_control_center.core.single_instance import SingleInstanceGuard
from leoworld_control_center.ui.main_window import MainWindow


def resolve_app_icon() -> QIcon:
    bundled = Path(__file__).resolve().parent / "assets" / f"{APP_ID}.svg"
    if bundled.is_file():
        return QIcon.fromTheme(APP_ID, QIcon(str(bundled)))
    return QIcon.fromTheme(APP_ID)


def configure_application(app: QApplication) -> QIcon:
    app.setApplicationName("LeoWorld Control Center")
    app.setApplicationDisplayName("LeoWorld Control Center")
    app.setOrganizationName("LeoWorld")
    app.setOrganizationDomain("leoworld.org")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    icon = resolve_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    return icon


def main():
    app = QApplication(sys.argv)
    icon = configure_application(app)

    guard = SingleInstanceGuard(parent=app)
    if not guard.try_acquire():
        return 0

    window = MainWindow()
    if not icon.isNull():
        window.set_app_icon(icon)

    guard.activate_requested.connect(window.activate_from_external)
    app.aboutToQuit.connect(guard.release)
    app.aboutToQuit.connect(window.notification_service.cleanup)

    window.show()
    return app.exec()
