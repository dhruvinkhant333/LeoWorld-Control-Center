from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QProcess

from leoworld_control_center.core.systemd import SystemdClient
from leoworld_control_center.ui.main_window import MainWindow


class FakeProcess:
    def __init__(self, state):
        self._state = state

    def state(self):
        return self._state


def test_no_running_processes():
    client = SystemdClient()
    client._processes = [
        FakeProcess(QProcess.ProcessState.NotRunning),
    ]

    assert client.has_running_processes is False


def test_running_process_is_detected():
    client = SystemdClient()
    client._processes = [
        FakeProcess(QProcess.ProcessState.Running),
    ]

    assert client.has_running_processes is True


def test_close_is_blocked_during_server_operation():
    fake = SimpleNamespace(
        systemd=SimpleNamespace(
            operation_pending=True,
            has_running_processes=False,
        ),
        statusBar=Mock(return_value=Mock()),
        refresh_timer=Mock(),
    )
    event = Mock()

    MainWindow.closeEvent(fake, event)

    event.ignore.assert_called_once()
    event.accept.assert_not_called()
    fake.refresh_timer.stop.assert_not_called()


def test_close_is_blocked_while_process_runs():
    fake = SimpleNamespace(
        systemd=SimpleNamespace(
            operation_pending=False,
            has_running_processes=True,
        ),
        statusBar=Mock(return_value=Mock()),
        refresh_timer=Mock(),
    )
    event = Mock()

    MainWindow.closeEvent(fake, event)

    event.ignore.assert_called_once()
    event.accept.assert_not_called()


def test_close_is_allowed_when_idle():
    fake = SimpleNamespace(
        systemd=SimpleNamespace(
            operation_pending=False,
            has_running_processes=False,
        ),
        statusBar=Mock(return_value=Mock()),
        refresh_timer=Mock(),
    )
    event = Mock()

    MainWindow.closeEvent(fake, event)

    fake.refresh_timer.stop.assert_called_once()
    event.accept.assert_called_once()
    event.ignore.assert_not_called()


def test_refresh_preserves_operation_message():
    fake = SimpleNamespace(
        systemd=SimpleNamespace(
            refresh_server=Mock(),
            refresh_backup_timer=Mock(),
        ),
        _operation_busy=True,
        statusBar=Mock(return_value=Mock()),
    )

    MainWindow.refresh(fake)

    fake.systemd.refresh_server.assert_called_once()
    fake.systemd.refresh_backup_timer.assert_called_once()
    fake.statusBar.return_value.showMessage.assert_not_called()
