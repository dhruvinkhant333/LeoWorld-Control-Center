import re
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QProcess, QTimer

ALLOWED_EXECUTABLES = frozenset({
    "systemctl",
    "journalctl",
    "du",
    "df",
    "findmnt",
    "btrfs",
    "tailscale",
    "ss",
    "ps",
    "firewall-cmd",
})

DEFAULT_COMMAND_TIMEOUT_MS = 15000


def format_bytes(num_bytes: int | None) -> str:
    """Format a byte count into human-readable binary units."""
    if num_bytes is None or num_bytes < 0:
        return "—"

    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


_AUTH_COMMAND_PATTERNS = (
    # Match `/login <arg>` (1 arg) and `/register` / `/changepassword` (1-2 args)
    # on a single line without consuming newlines or unrelated trailing text.
    re.compile(
        r"(?i)(?<![A-Za-z0-9_/])(/login)(?:[ \t]+(?:\"[^\"\r\n]+\"|'[^'\r\n]+'|[^\s\r\n]+))"
    ),
    re.compile(
        r"(?i)(?<![A-Za-z0-9_/])(/(?:register|changepassword))(?:[ \t]+(?:\"[^\"\r\n]+\"|'[^'\r\n]+'|[^\s\r\n]+)){1,2}"
    ),
)
_TSKEY_PATTERN = re.compile(r"tskey-[A-Za-z0-9_-]+")
_AUTH_FILE_PATTERN = re.compile(r"offline-utils-auth\.json")
_SECRET_KV_PATTERN = re.compile(
    r"(?i)\b(password|secret|token|apikey)(\s*[:=]\s*)(?:\"[^\"\r\n]+\"|'[^'\r\n]+'|[^\s\r\n]+)"
)


def redact_sensitive_text(
    text: str,
    *,
    collapse_whitespace: bool = False,
    redact_auth_filenames: bool = False,
) -> str:
    """Redact authentication command secrets, tokens, and credential pairs in text."""
    cleaned = text or ""
    if collapse_whitespace:
        cleaned = " ".join(cleaned.split())
    for pattern in _AUTH_COMMAND_PATTERNS:
        cleaned = pattern.sub(r"\1 [redacted]", cleaned)
    cleaned = _TSKEY_PATTERN.sub("[redacted]", cleaned)
    if redact_auth_filenames:
        cleaned = _AUTH_FILE_PATTERN.sub("[redacted]", cleaned)
    cleaned = _SECRET_KV_PATTERN.sub(r"\1\2[redacted]", cleaned)
    return cleaned


@dataclass(frozen=True)
class CommandResult:
    """Structured result of an asynchronous QProcess command execution."""

    program: str
    args: tuple[str, ...]
    exit_code: int
    exit_status: QProcess.ExitStatus | None
    stdout: str
    stderr: str
    timed_out: bool = False
    startup_error: str = ""

    @property
    def succeeded(self) -> bool:
        return (
            not self.timed_out
            and not self.startup_error
            and self.exit_code == 0
            and self.exit_status == QProcess.ExitStatus.NormalExit
        )


class AsyncCommandRunner(QObject):
    """Shared asynchronous QProcess runner with explicit executable allowlist."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._processes: list[QProcess] = []

    @property
    def has_running_processes(self) -> bool:
        return any(
            proc.state() != QProcess.ProcessState.NotRunning
            for proc in self._processes
        )

    def run(
        self,
        program: str,
        args: list[str],
        callback: Callable[[CommandResult], None],
        timeout_ms: int = DEFAULT_COMMAND_TIMEOUT_MS,
    ) -> bool:
        if program not in ALLOWED_EXECUTABLES:
            callback(
                CommandResult(
                    program=program,
                    args=tuple(args),
                    exit_code=-1,
                    exit_status=None,
                    stdout="",
                    stderr=f"Command '{program}' is not in the allowlist.",
                    startup_error="Disallowed executable",
                )
            )
            return False

        process = QProcess(self)
        self._processes.append(process)

        timeout = QTimer(process)
        timeout.setSingleShot(True)

        completed = False
        timed_out = False

        def finish(
            code: int,
            status: QProcess.ExitStatus | None,
            startup_error: str = "",
        ) -> None:
            nonlocal completed
            if completed:
                return
            completed = True
            timeout.stop()

            stdout = bytes(process.readAllStandardOutput()).decode(
                "utf-8", errors="replace"
            )
            stderr = bytes(process.readAllStandardError()).decode(
                "utf-8", errors="replace"
            )

            if timed_out:
                stderr = f"Command timed out after {timeout_ms / 1000:g} seconds."
            elif startup_error and not stderr.strip():
                stderr = startup_error
            elif (
                code != 0 or status != QProcess.ExitStatus.NormalExit
            ) and not stderr.strip():
                if status == QProcess.ExitStatus.CrashExit:
                    stderr = f"{program} terminated unexpectedly."
                else:
                    stderr = f"{program} exited with code {code}."

            result = CommandResult(
                program=program,
                args=tuple(args),
                exit_code=code,
                exit_status=status,
                stdout=stdout,
                stderr=stderr,
                timed_out=timed_out,
                startup_error=startup_error,
            )

            try:
                callback(result)
            finally:
                if process in self._processes:
                    self._processes.remove(process)
                process.deleteLater()

        def on_timeout() -> None:
            nonlocal timed_out
            if completed:
                return
            timed_out = True
            process.kill()

        def on_finished(code: int, status: QProcess.ExitStatus) -> None:
            finish(code, status)

        def on_error(error: QProcess.ProcessError) -> None:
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
        process.start(program, list(args))
        return True

    def terminate_all(self) -> None:
        for proc in list(self._processes):
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.terminate()
                if not proc.waitForFinished(500):
                    proc.kill()
                    proc.waitForFinished(500)
