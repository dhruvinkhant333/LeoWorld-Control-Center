import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, Signal

from leoworld_control_center.models.backup_status import (
    BackupInventory,
    BackupServiceStatus,
)
from leoworld_control_center.models.performance import (
    OverloadIncident,
    OverloadSeverity,
    PerformanceSample,
    PerformanceSnapshot,
    PerformanceThresholds,
    RestartEvent,
)
from leoworld_control_center.models.server_status import (
    ServerProcessHealth,
    ServerStatus,
)

MAX_EVENTS = 100
MAX_INCIDENTS = 50
MAX_JOURNAL_WARNINGS = 15
MAX_HISTORY_FILE_BYTES = 2 * 1024 * 1024
MIN_CPU_SAMPLE_INTERVAL_SEC = 0.25


def default_performance_history_path() -> Path:
    state_dir = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.GenericStateLocation
    )
    if not state_dir:
        state_dir = os.environ.get("XDG_STATE_HOME", "")
    base = Path(state_dir) if state_dir else (Path.home() / ".local" / "state")
    return base / "leoworld-control-center" / "performance_history.json"


def compute_instant_cpu_percent(
    prev_mono: float | None,
    prev_cpu_nsec: int | None,
    prev_pid: int | None,
    now_mono: float,
    now_cpu_nsec: int | None,
    now_pid: int | None,
) -> float | None:
    """Compute instantaneous CPU % from monotonic interval and cumulative cgroup CPU ns."""
    if (
        prev_mono is None
        or prev_cpu_nsec is None
        or now_cpu_nsec is None
        or prev_pid is None
        or now_pid is None
        or prev_pid <= 0
        or now_pid <= 0
        or prev_pid != now_pid
    ):
        return None

    delta_t = now_mono - prev_mono
    if delta_t <= MIN_CPU_SAMPLE_INTERVAL_SEC:
        return None

    delta_cpu_nsec = now_cpu_nsec - prev_cpu_nsec
    if delta_cpu_nsec < 0:
        return None

    pct = (delta_cpu_nsec / (delta_t * 1_000_000_000.0)) * 100.0
    return round(pct, 1)


def parse_performance_journal_lines(
    lines: list[str],
) -> tuple[tuple[str, ...], bool | None]:
    """Extract sanitized tick-overload warnings and empty-pause state from journal lines."""
    warnings: list[str] = []
    paused: bool | None = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if "Can't keep up!" in line or "Is the server overloaded?" in line:
            idx = line.find("Can't keep up!")
            msg = line[idx:] if idx >= 0 else "Server tick overload warning"
            if msg not in warnings:
                warnings.append(msg)
        elif "Server empty for" in line and "pausing" in line:
            paused = True
        elif (
            "logged in with entity id" in line
            or "joined the game" in line
            or "Starting minecraft server version" in line
        ):
            paused = False

    return tuple(warnings[-MAX_JOURNAL_WARNINGS:]), paused


class _MetricTracker:
    """Sustained-breach and hysteresis recovery state for a single metric."""

    def __init__(self, metric: str):
        self.metric = metric
        self.breach_streak = 0
        self.recovery_streak = 0
        self.peak_value = 0.0
        self.active_incident: OverloadIncident | None = None


class PerformanceHistoryService(QObject):
    """Tracks resource telemetry, bounded persistent history, and sustained overload alerts."""

    snapshot_received = Signal(object)
    incident_alert = Signal(object)

    def __init__(
        self,
        history_path: Path | None = None,
        thresholds: PerformanceThresholds | None = None,
        max_samples: int = 360,
        clock: Callable[[], float] | None = None,
        now_fn: Callable[[], datetime] | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._history_path = (
            Path(history_path)
            if history_path is not None
            else default_performance_history_path()
        )
        self._thresholds = thresholds or PerformanceThresholds()
        self._max_samples = max(10, min(int(max_samples), 5000))
        self._clock = clock or time.monotonic
        self._now_fn = now_fn or datetime.now

        self._samples: list[PerformanceSample] = []
        self._events: list[RestartEvent] = []
        self._incidents: list[OverloadIncident] = []
        self._journal_warnings: list[str] = []
        self._server_paused: bool | None = None
        self._persistence_error: str = ""

        self._prev_mono: float | None = None
        self._prev_cpu_nsec: int | None = None
        self._prev_pid: int | None = None
        self._prev_active_state: str | None = None
        self._prev_n_restarts: int | None = None
        self._prev_backup_active: bool | None = None
        self._incident_seq = 0
        self._last_recovered_notice: OverloadIncident | None = None

        self._trackers: dict[str, _MetricTracker] = {
            "cpu": _MetricTracker("cpu"),
            "memory": _MetricTracker("memory"),
        }

    @property
    def history_path(self) -> Path:
        return self._history_path

    @property
    def thresholds(self) -> PerformanceThresholds:
        return self._thresholds

    def configure(
        self,
        thresholds: PerformanceThresholds,
        max_samples: int,
    ) -> None:
        self._thresholds = thresholds
        self._max_samples = max(10, min(int(max_samples), 5000))
        if len(self._samples) > self._max_samples:
            self._samples = self._samples[-self._max_samples :]

    def load(self) -> PerformanceSnapshot:
        """Load bounded local history safely, tolerating missing, corrupt, or unreadable files."""
        self._persistence_error = ""
        if not self._history_path.exists():
            return self.current_snapshot()

        try:
            size = self._history_path.stat().st_size
            if size > MAX_HISTORY_FILE_BYTES:
                self._persistence_error = "History file exceeded safe size limit; starting fresh buffer."
                return self.current_snapshot()
            raw_text = self._history_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self._persistence_error = f"Unable to read performance history ({exc})."
            return self.current_snapshot()

        if not raw_text.strip():
            return self.current_snapshot()

        try:
            payload = json.loads(raw_text)
        except ValueError:
            self._persistence_error = "Performance history file was malformed; using clean in-memory buffer."
            return self.current_snapshot()

        if not isinstance(payload, dict):
            self._persistence_error = "Unexpected performance history JSON structure."
            return self.current_snapshot()

        loaded_samples: list[PerformanceSample] = []
        for item in payload.get("samples") or []:
            if isinstance(item, dict):
                sample = PerformanceSample.from_mapping(item)
                if sample is not None:
                    loaded_samples.append(sample)
        self._samples = loaded_samples[-self._max_samples :]

        loaded_events: list[RestartEvent] = []
        for item in payload.get("events") or []:
            if isinstance(item, dict):
                ev = RestartEvent.from_mapping(item)
                if ev is not None:
                    loaded_events.append(ev)
        self._events = loaded_events[-MAX_EVENTS:]

        loaded_incidents: list[OverloadIncident] = []
        now_iso = self._now_fn().strftime("%Y-%m-%d %H:%M:%S")
        for item in payload.get("incidents") or []:
            if isinstance(item, dict):
                inc = OverloadIncident.from_mapping(item)
                if inc is not None:
                    # Prior-session active incidents cannot be presumed ongoing across app restart.
                    if inc.status == "active":
                        inc = OverloadIncident(
                            incident_id=inc.incident_id,
                            metric=inc.metric,
                            severity=OverloadSeverity.RECOVERED,
                            status="recovered",
                            started_at=inc.started_at,
                            updated_at=now_iso,
                            recovered_at=now_iso,
                            consecutive_samples=inc.consecutive_samples,
                            peak_value_text=inc.peak_value_text,
                            summary=inc.summary,
                            explanation="Closed when monitoring session ended.",
                        )
                    loaded_incidents.append(inc)
        self._incidents = loaded_incidents[-MAX_INCIDENTS:]
        self._incident_seq = len(self._incidents)
        return self.current_snapshot()

    def save(self) -> bool:
        """Persist bounded history atomically to local state storage."""
        payload = {
            "version": 1,
            "samples": [s.to_dict() for s in self._samples[-self._max_samples :]],
            "events": [e.to_dict() for e in self._events[-MAX_EVENTS:]],
            "incidents": [i.to_dict() for i in self._incidents[-MAX_INCIDENTS:]],
        }
        serialized = json.dumps(payload, indent=2) + "\n"
        tmp_path: Path | None = None
        try:
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._history_path.parent,
                prefix=".perf-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self._history_path)
            tmp_path = None
            self._persistence_error = ""
            return True
        except OSError as exc:
            self._persistence_error = f"Unable to persist performance history ({exc})."
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            return False

    def ingest_journal_lines(self, lines: list[str], replace: bool = False) -> None:
        """Update sanitized tick-overload warnings and empty-pause indicator from journal lines."""
        warnings, paused = parse_performance_journal_lines(lines)
        if replace:
            self._journal_warnings = list(warnings)
        else:
            for w in warnings:
                if w not in self._journal_warnings:
                    self._journal_warnings.append(w)
            self._journal_warnings = self._journal_warnings[-MAX_JOURNAL_WARNINGS:]
        if paused is not None:
            self._server_paused = paused

    def record_observation(
        self,
        server_status: ServerStatus | None,
        process_health: ServerProcessHealth | None = None,
        backup_service: BackupServiceStatus | None = None,
        backup_inventory: BackupInventory | None = None,
        persist: bool = True,
    ) -> PerformanceSnapshot:
        """Record one telemetry sample, update overload incidents, and emit snapshot."""
        now_mono = self._clock()
        now_iso = self._now_fn().strftime("%Y-%m-%d %H:%M:%S")

        backup_active = bool(
            backup_service
            and backup_service.active_state in {"active", "activating"}
        )

        if server_status is None:
            self._reset_monotonic_cpu()
            snapshot = self.current_snapshot(
                backup_service=backup_service,
                backup_inventory=backup_inventory,
            )
            self.snapshot_received.emit(snapshot)
            return snapshot

        pid = server_status.numeric_pid
        cpu_nsec = server_status.cpu_usage_nsec
        is_active = server_status.is_active

        instant_cpu = (
            compute_instant_cpu_percent(
                self._prev_mono,
                self._prev_cpu_nsec,
                self._prev_pid,
                now_mono,
                cpu_nsec,
                pid,
            )
            if is_active
            else None
        )

        threads = (
            process_health.threads
            if (process_health and process_health.threads is not None)
            else server_status.tasks_current
        )
        uptime_seconds = (
            process_health.uptime_seconds
            if (process_health and process_health.uptime_seconds is not None)
            else None
        )
        players_online = (
            process_health.players_online
            if (process_health and process_health.slp_available and process_health.players_online is not None)
            else None
        )

        sample = PerformanceSample(
            wall_timestamp=now_iso,
            active_state=server_status.active_state,
            sub_state=server_status.sub_state,
            pid=pid,
            n_restarts=server_status.n_restarts,
            instant_cpu_percent=instant_cpu,
            cumulative_cpu_seconds=server_status.cpu_time_seconds,
            ps_cpu_percent=process_health.cpu_percent if process_health else None,
            cgroup_memory_bytes=server_status.memory_current_bytes,
            cgroup_memory_peak_bytes=server_status.memory_peak_bytes,
            rss_bytes=process_health.rss_bytes if process_health else None,
            mem_percent=process_health.mem_percent if process_health else None,
            threads=threads,
            uptime_seconds=uptime_seconds,
            players_online=players_online,
            backup_active=backup_active,
        )

        self._record_lifecycle_events(sample, server_status, backup_active)
        self._samples.append(sample)
        if len(self._samples) > self._max_samples:
            self._samples = self._samples[-self._max_samples :]

        if is_active:
            self._prev_mono = now_mono
            self._prev_cpu_nsec = cpu_nsec
            self._prev_pid = pid
        else:
            self._reset_monotonic_cpu()
            self._server_paused = None

        self._evaluate_overload(sample)

        if persist:
            self.save()

        snapshot = self.current_snapshot(
            backup_service=backup_service,
            backup_inventory=backup_inventory,
        )
        self.snapshot_received.emit(snapshot)
        return snapshot

    def clear_history(self, persist: bool = True) -> PerformanceSnapshot:
        """Clear stored samples, events, and historical incidents."""
        self._samples.clear()
        self._events.clear()
        self._incidents.clear()
        self._journal_warnings.clear()
        self._last_recovered_notice = None
        for tracker in self._trackers.values():
            tracker.breach_streak = 0
            tracker.recovery_streak = 0
            tracker.peak_value = 0.0
            tracker.active_incident = None
        if persist:
            self.save()
        snapshot = self.current_snapshot()
        self.snapshot_received.emit(snapshot)
        return snapshot

    def _reset_monotonic_cpu(self) -> None:
        self._prev_mono = None
        self._prev_cpu_nsec = None
        self._prev_pid = None

    def _append_event(self, event: RestartEvent) -> None:
        self._events.append(event)
        if len(self._events) > MAX_EVENTS:
            self._events = self._events[-MAX_EVENTS:]

    def _record_lifecycle_events(
        self,
        sample: PerformanceSample,
        status: ServerStatus,
        backup_active: bool,
    ) -> None:
        ts = sample.wall_timestamp
        if self._prev_backup_active is False and backup_active:
            self._append_event(
                RestartEvent(
                    timestamp=ts,
                    event_type="backup_window",
                    summary="Automated backup service active (may stop/restart server).",
                    pid=sample.pid,
                    n_restarts=sample.n_restarts,
                )
            )
        elif self._prev_backup_active is True and not backup_active:
            self._append_event(
                RestartEvent(
                    timestamp=ts,
                    event_type="backup_window",
                    summary="Backup service execution finished.",
                    pid=sample.pid,
                    n_restarts=sample.n_restarts,
                )
            )
        self._prev_backup_active = backup_active

        if self._prev_active_state is not None:
            if self._prev_active_state != "active" and status.is_active:
                self._append_event(
                    RestartEvent(
                        timestamp=ts,
                        event_type="started",
                        summary="Server entered active state.",
                        pid=sample.pid,
                        n_restarts=sample.n_restarts,
                    )
                )
            elif self._prev_active_state == "active" and status.is_failed:
                self._append_event(
                    RestartEvent(
                        timestamp=ts,
                        event_type="failed",
                        summary=f"Server entered failed state ({status.display_exit_status}).",
                        pid=sample.pid,
                        n_restarts=sample.n_restarts,
                    )
                )
            elif self._prev_active_state == "active" and not status.is_active:
                note = (
                    "Server stopped during backup window."
                    if backup_active
                    else f"Server stopped ({status.active_state}/{status.sub_state})."
                )
                self._append_event(
                    RestartEvent(
                        timestamp=ts,
                        event_type="stopped",
                        summary=note,
                        pid=sample.pid,
                        n_restarts=sample.n_restarts,
                    )
                )
            elif (
                status.is_active
                and self._prev_pid is not None
                and sample.pid is not None
                and sample.pid != self._prev_pid
            ):
                self._append_event(
                    RestartEvent(
                        timestamp=ts,
                        event_type="restarted",
                        summary=f"Server process restarted (PID {self._prev_pid} -> {sample.pid}).",
                        pid=sample.pid,
                        n_restarts=sample.n_restarts,
                    )
                )

        if (
            self._prev_n_restarts is not None
            and sample.n_restarts is not None
            and sample.n_restarts > self._prev_n_restarts
        ):
            self._append_event(
                RestartEvent(
                    timestamp=ts,
                    event_type="n_restarts_incremented",
                    summary=f"Systemd restart counter increased ({self._prev_n_restarts} -> {sample.n_restarts}).",
                    pid=sample.pid,
                    n_restarts=sample.n_restarts,
                )
            )

        self._prev_active_state = status.active_state
        self._prev_n_restarts = sample.n_restarts

    def _evaluate_overload(self, sample: PerformanceSample) -> None:
        self._last_recovered_notice = None
        t = self._thresholds

        if sample.active_state != "active":
            for metric, tracker in self._trackers.items():
                tracker.breach_streak = 0
                tracker.recovery_streak = 0
                if tracker.active_incident is not None:
                    closed = OverloadIncident(
                        incident_id=tracker.active_incident.incident_id,
                        metric=metric,
                        severity=OverloadSeverity.RECOVERED,
                        status="recovered",
                        started_at=tracker.active_incident.started_at,
                        updated_at=sample.wall_timestamp,
                        recovered_at=sample.wall_timestamp,
                        consecutive_samples=tracker.active_incident.consecutive_samples,
                        peak_value_text=tracker.active_incident.peak_value_text,
                        summary=f"{metric.upper()} overload cleared (server {sample.active_state}).",
                        explanation="Monitoring closed active incident when server stopped.",
                    )
                    self._replace_incident(closed)
                    tracker.active_incident = None
                    self._last_recovered_notice = closed
                    self.incident_alert.emit(closed)
            return

        self._evaluate_single_metric(
            tracker=self._trackers["cpu"],
            value=sample.instant_cpu_percent,
            warn=t.cpu_warn_percent,
            crit=t.cpu_crit_percent,
            hysteresis=max(0.0, t.cpu_warn_percent - 5.0),
            unit="%",
            timestamp=sample.wall_timestamp,
            sustained_req=t.sustained_samples,
            recovery_req=t.recovery_samples,
        )
        self._evaluate_single_metric(
            tracker=self._trackers["memory"],
            value=sample.effective_memory_mib,
            warn=t.mem_warn_mib,
            crit=t.mem_crit_mib,
            hysteresis=max(0.0, t.mem_warn_mib - 64.0),
            unit=" MiB",
            timestamp=sample.wall_timestamp,
            sustained_req=t.sustained_samples,
            recovery_req=t.recovery_samples,
        )

    def _replace_incident(self, updated: OverloadIncident) -> None:
        for idx, existing in enumerate(self._incidents):
            if existing.incident_id == updated.incident_id:
                self._incidents[idx] = updated
                return
        self._incidents.append(updated)
        if len(self._incidents) > MAX_INCIDENTS:
            self._incidents = self._incidents[-MAX_INCIDENTS:]

    def _evaluate_single_metric(
        self,
        tracker: _MetricTracker,
        value: float | None,
        warn: float,
        crit: float,
        hysteresis: float,
        unit: str,
        timestamp: str,
        sustained_req: int,
        recovery_req: int,
    ) -> None:
        if value is None:
            tracker.breach_streak = 0
            tracker.recovery_streak = 0
            return

        if value >= warn:
            tracker.breach_streak += 1
            tracker.recovery_streak = 0
            tracker.peak_value = max(tracker.peak_value, value)
            sev = (
                OverloadSeverity.CRITICAL
                if value >= crit
                else OverloadSeverity.ELEVATED
            )
            val_fmt = f"{value:.1f}{unit}" if unit == "%" else f"{value:.0f}{unit}"
            peak_fmt = (
                f"{tracker.peak_value:.1f}{unit}"
                if unit == "%"
                else f"{tracker.peak_value:.0f}{unit}"
            )
            thresh_fmt = f"{warn:.0f}{unit}"

            if tracker.breach_streak < sustained_req:
                return

            if tracker.active_incident is None:
                self._incident_seq += 1
                incident = OverloadIncident(
                    incident_id=f"{tracker.metric}-{self._incident_seq}",
                    metric=tracker.metric,
                    severity=sev,
                    status="active",
                    started_at=timestamp,
                    updated_at=timestamp,
                    consecutive_samples=tracker.breach_streak,
                    peak_value_text=peak_fmt,
                    summary=(
                        f"Sustained {tracker.metric.upper()} overload ({val_fmt}, "
                        f"threshold {thresh_fmt})"
                    ),
                    explanation=(
                        f"{tracker.metric.upper()} remained at or above {thresh_fmt} for "
                        f"{tracker.breach_streak} consecutive samples."
                    ),
                )
                tracker.active_incident = incident
                self._replace_incident(incident)
                self.incident_alert.emit(incident)
            else:
                prev = tracker.active_incident
                new_sev = (
                    OverloadSeverity.CRITICAL
                    if (prev.severity == OverloadSeverity.CRITICAL or sev == OverloadSeverity.CRITICAL)
                    else OverloadSeverity.ELEVATED
                )
                escalated = new_sev != prev.severity
                updated = OverloadIncident(
                    incident_id=prev.incident_id,
                    metric=prev.metric,
                    severity=new_sev,
                    status="active",
                    started_at=prev.started_at,
                    updated_at=timestamp,
                    consecutive_samples=tracker.breach_streak,
                    peak_value_text=peak_fmt,
                    summary=(
                        f"Sustained {tracker.metric.upper()} overload ({val_fmt}, "
                        f"peak {peak_fmt})"
                    ),
                    explanation=(
                        f"{tracker.metric.upper()} remained elevated for "
                        f"{tracker.breach_streak} consecutive samples."
                    ),
                )
                tracker.active_incident = updated
                self._replace_incident(updated)
                if escalated:
                    self.incident_alert.emit(updated)
            return

        # Below warning threshold
        tracker.breach_streak = 0
        if tracker.active_incident is not None and value < hysteresis:
            tracker.recovery_streak += 1
            if tracker.recovery_streak >= recovery_req:
                prev = tracker.active_incident
                val_fmt = f"{value:.1f}{unit}" if unit == "%" else f"{value:.0f}{unit}"
                recovered = OverloadIncident(
                    incident_id=prev.incident_id,
                    metric=prev.metric,
                    severity=OverloadSeverity.RECOVERED,
                    status="recovered",
                    started_at=prev.started_at,
                    updated_at=timestamp,
                    recovered_at=timestamp,
                    consecutive_samples=prev.consecutive_samples,
                    peak_value_text=prev.peak_value_text,
                    summary=(
                        f"{prev.metric.upper()} returned to normal ({val_fmt}; "
                        f"peak was {prev.peak_value_text})."
                    ),
                    explanation=(
                        f"Sustained normal readings for {tracker.recovery_streak} consecutive samples."
                    ),
                )
                tracker.active_incident = None
                tracker.recovery_streak = 0
                tracker.peak_value = 0.0
                self._replace_incident(recovered)
                self._last_recovered_notice = recovered
                self.incident_alert.emit(recovered)

    def current_snapshot(
        self,
        backup_service: BackupServiceStatus | None = None,
        backup_inventory: BackupInventory | None = None,
    ) -> PerformanceSnapshot:
        latest = self._samples[-1] if self._samples else None
        active = tuple(
            t.active_incident
            for t in self._trackers.values()
            if t.active_incident is not None
        )

        if latest is None or latest.active_state != "active":
            if latest is None:
                sev = OverloadSeverity.UNAVAILABLE
                summary = "No telemetry samples recorded yet."
            else:
                sev = OverloadSeverity.UNAVAILABLE
                summary = f"Server is {latest.active_state}; active load monitoring paused."
        elif any(i.severity == OverloadSeverity.CRITICAL for i in active):
            sev = OverloadSeverity.CRITICAL
            summary = " · ".join(i.summary for i in active)
        elif active:
            sev = OverloadSeverity.ELEVATED
            summary = " · ".join(i.summary for i in active)
        elif self._last_recovered_notice is not None:
            sev = OverloadSeverity.RECOVERED
            summary = self._last_recovered_notice.summary
        elif (
            latest.instant_cpu_percent is None
            and latest.effective_memory_bytes is None
        ):
            sev = OverloadSeverity.UNAVAILABLE
            summary = "Server active, awaiting interval CPU and memory metrics."
        else:
            sev = OverloadSeverity.NORMAL
            if self._server_paused:
                summary = "Healthy — server idle-paused (empty)."
            else:
                summary = "Healthy — CPU and memory within configured thresholds."

        backup_note = "No backup correlation events observed."
        if backup_service and backup_service.active_state in {"active", "activating"}:
            backup_note = "Backup service currently running (may stop/restart Minecraft)."
        elif backup_inventory and backup_inventory.recent_runs:
            last_run = backup_inventory.recent_runs[0]
            backup_note = f"Latest backup run: {last_run.timestamp} ({last_run.status})."

        return PerformanceSnapshot(
            latest_sample=latest,
            samples=tuple(self._samples),
            events=tuple(reversed(self._events[-MAX_EVENTS:])),
            active_incidents=active,
            recent_incidents=tuple(reversed(self._incidents[-MAX_INCIDENTS:])),
            overall_severity=sev,
            overall_summary=summary,
            thresholds=self._thresholds,
            journal_overload_warnings=tuple(self._journal_warnings),
            server_paused=self._server_paused,
            backup_correlation_note=backup_note,
            persistence_path=str(self._history_path),
            persistence_error=self._persistence_error,
            max_retained_samples=self._max_samples,
        )
