from PySide6.QtCore import QObject, QProcess, Signal

from leoworld_control_center.core.process import (
    AsyncCommandRunner,
    CommandResult,
    redact_sensitive_text,
)
from leoworld_control_center.core.systemd import SERVER_UNIT

DEFAULT_LOG_LIMIT = 500
MAX_LOG_LIMIT = 5000


def clamp_log_limit(limit: int) -> int:
    return max(1, min(int(limit), MAX_LOG_LIMIT))


def split_log_lines(buffer: str, chunk: str) -> tuple[list[str], str]:
    """Split an incoming text chunk into complete lines plus trailing remainder."""
    combined = buffer + chunk
    if not combined:
        return [], ""

    parts = combined.split("\n")
    remainder = parts.pop()
    lines = [line.rstrip("\r") for line in parts if line.rstrip("\r")]
    return lines, remainder


class JournalLogClient(QObject):
    """Read-only systemd journal client for the existing Minecraft server unit."""

    history_loaded = Signal(list)
    lines_received = Signal(list)
    follow_state_changed = Signal(bool)
    error_occurred = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._runner = AsyncCommandRunner(self)
        self._history_in_flight = False
        self._follow_process: QProcess | None = None
        self._stopping_follow = False
        self._stdout_buffer = ""

    @property
    def is_following(self) -> bool:
        return (
            self._follow_process is not None
            and self._follow_process.state() != QProcess.ProcessState.NotRunning
        )

    @property
    def has_running_processes(self) -> bool:
        return self._runner.has_running_processes or self.is_following

    def fetch_history(self, limit: int = DEFAULT_LOG_LIMIT) -> bool:
        if self._history_in_flight:
            return False

        self._history_in_flight = True
        safe_limit = clamp_log_limit(limit)
        args = [
            "--user",
            "-u",
            SERVER_UNIT,
            "-n",
            str(safe_limit),
            "--no-pager",
            "-o",
            "short-iso",
        ]

        def complete(result: CommandResult) -> None:
            self._history_in_flight = False
            if result.succeeded:
                lines = [
                    redact_sensitive_text(line.rstrip("\r"))
                    for line in result.stdout.splitlines()
                    if line.strip()
                ]
                self.history_loaded.emit(lines)
            else:
                self.error_occurred.emit(
                    redact_sensitive_text(
                        result.stderr.strip() or "Unable to read server journal."
                    )
                )

        return self._runner.run("journalctl", args, complete)

    def start_follow(self, initial_lines: int = 0) -> bool:
        if self.is_following:
            return True

        self._stopping_follow = False
        self._stdout_buffer = ""

        process = QProcess(self)
        self._follow_process = process

        def on_ready_stdout() -> None:
            if process is not self._follow_process:
                return
            chunk = bytes(process.readAllStandardOutput()).decode(
                "utf-8", errors="replace"
            )
            lines, self._stdout_buffer = split_log_lines(
                self._stdout_buffer, chunk
            )
            if lines:
                self.lines_received.emit(
                    [redact_sensitive_text(line) for line in lines]
                )

        def on_finished(code: int, status: QProcess.ExitStatus) -> None:
            was_stopping = self._stopping_follow
            stderr = bytes(process.readAllStandardError()).decode(
                "utf-8", errors="replace"
            ).strip()

            if self._stdout_buffer.strip():
                self.lines_received.emit(
                    [redact_sensitive_text(self._stdout_buffer.strip())]
                )
                self._stdout_buffer = ""

            if process is self._follow_process:
                self._follow_process = None

            self._stopping_follow = False
            self.follow_state_changed.emit(False)
            process.deleteLater()

            if not was_stopping and (
                code != 0 or status != QProcess.ExitStatus.NormalExit
            ):
                self.error_occurred.emit(
                    redact_sensitive_text(stderr)
                    if stderr
                    else f"journalctl follow exited with code {code}."
                )

        def on_error(error: QProcess.ProcessError) -> None:
            if error == QProcess.ProcessError.FailedToStart:
                if process is self._follow_process:
                    self._follow_process = None
                self._stopping_follow = False
                self.follow_state_changed.emit(False)
                self.error_occurred.emit(
                    process.errorString() or "Failed to start journalctl."
                )
                process.deleteLater()

        process.readyReadStandardOutput.connect(on_ready_stdout)
        process.finished.connect(on_finished)
        process.errorOccurred.connect(on_error)

        safe_initial = max(0, min(int(initial_lines), MAX_LOG_LIMIT))
        args = [
            "--user",
            "-u",
            SERVER_UNIT,
            "-n",
            str(safe_initial),
            "-f",
            "--no-pager",
            "-o",
            "short-iso",
        ]
        process.start("journalctl", args)
        self.follow_state_changed.emit(True)
        return True

    def stop_follow(self) -> None:
        process = self._follow_process
        if process is None:
            return

        self._stopping_follow = True
        if process.state() != QProcess.ProcessState.NotRunning:
            process.terminate()
            if not process.waitForFinished(500):
                process.kill()
                process.waitForFinished(500)
        else:
            self._follow_process = None
            self._stopping_follow = False
            self.follow_state_changed.emit(False)

    def cleanup(self) -> None:
        self.stop_follow()
        self._runner.terminate_all()
