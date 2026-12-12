from dataclasses import dataclass, field
from enum import StrEnum


class OperationOutcome(StrEnum):
    VERIFIED = "verified"
    FAILED_STATE = "failed_state"
    COMMAND_FAILED = "command_failed"
    UNCERTAIN_TIMEOUT = "uncertain_timeout"


def parse_systemd_uint(raw: str | None) -> int | None:
    """Parse a systemd unsigned integer property, ignoring unset sentinel values."""
    if not raw:
        return None
    stripped = raw.strip()
    if not stripped or stripped == "[not set]":
        return None
    try:
        value = int(stripped)
    except ValueError:
        return None
    # systemd uses UINT64_MAX (2**64 - 1) to indicate unset cgroup counters.
    if value < 0 or value >= (1 << 63):
        return None
    return value


def format_duration_seconds(seconds: float | None) -> str:
    """Format elapsed seconds into a compact human-readable duration."""
    if seconds is None or seconds < 0:
        return "—"
    total = int(seconds)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


@dataclass(frozen=True)
class OperationResult:
    """Structured result for guarded server lifecycle operations."""

    action: str
    success: bool
    outcome: OperationOutcome
    message: str
    verified_state: str = "unknown"


@dataclass(frozen=True)
class ServerStatus:
    """Normalized systemd unit status for the LeoWorld Minecraft server."""

    unit_name: str = "leoworld-26.4.service"
    description: str = ""
    load_state: str = "unknown"
    active_state: str = "unknown"
    sub_state: str = "unknown"
    unit_file_state: str = "unknown"
    main_pid: str = "0"
    exec_main_status: str = ""
    exec_main_code: str = ""
    result: str = ""
    active_enter_timestamp: str = ""
    inactive_enter_timestamp: str = ""
    memory_current_bytes: int | None = None
    memory_peak_bytes: int | None = None
    cpu_usage_nsec: int | None = None
    tasks_current: int | None = None
    n_restarts: int | None = None

    @property
    def is_active(self) -> bool:
        return self.active_state == "active"

    @property
    def is_failed(self) -> bool:
        return self.active_state == "failed"

    @property
    def display_pid(self) -> str:
        if not self.main_pid or self.main_pid == "0":
            return "—"
        return self.main_pid

    @property
    def numeric_pid(self) -> int | None:
        try:
            pid = int(self.main_pid)
            return pid if pid > 0 else None
        except (TypeError, ValueError):
            return None

    @property
    def display_started(self) -> str:
        return self.active_enter_timestamp or "—"

    @property
    def display_stopped(self) -> str:
        return self.inactive_enter_timestamp or "—"

    @property
    def display_exit_status(self) -> str:
        if not self.exec_main_status and not self.result:
            return "—"
        if self.exec_main_status and self.result:
            return f"{self.exec_main_status} ({self.result})"
        return self.exec_main_status or self.result

    @property
    def cpu_time_seconds(self) -> float | None:
        if self.cpu_usage_nsec is None:
            return None
        return self.cpu_usage_nsec / 1_000_000_000.0

    @classmethod
    def from_properties(
        cls,
        props: dict[str, str],
        unit_name: str = "leoworld-26.4.service",
    ) -> "ServerStatus":
        return cls(
            unit_name=props.get("Id", unit_name) or unit_name,
            description=props.get("Description", ""),
            load_state=props.get("LoadState", "unknown") or "unknown",
            active_state=props.get("ActiveState", "unknown") or "unknown",
            sub_state=props.get("SubState", "unknown") or "unknown",
            unit_file_state=props.get("UnitFileState", "unknown") or "unknown",
            main_pid=props.get("MainPID", "0") or "0",
            exec_main_status=props.get("ExecMainStatus", ""),
            exec_main_code=props.get("ExecMainCode", ""),
            result=props.get("Result", ""),
            active_enter_timestamp=props.get("ActiveEnterTimestamp", ""),
            inactive_enter_timestamp=props.get("InactiveEnterTimestamp", ""),
            memory_current_bytes=parse_systemd_uint(props.get("MemoryCurrent")),
            memory_peak_bytes=parse_systemd_uint(props.get("MemoryPeak")),
            cpu_usage_nsec=parse_systemd_uint(props.get("CPUUsageNSec")),
            tasks_current=parse_systemd_uint(props.get("TasksCurrent")),
            n_restarts=parse_systemd_uint(props.get("NRestarts")),
        )


@dataclass(frozen=True)
class ServerProcessHealth:
    """Read-only Java process metrics and optional localhost SLP player status."""

    pid: int | None = None
    process_name: str = ""
    is_java: bool = False
    cpu_percent: float | None = None
    mem_percent: float | None = None
    rss_bytes: int | None = None
    uptime_seconds: int | None = None
    threads: int | None = None
    proc_state: str = ""
    players_online: int | None = None
    players_max: int | None = None
    slp_version: str = ""
    slp_motd: str = ""
    slp_available: bool | None = None
    slp_note: str = ""
    players_sample: tuple[tuple[str, str], ...] = field(default_factory=tuple)
