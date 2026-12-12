from dataclasses import dataclass, field
from enum import StrEnum


class BackupVerificationState(StrEnum):
    """Read-only structural verification state (never claims full restorability)."""

    VERIFIED_STRUCTURE = "verified_structure"
    INCOMPLETE = "incomplete"
    UNREADABLE = "unreadable"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class BackupVerificationResult:
    """Read-only structural verification findings for a single backup snapshot."""

    backup_path: str
    backup_name: str
    state: BackupVerificationState = BackupVerificationState.UNKNOWN
    layout_type: str = "unknown"
    size_bytes: int | None = None
    level_dat_status: str = "unchecked"
    region_status: str = "unchecked"
    region_file_count: int = 0
    server_properties_status: str = "unchecked"
    whitelist_status: str = "unchecked"
    ops_status: str = "unchecked"
    auth_metadata_status: str = "unchecked"
    issues: tuple[str, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    summary: str = "Not verified"


@dataclass(frozen=True)
class RestoreCheckItem:
    """Single item in the read-only restore preflight readiness checklist."""

    key: str
    label: str
    status: str  # "pass" | "warning" | "blocked"
    detail: str


@dataclass(frozen=True)
class RestorePreflightReport:
    """Complete read-only restore readiness report for a selected snapshot."""

    snapshot_name: str = ""
    snapshot_path: str = ""
    target_dir: str = ""
    readiness_state: str = "blocked"  # "blocked" | "attention" | "ready_for_manual"
    readiness_label: str = "Blocked"
    estimated_required_bytes: int | None = None
    available_bytes: int | None = None
    checks: tuple[RestoreCheckItem, ...] = field(default_factory=tuple)
    manual_instructions: str = ""


@dataclass(frozen=True)
class BackupTimerStatus:
    """Normalized systemd timer status for automated backups."""

    unit_name: str = "leoworld-backup.timer"
    description: str = ""
    load_state: str = "unknown"
    active_state: str = "unknown"
    sub_state: str = "unknown"
    unit_file_state: str = "unknown"
    next_elapse: str = ""
    last_trigger: str = ""
    result: str = ""

    @classmethod
    def from_properties(cls, props: dict[str, str]) -> "BackupTimerStatus":
        return cls(
            unit_name=props.get("Id", "leoworld-backup.timer")
            or "leoworld-backup.timer",
            description=props.get("Description", ""),
            load_state=props.get("LoadState", "unknown") or "unknown",
            active_state=props.get("ActiveState", "unknown") or "unknown",
            sub_state=props.get("SubState", "unknown") or "unknown",
            unit_file_state=props.get("UnitFileState", "unknown") or "unknown",
            next_elapse=props.get("NextElapseUSecRealtime", ""),
            last_trigger=props.get("LastTriggerUSec", ""),
            result=props.get("Result", ""),
        )


@dataclass(frozen=True)
class BackupServiceStatus:
    """Normalized systemd service status for backup executions."""

    unit_name: str = "leoworld-backup.service"
    description: str = ""
    load_state: str = "unknown"
    active_state: str = "unknown"
    sub_state: str = "unknown"
    unit_file_state: str = "unknown"
    active_enter_timestamp: str = ""
    inactive_enter_timestamp: str = ""
    exec_main_status: str = ""
    result: str = ""

    @property
    def last_execution(self) -> str:
        return (
            self.inactive_enter_timestamp
            or self.active_enter_timestamp
            or "—"
        )

    @classmethod
    def from_properties(cls, props: dict[str, str]) -> "BackupServiceStatus":
        return cls(
            unit_name=props.get("Id", "leoworld-backup.service")
            or "leoworld-backup.service",
            description=props.get("Description", ""),
            load_state=props.get("LoadState", "unknown") or "unknown",
            active_state=props.get("ActiveState", "unknown") or "unknown",
            sub_state=props.get("SubState", "unknown") or "unknown",
            unit_file_state=props.get("UnitFileState", "unknown") or "unknown",
            active_enter_timestamp=props.get("ActiveEnterTimestamp", ""),
            inactive_enter_timestamp=props.get("InactiveEnterTimestamp", ""),
            exec_main_status=props.get("ExecMainStatus", ""),
            result=props.get("Result", ""),
        )


@dataclass(frozen=True)
class BackupEntry:
    """Read-only metadata describing a single backup directory."""

    name: str
    category: str
    path: str
    timestamp_display: str
    sort_timestamp: float
    size_bytes: int | None = None
    has_world_level: bool = False


@dataclass(frozen=True)
class BackupRunRecord:
    """Summary of a single leoworld-backup.service execution from journalctl."""

    timestamp: str
    status: str
    summary: str
    reported_size: str = ""


@dataclass(frozen=True)
class BackupHealthSummary:
    """Computed read-only health and storage trend diagnostics for backups."""

    health_state: str = "Unknown"
    summary_text: str = ""
    daily_count: int = 0
    weekly_count: int = 0
    manual_count: int = 0
    newest_timestamp: str = "—"
    oldest_timestamp: str = "—"
    latest_size_bytes: int | None = None
    average_size_bytes: int | None = None
    size_trend_text: str = "—"


@dataclass(frozen=True)
class BackupInventory:
    """Complete read-only backup directory inventory and capacity summary."""

    backup_root: str
    script_path: str
    script_exists: bool
    root_exists: bool
    entries: tuple[BackupEntry, ...] = field(default_factory=tuple)
    total_size_bytes: int | None = None
    available_bytes: int | None = None
    filesystem_total_bytes: int | None = None
    recent_runs: tuple[BackupRunRecord, ...] = field(default_factory=tuple)
    health: BackupHealthSummary | None = None
    error: str = ""
