import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def default_instance_server_name() -> str:
    return f"leoworld-cc-instance-{os.getuid()}"


class SingleInstanceGuard(QObject):
    """Enforce single-instance desktop behavior via a user-only local socket."""

    activate_requested = Signal()

    def __init__(
        self,
        server_name: str | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._server_name = server_name or default_instance_server_name()
        self._server: QLocalServer | None = None

    @property
    def server_name(self) -> str:
        return self._server_name

    @property
    def is_primary(self) -> bool:
        return self._server is not None and self._server.isListening()

    def try_acquire(self) -> bool:
        if self.is_primary:
            return True

        probe = QLocalSocket(self)
        probe.connectToServer(self._server_name)
        if probe.waitForConnected(250):
            probe.write(b"ACTIVATE\n")
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            probe.deleteLater()
            return False
        probe.abort()
        probe.deleteLater()

        # Remove any stale socket left behind after an unclean exit.
        QLocalServer.removeServer(self._server_name)

        server = QLocalServer(self)
        server.setSocketOptions(
            QLocalServer.SocketOption.UserAccessOption
        )
        server.newConnection.connect(self._on_new_connection)
        if not server.listen(self._server_name):
            server.deleteLater()
            return False

        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if client is None:
                continue

            def handle_ready(sock: QLocalSocket = client) -> None:
                data = bytes(sock.readAll())
                if b"ACTIVATE" in data:
                    self.activate_requested.emit()
                sock.disconnectFromServer()

            client.readyRead.connect(handle_ready)
            client.disconnected.connect(client.deleteLater)
            if client.bytesAvailable() > 0:
                handle_ready()

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
