from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from leoworld_control_center.models.server_status import (
    OperationOutcome,
    OperationResult,
)

SERVER_UNIT = "leoworld-26.4.service"
BACKUP_TIMER = "leoworld-backup.timer"
BACKUP_SERVICE = "leoworld-backup.service"

ALLOWED_UNITS = frozenset({
    SERVER_UNIT,
    BACKUP_TIMER,
    BACKUP_SERVICE,
})
ALLOWED_SERVER_ACTIONS = frozenset({"start", "stop", "restart"})

POLL_INTERVAL_MS = 1000
COMMAND_TIMEOUT_MS = 15000
START_VERIFY_TIMEOUT_MS = 60000
STOP_VERIFY_TIMEOUT_MS = 210000
TIMEOUT_RECOVERY_VERIFY_MS = 30000


def command_succeeded(code, status) -> bool:
    return (
        code == 0
        and status == QProcess.ExitStatus.NormalExit
    )


def parse_properties(output: str) -> dict[str, str]:
    result = {}

    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key] = value

    return result


class SystemdClient(QObject):
    status_received = Signal(dict)
    backup_timer_received = Signal(dict)
    backup_service_received = Signal(dict)
    operation_finished = Signal(str, bool, str)
    operation_result = Signal(object)
    operation_state_changed = Signal(str, str)
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._processes = []

        self._server_refresh_in_flight = False
        self._server_refresh_callbacks = []

        self._backup_refresh_in_flight = False
        self._backup_service_refresh_in_flight = False

        self._active_operation = None
        self._target_state = None
        self._timed_out_command = False
        self._pending_outcome = None
        self._pending_verified_state = "unknown"

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_operation)

        self._operation_timeout = QTimer(self)
        self._operation_timeout.setSingleShot(True)
        self._operation_timeout.timeout.connect(
            self._verification_timeout
        )

    @property
    def operation_pending(self):
        return self._active_operation is not None

    @property
    def has_running_processes(self):
        return any(
            process.state() != QProcess.ProcessState.NotRunning
            for process in self._processes
        )

    def _run(self, args, callback, timeout_ms=COMMAND_TIMEOUT_MS):
        process = QProcess(self)
        self._processes.append(process)

        timeout = QTimer(process)
        timeout.setSingleShot(True)

        completed = False
        timed_out = False

        def finish(code, status, startup_error=""):
            nonlocal completed

            if completed:
                return

            completed = True
            timeout.stop()

            stdout = bytes(
                process.readAllStandardOutput()
            ).decode("utf-8", errors="replace")

            stderr = bytes(
                process.readAllStandardError()
            ).decode("utf-8", errors="replace")

            if timed_out:
                stderr = (
                    f"Command timed out after "
                    f"{timeout_ms / 1000:g} seconds."
                )
            elif startup_error and not stderr.strip():
                stderr = startup_error
            elif not command_succeeded(code, status) and not stderr.strip():
                if status == QProcess.ExitStatus.CrashExit:
                    stderr = "systemctl terminated unexpectedly."
                else:
                    stderr = f"systemctl exited with code {code}."

            try:
                callback(code, status, stdout, stderr)
            finally:
                if process in self._processes:
                    self._processes.remove(process)
                process.deleteLater()

        def on_timeout():
            nonlocal timed_out

            if completed:
                return

            timed_out = True
            self._timed_out_command = True
            process.kill()

        def on_finished(code, status):
            finish(code, status)

        def on_error(error):
            if error == QProcess.ProcessError.FailedToStart:
                finish(
                    -1,
                    QProcess.ExitStatus.CrashExit,
                    process.errorString(),
                )

        process.finished.connect(on_finished)
        process.errorOccurred.connect(on_error)
        timeout.timeout.connect(on_timeout)

        timeout.start(timeout_ms)
        process.start("systemctl", ["--user", *args])

    def refresh_server(self, callback=None):
        if callback is not None:
            self._server_refresh_callbacks.append(callback)

        if self._server_refresh_in_flight:
            return

        self._server_refresh_in_flight = True

        args = [
            "show",
            SERVER_UNIT,
            "--property=Id",
            "--property=LoadState",
            "--property=ActiveState",
            "--property=SubState",
            "--property=UnitFileState",
            "--property=MainPID",
            "--property=ExecMainStatus",
            "--property=ExecMainCode",
            "--property=Result",
            "--property=ActiveEnterTimestamp",
            "--property=InactiveEnterTimestamp",
            "--property=Description",
            "--property=MemoryCurrent",
            "--property=MemoryPeak",
            "--property=CPUUsageNSec",
            "--property=TasksCurrent",
            "--property=NRestarts",
        ]

        def complete(code, status, stdout, stderr):
            self._server_refresh_in_flight = False

            data = None

            if command_succeeded(code, status):
                data = parse_properties(stdout)
                self.status_received.emit(data)
            else:
                self.error_occurred.emit(
                    stderr.strip() or "Unable to inspect server."
                )

            callbacks = self._server_refresh_callbacks
            self._server_refresh_callbacks = []

            for pending_callback in callbacks:
                pending_callback(data)

        self._run(args, complete)

    def refresh_backup_timer(self):
        if self._backup_refresh_in_flight:
            return

        self._backup_refresh_in_flight = True

        args = [
            "show",
            BACKUP_TIMER,
            "--property=Id",
            "--property=Description",
            "--property=LoadState",
            "--property=ActiveState",
            "--property=SubState",
            "--property=UnitFileState",
            "--property=NextElapseUSecRealtime",
            "--property=LastTriggerUSec",
            "--property=Result",
        ]

        def complete(code, status, stdout, stderr):
            self._backup_refresh_in_flight = False

            if command_succeeded(code, status):
                self.backup_timer_received.emit(
                    parse_properties(stdout)
                )
            else:
                self.error_occurred.emit(
                    stderr.strip() or "Unable to inspect backup timer."
                )

        self._run(args, complete)

    def refresh_backup_service(self):
        if self._backup_service_refresh_in_flight:
            return

        self._backup_service_refresh_in_flight = True

        args = [
            "show",
            BACKUP_SERVICE,
            "--property=Id",
            "--property=Description",
            "--property=LoadState",
            "--property=ActiveState",
            "--property=SubState",
            "--property=UnitFileState",
            "--property=ActiveEnterTimestamp",
            "--property=InactiveEnterTimestamp",
            "--property=ExecMainStatus",
            "--property=Result",
        ]

        def complete(code, status, stdout, stderr):
            self._backup_service_refresh_in_flight = False

            if command_succeeded(code, status):
                self.backup_service_received.emit(
                    parse_properties(stdout)
                )
            else:
                self.error_occurred.emit(
                    stderr.strip() or "Unable to inspect backup service."
                )

        self._run(args, complete)

    def control_server(self, action: str):
        if action not in ALLOWED_SERVER_ACTIONS:
            self.error_occurred.emit(
                "Unsupported server operation."
            )
            return False

        if self.operation_pending:
            self.operation_state_changed.emit(
                "rejected",
                "Another server operation is already in progress.",
            )
            return False

        self._active_operation = action
        self._target_state = (
            "inactive" if action == "stop" else "active"
        )
        self._timed_out_command = False
        self._pending_outcome = None
        self._pending_verified_state = "unknown"

        self.operation_state_changed.emit(
            "requesting",
            f"Requesting server {action}...",
        )

        timeout_ms = (
            STOP_VERIFY_TIMEOUT_MS
            if action in {"stop", "restart"}
            else START_VERIFY_TIMEOUT_MS
        )

        self._run(
            [action, SERVER_UNIT],
            lambda code, status, stdout, stderr: self._control_command_done(
                action, code, status, stderr
            ),
            timeout_ms=timeout_ms,
        )

        return True

    def _control_command_done(
        self, action, code, status, stderr, timed_out=None
    ):
        if self._active_operation != action:
            return

        is_timeout = (
            timed_out
            if timed_out is not None
            else (
                self._timed_out_command
                or stderr.strip().startswith("Command timed out after ")
            )
        )
        self._timed_out_command = False

        # Killing the systemctl client does not prove that systemd
        # cancelled the underlying job. Inspect the actual unit state.
        if is_timeout:
            self.operation_state_changed.emit(
                "verifying",
                "systemctl client timed out; checking the actual server state...",
            )
            self._operation_timeout.start(TIMEOUT_RECOVERY_VERIFY_MS)
            self._poll_operation()
            return

        if not command_succeeded(code, status):
            self._pending_outcome = OperationOutcome.COMMAND_FAILED
            self._pending_verified_state = "unknown"
            self._finish_operation(
                False,
                stderr.strip() or f"Server {action} command failed.",
            )
            return

        self.operation_state_changed.emit(
            "verifying",
            f"systemd accepted {action}; verifying server state...",
        )

        timeout_ms = (
            STOP_VERIFY_TIMEOUT_MS
            if action in {"stop", "restart"}
            else START_VERIFY_TIMEOUT_MS
        )

        self._operation_timeout.start(timeout_ms)
        self._poll_operation()

    def _poll_operation(self):
        if not self.operation_pending:
            return

        self.refresh_server(self._verify_server_state)

    def _verify_server_state(self, data):
        if not self.operation_pending:
            return

        if data is None:
            self._poll_timer.start()
            return

        state = data.get("ActiveState", "unknown")

        if state == self._target_state:
            self._pending_outcome = OperationOutcome.VERIFIED
            self._pending_verified_state = state
            self._finish_operation(
                True,
                f"Server state verified: {state}.",
            )
            return

        if state == "failed" and self._target_state == "active":
            exit_status = data.get("ExecMainStatus", "unknown")
            self._pending_outcome = OperationOutcome.FAILED_STATE
            self._pending_verified_state = state
            self._finish_operation(
                False,
                f"Server entered failed state. Exit status: {exit_status}.",
            )
            return

        self._poll_timer.start()

    def _verification_timeout(self):
        if not self.operation_pending:
            return

        action = self._active_operation
        self._pending_outcome = OperationOutcome.UNCERTAIN_TIMEOUT
        self._pending_verified_state = "unknown"

        self._finish_operation(
            False,
            f"Server {action} outcome could not be verified before "
            "the timeout. Check the actual systemd service state.",
        )

    def _finish_operation(self, success, message):
        action = self._active_operation

        if action is None:
            return

        self._poll_timer.stop()
        self._operation_timeout.stop()

        outcome = self._pending_outcome or (
            OperationOutcome.VERIFIED
            if success
            else OperationOutcome.COMMAND_FAILED
        )
        verified_state = self._pending_verified_state

        self._active_operation = None
        self._target_state = None
        self._timed_out_command = False
        self._pending_outcome = None
        self._pending_verified_state = "unknown"

        result = OperationResult(
            action=action,
            success=success,
            outcome=outcome,
            message=message,
            verified_state=verified_state,
        )

        self.operation_state_changed.emit(
            "completed" if success else "failed",
            message,
        )

        self.operation_result.emit(result)
        self.operation_finished.emit(
            action,
            success,
            message,
        )

        self.refresh_server()
