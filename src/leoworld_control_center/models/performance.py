import math
from dataclasses import dataclass, field
from enum import StrEnum


class OverloadSeverity(StrEnum):
    """Health and sustained-overload classification for server performance."""

    NORMAL = "normal"
    ELEVATED = "elevated"
    CRITICAL = "critical"
    RECOVERED = "recovered"
    UNAVAILABLE = "unavailable"


def _opt_int(val: object) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _opt_float(val: object) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        f = float(val)
        if math.isfinite(f):
            return f
    return None


@dataclass(frozen=True)
class PerformanceThresholds:
    """Configurable thresholds and hysteresis window for sustained overload detection."""

    cpu_warn_percent: float = 85.0
    cpu_crit_percent: float = 95.0
    mem_warn_mib: float = 1800.0
    mem_crit_mib: float = 2200.0
    sustained_samples: int = 3
    recovery_samples: int = 2


@dataclass(frozen=True)
class PerformanceSample:
    """Single bounded telemetry sample separating instant interval CPU from cumulative CPU."""

    wall_timestamp: str
    active_state: str
    sub_state: str = ""
    pid: int | None = None
    n_restarts: int | None = None
    instant_cpu_percent: float | None = None
    cumulative_cpu_seconds: float | None = None
    ps_cpu_percent: float | None = None
    cgroup_memory_bytes: int | None = None
    cgroup_memory_peak_bytes: int | None = None
    rss_bytes: int | None = None
    mem_percent: float | None = None
    threads: int | None = None
    uptime_seconds: int | None = None
    players_online: int | None = None
    backup_active: bool = False

    @property
    def effective_memory_bytes(self) -> int | None:
        if self.cgroup_memory_bytes is not None:
            return self.cgroup_memory_bytes
        return self.rss_bytes

    @property
    def effective_memory_mib(self) -> float | None:
        raw = self.effective_memory_bytes
        if raw is None:
            return None
        return round(raw / (1024.0 * 1024.0), 1)

    @property
    def memory_source(self) -> str:
        if self.cgroup_memory_bytes is not None:
            return "systemd cgroup"
        if self.rss_bytes is not None:
            return "ps RSS"
        return "unavailable"

    def to_dict(self) -> dict[str, object]:
        return {
            "wall_timestamp": self.wall_timestamp,
            "active_state": self.active_state,
            "sub_state": self.sub_state,
            "pid": self.pid,
            "n_restarts": self.n_restarts,
            "instant_cpu_percent": self.instant_cpu_percent,
            "cumulative_cpu_seconds": self.cumulative_cpu_seconds,
            "ps_cpu_percent": self.ps_cpu_percent,
            "cgroup_memory_bytes": self.cgroup_memory_bytes,
            "cgroup_memory_peak_bytes": self.cgroup_memory_peak_bytes,
            "rss_bytes": self.rss_bytes,
            "mem_percent": self.mem_percent,
            "threads": self.threads,
            "uptime_seconds": self.uptime_seconds,
            "players_online": self.players_online,
            "backup_active": self.backup_active,
        }

    @classmethod
    def from_mapping(cls, raw: dict) -> "PerformanceSample | None":
        ts = str(raw.get("wall_timestamp", "") or "").strip()
        state = str(raw.get("active_state", "") or "").strip()
        if not ts or not state:
            return None
        return cls(
            wall_timestamp=ts,
            active_state=state,
            sub_state=str(raw.get("sub_state", "") or ""),
            pid=_opt_int(raw.get("pid")),
            n_restarts=_opt_int(raw.get("n_restarts")),
            instant_cpu_percent=_opt_float(raw.get("instant_cpu_percent")),
            cumulative_cpu_seconds=_opt_float(raw.get("cumulative_cpu_seconds")),
            ps_cpu_percent=_opt_float(raw.get("ps_cpu_percent")),
            cgroup_memory_bytes=_opt_int(raw.get("cgroup_memory_bytes")),
            cgroup_memory_peak_bytes=_opt_int(raw.get("cgroup_memory_peak_bytes")),
            rss_bytes=_opt_int(raw.get("rss_bytes")),
            mem_percent=_opt_float(raw.get("mem_percent")),
            threads=_opt_int(raw.get("threads")),
            uptime_seconds=_opt_int(raw.get("uptime_seconds")),
            players_online=_opt_int(raw.get("players_online")),
            backup_active=bool(raw.get("backup_active", False)),
        )


@dataclass(frozen=True)
class RestartEvent:
    """Recorded lifecycle transition, restart, or backup correlation event."""

    timestamp: str
    event_type: str
    summary: str
    pid: int | None = None
    n_restarts: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "summary": self.summary,
            "pid": self.pid,
            "n_restarts": self.n_restarts,
        }

    @classmethod
    def from_mapping(cls, raw: dict) -> "RestartEvent | None":
        ts = str(raw.get("timestamp", "") or "").strip()
        ev = str(raw.get("event_type", "") or "").strip()
        summary = str(raw.get("summary", "") or "").strip()
        if not ts or not ev:
            return None
        return cls(
            timestamp=ts,
            event_type=ev,
            summary=summary,
            pid=_opt_int(raw.get("pid")),
            n_restarts=_opt_int(raw.get("n_restarts")),
        )


@dataclass(frozen=True)
class OverloadIncident:
    """Sustained overload incident with deduplication and recovery tracking."""

    incident_id: str
    metric: str
    severity: OverloadSeverity
    status: str
    started_at: str
    updated_at: str
    recovered_at: str = ""
    consecutive_samples: int = 0
    peak_value_text: str = ""
    summary: str = ""
    explanation: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "incident_id": self.incident_id,
            "metric": self.metric,
            "severity": str(self.severity),
            "status": self.status,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "recovered_at": self.recovered_at,
            "consecutive_samples": self.consecutive_samples,
            "peak_value_text": self.peak_value_text,
            "summary": self.summary,
            "explanation": self.explanation,
        }

    @classmethod
    def from_mapping(cls, raw: dict) -> "OverloadIncident | None":
        inc_id = str(raw.get("incident_id", "") or "").strip()
        metric = str(raw.get("metric", "") or "").strip()
        if not inc_id or not metric:
            return None
        raw_sev = str(raw.get("severity", "normal") or "normal")
        try:
            sev = OverloadSeverity(raw_sev)
        except ValueError:
            sev = OverloadSeverity.NORMAL
        return cls(
            incident_id=inc_id,
            metric=metric,
            severity=sev,
            status=str(raw.get("status", "recovered") or "recovered"),
            started_at=str(raw.get("started_at", "") or ""),
            updated_at=str(raw.get("updated_at", "") or ""),
            recovered_at=str(raw.get("recovered_at", "") or ""),
            consecutive_samples=_opt_int(raw.get("consecutive_samples")) or 0,
            peak_value_text=str(raw.get("peak_value_text", "") or ""),
            summary=str(raw.get("summary", "") or ""),
            explanation=str(raw.get("explanation", "") or ""),
        )


@dataclass(frozen=True)
class PerformanceSnapshot:
    """Complete read-only performance, history, and overload status for UI pages."""

    latest_sample: PerformanceSample | None = None
    samples: tuple[PerformanceSample, ...] = field(default_factory=tuple)
    events: tuple[RestartEvent, ...] = field(default_factory=tuple)
    active_incidents: tuple[OverloadIncident, ...] = field(default_factory=tuple)
    recent_incidents: tuple[OverloadIncident, ...] = field(default_factory=tuple)
    overall_severity: OverloadSeverity = OverloadSeverity.UNAVAILABLE
    overall_summary: str = "Awaiting performance samples."
    thresholds: PerformanceThresholds = field(default_factory=PerformanceThresholds)
    journal_overload_warnings: tuple[str, ...] = field(default_factory=tuple)
    server_paused: bool | None = None
    backup_correlation_note: str = ""
    persistence_path: str = ""
    persistence_error: str = ""
    max_retained_samples: int = 360
