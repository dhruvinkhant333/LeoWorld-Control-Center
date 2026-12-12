from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.models.performance import (
    OverloadSeverity,
    PerformanceSnapshot,
)
from leoworld_control_center.models.server_status import format_duration_seconds
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    MetricTile,
    StatusBadge,
    TrendChartWidget,
)
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.pages.helpers import configure_readonly_table


def _severity_tone(sev: OverloadSeverity) -> str:
    return {
        OverloadSeverity.NORMAL: "success",
        OverloadSeverity.ELEVATED: "warning",
        OverloadSeverity.CRITICAL: "danger",
        OverloadSeverity.RECOVERED: "info",
        OverloadSeverity.UNAVAILABLE: "neutral",
    }.get(sev, "neutral")


def _severity_label(sev: OverloadSeverity) -> str:
    return {
        OverloadSeverity.NORMAL: "Healthy",
        OverloadSeverity.ELEVATED: "Elevated Load",
        OverloadSeverity.CRITICAL: "Critical Overload",
        OverloadSeverity.RECOVERED: "Recovered",
        OverloadSeverity.UNAVAILABLE: "Unavailable / Idle",
    }.get(sev, "Unknown")


class PerformancePage(BasePage):
    """Real-time resource telemetry, bounded history charts, and overload incidents."""

    refresh_requested = Signal()
    clear_history_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Performance",
            "Systemd cgroup & Java process telemetry, bounded local history, and sustained overload detection.",
            parent,
        )

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh performance telemetry")
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        self.clear_button = QPushButton("Clear History")
        self.clear_button.setAccessibleName("Clear performance history")
        self.clear_button.setAccessibleDescription(
            "Delete locally persisted performance samples, events, and past incidents."
        )
        self.clear_button.clicked.connect(self._confirm_clear_history)
        self.header.add_action(self.clear_button)

        self.overload_badge = StatusBadge("Checking", "neutral")
        self.overload_banner = InfoBanner("", "info")
        self.overload_banner.hide()
        self.page_layout.addWidget(self.overload_banner)

        self.persistence_banner = InfoBanner("", "warning")
        self.persistence_banner.hide()
        self.page_layout.addWidget(self.persistence_banner)

        metrics_row = QGridLayout()
        metrics_row.setSpacing(12)
        self.cpu_tile = MetricTile(
            "CPU (INTERVAL)", "—", "Instantaneous cgroup delta"
        )
        self.memory_tile = MetricTile(
            "MEMORY (CURRENT)", "—", "Systemd cgroup / RSS"
        )
        self.uptime_tile = MetricTile(
            "UPTIME & RESTARTS", "—", "Service lifecycle"
        )
        self.threads_tile = MetricTile(
            "THREADS & STATE", "—", "Java process health"
        )
        metrics_row.addWidget(self.cpu_tile, 0, 0)
        metrics_row.addWidget(self.memory_tile, 0, 1)
        metrics_row.addWidget(self.uptime_tile, 0, 2)
        metrics_row.addWidget(self.threads_tile, 0, 3)
        self.page_layout.addLayout(metrics_row)

        charts_grid = QGridLayout()
        charts_grid.setSpacing(16)
        charts_grid.setColumnStretch(0, 1)
        charts_grid.setColumnStretch(1, 1)

        self.cpu_chart_card = Card("CPU INTERVAL HISTORY (%)", accessory=self.overload_badge)
        self.cpu_stats_label = QLabel(
            "Instantaneous monotonic interval CPU (distinct from cumulative CPU time)."
        )
        self.cpu_stats_label.setObjectName("muted")
        self.cpu_stats_label.setWordWrap(True)
        self.cpu_chart_card.body_layout.addWidget(self.cpu_stats_label)
        self.cpu_chart = TrendChartWidget(unit="%")
        self.cpu_chart.setAccessibleName("CPU usage history chart")
        self.cpu_chart_card.body_layout.addWidget(self.cpu_chart)

        self.mem_chart_card = Card("MEMORY USAGE HISTORY (MiB)")
        self.mem_stats_label = QLabel("Awaiting memory samples...")
        self.mem_stats_label.setObjectName("muted")
        self.mem_stats_label.setWordWrap(True)
        self.mem_chart_card.body_layout.addWidget(self.mem_stats_label)
        self.mem_chart = TrendChartWidget(unit=" MiB", accent_color="#3fb984")
        self.mem_chart.setAccessibleName("Memory usage history chart")
        self.mem_chart_card.body_layout.addWidget(self.mem_chart)

        charts_grid.addWidget(self.cpu_chart_card, 0, 0)
        charts_grid.addWidget(self.mem_chart_card, 0, 1)
        self.page_layout.addLayout(charts_grid)

        self.incidents_card = Card("OVERLOAD INCIDENTS & THRESHOLDS")
        self.thresholds_kv = KeyValueGrid()
        self.thresholds_kv.add_row("summary", "Current Load Assessment", "Checking...")
        self.thresholds_kv.add_row("thresholds", "Configured Thresholds", "—")
        self.thresholds_kv.add_row("history", "Bounded Retention", "—")
        self.thresholds_kv.add_row("backup", "Backup Correlation", "—")
        self.thresholds_kv.add_row("journal", "Journal Tick Warnings", "None observed")
        self.incidents_card.body_layout.addWidget(self.thresholds_kv)

        self.incidents_empty_label = QLabel(
            "No sustained overload incidents recorded."
        )
        self.incidents_empty_label.setObjectName("muted")
        self.incidents_card.body_layout.addWidget(self.incidents_empty_label)

        self.incidents_table = QTableWidget()
        configure_readonly_table(
            self.incidents_table,
            ["Summary", "Metric", "Severity", "Status", "Started", "Updated", "Peak"],
        )
        self.incidents_table.setAccessibleName("Overload incidents table")
        self.incidents_table.setMinimumHeight(140)
        self.incidents_table.hide()
        self.incidents_card.body_layout.addWidget(self.incidents_table)
        self.page_layout.addWidget(self.incidents_card)

        self.events_card = Card("UPTIME, RESTART & BACKUP CORRELATION EVENTS")
        self.events_empty_label = QLabel(
            "No lifecycle transitions or restart events recorded yet."
        )
        self.events_empty_label.setObjectName("muted")
        self.events_card.body_layout.addWidget(self.events_empty_label)

        self.events_table = QTableWidget()
        configure_readonly_table(
            self.events_table,
            ["Summary", "Timestamp", "Event", "PID", "Restarts"],
        )
        self.events_table.setAccessibleName("Server restart and correlation events table")
        self.events_table.setMinimumHeight(150)
        self.events_table.hide()
        self.events_card.body_layout.addWidget(self.events_table)
        self.page_layout.addWidget(self.events_card, 1)

    def _confirm_clear_history(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear Performance History",
            "Clear all locally stored performance samples, restart events, and overload incidents?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clear_history_requested.emit()

    def update_performance(self, snapshot: PerformanceSnapshot) -> None:
        tone = _severity_tone(snapshot.overall_severity)
        label = _severity_label(snapshot.overall_severity)
        self.overload_badge.set_state(label, tone)

        if snapshot.overall_severity in {
            OverloadSeverity.ELEVATED,
            OverloadSeverity.CRITICAL,
            OverloadSeverity.RECOVERED,
        }:
            self.overload_banner.set_message(
                f"{label}: {snapshot.overall_summary}",
                tone,
            )
            self.overload_banner.show()
        else:
            self.overload_banner.hide()

        if snapshot.persistence_error:
            self.persistence_banner.set_message(
                snapshot.persistence_error, "warning"
            )
            self.persistence_banner.show()
        else:
            self.persistence_banner.hide()

        latest = snapshot.latest_sample
        if latest is None:
            self.cpu_tile.set_value("Unavailable", "No samples yet")
            self.memory_tile.set_value("Unavailable", "No samples yet")
            self.uptime_tile.set_value("Unavailable", "No samples yet")
            self.threads_tile.set_value("Unavailable", "No samples yet")
        else:
            # CPU tile: distinguish instantaneous interval CPU from cumulative CPU time
            cum_str = (
                format_duration_seconds(latest.cumulative_cpu_seconds)
                if latest.cumulative_cpu_seconds is not None
                else "—"
            )
            ps_str = (
                f" · ps avg: {latest.ps_cpu_percent:.1f}%"
                if latest.ps_cpu_percent is not None
                else ""
            )
            if latest.active_state != "active":
                self.cpu_tile.set_value(
                    "Inactive", f"Cumulative: {cum_str}" if cum_str != "—" else "Server stopped"
                )
            elif latest.instant_cpu_percent is not None:
                self.cpu_tile.set_value(
                    f"{latest.instant_cpu_percent:.1f}%",
                    f"Cumulative: {cum_str}{ps_str}",
                )
            else:
                self.cpu_tile.set_value(
                    "Collecting...",
                    f"Cumulative: {cum_str}{ps_str}",
                )

            # Memory tile
            mem_bytes = latest.effective_memory_bytes
            peak_str = format_bytes(latest.cgroup_memory_peak_bytes)
            rss_str = format_bytes(latest.rss_bytes)
            if mem_bytes is not None:
                sub = f"Source: {latest.memory_source} · Peak: {peak_str}"
                if latest.rss_bytes is not None and latest.cgroup_memory_bytes is not None:
                    sub += f" · RSS: {rss_str}"
                self.memory_tile.set_value(format_bytes(mem_bytes), sub)
            elif latest.active_state != "active":
                self.memory_tile.set_value("Inactive", "Server stopped")
            else:
                self.memory_tile.set_value("Unavailable", "Memory metrics missing")

            # Uptime & Restarts tile
            restarts = (
                str(latest.n_restarts) if latest.n_restarts is not None else "—"
            )
            if latest.active_state != "active":
                self.uptime_tile.set_value(
                    latest.active_state.capitalize(),
                    f"Restarts: {restarts} · {latest.sub_state}",
                )
            else:
                uptime = format_duration_seconds(latest.uptime_seconds)
                self.uptime_tile.set_value(
                    uptime,
                    f"Restarts: {restarts} · PID {latest.pid or '—'}",
                )

            # Threads & State tile
            if latest.active_state != "active":
                self.threads_tile.set_value("Inactive", "No active process")
            elif latest.threads is not None:
                pause_note = " · Idle-paused" if snapshot.server_paused else ""
                self.threads_tile.set_value(
                    f"{latest.threads} threads",
                    f"State: {latest.active_state}/{latest.sub_state}{pause_note}",
                )
            else:
                self.threads_tile.set_value(
                    "Unavailable",
                    f"State: {latest.active_state}/{latest.sub_state}",
                )

        # Update charts honestly (None gaps stay gaps)
        t = snapshot.thresholds
        cpu_series = tuple(s.instant_cpu_percent for s in snapshot.samples)
        mem_series = tuple(s.effective_memory_mib for s in snapshot.samples)

        self.cpu_chart.set_series(
            cpu_series,
            warn_threshold=t.cpu_warn_percent,
            crit_threshold=t.cpu_crit_percent,
            empty_text="Awaiting interval CPU samples (needs >= 2 active polls)",
        )
        cpu_nums = [v for v in cpu_series if v is not None]
        if cpu_nums:
            avg_cpu = sum(cpu_nums) / len(cpu_nums)
            self.cpu_stats_label.setText(
                f"Latest: {cpu_nums[-1]:.1f}% · Avg: {avg_cpu:.1f}% · Peak: {max(cpu_nums):.1f}% "
                f"({len(cpu_nums)}/{len(cpu_series)} interval samples)"
            )
        else:
            self.cpu_stats_label.setText(
                "Instantaneous cgroup CPU % unavailable until 2+ active intervals are observed."
            )

        self.mem_chart.set_series(
            mem_series,
            warn_threshold=t.mem_warn_mib,
            crit_threshold=t.mem_crit_mib,
            empty_text="No memory samples recorded yet",
        )
        mem_nums = [v for v in mem_series if v is not None]
        if mem_nums:
            avg_mem = sum(mem_nums) / len(mem_nums)
            self.mem_stats_label.setText(
                f"Latest: {mem_nums[-1]:.0f} MiB · Avg: {avg_mem:.0f} MiB · Peak: {max(mem_nums):.0f} MiB"
            )
        else:
            self.mem_stats_label.setText("Memory metrics currently unavailable.")

        self.thresholds_kv.set_value("summary", snapshot.overall_summary)
        self.thresholds_kv.set_value(
            "thresholds",
            f"CPU warn {t.cpu_warn_percent:.0f}% / crit {t.cpu_crit_percent:.0f}% · "
            f"Mem warn {t.mem_warn_mib:.0f} MiB / crit {t.mem_crit_mib:.0f} MiB · "
            f"Sustained >= {t.sustained_samples} samples",
        )
        self.thresholds_kv.set_value(
            "history",
            f"{len(snapshot.samples)} / {snapshot.max_retained_samples} retained samples",
        )
        self.thresholds_kv.set_value(
            "backup", snapshot.backup_correlation_note or "—"
        )
        self.thresholds_kv.set_value(
            "journal",
            " · ".join(snapshot.journal_overload_warnings)
            if snapshot.journal_overload_warnings
            else "None observed",
        )

        if snapshot.recent_incidents:
            self.incidents_empty_label.hide()
            self.incidents_table.show()
            self.incidents_table.setRowCount(len(snapshot.recent_incidents))
            for row, inc in enumerate(snapshot.recent_incidents):
                self.incidents_table.setItem(row, 0, QTableWidgetItem(inc.summary))
                self.incidents_table.setItem(
                    row, 1, QTableWidgetItem(inc.metric.upper())
                )
                self.incidents_table.setItem(
                    row, 2, QTableWidgetItem(inc.severity.upper())
                )
                self.incidents_table.setItem(
                    row, 3, QTableWidgetItem(inc.status.capitalize())
                )
                self.incidents_table.setItem(row, 4, QTableWidgetItem(inc.started_at))
                self.incidents_table.setItem(
                    row,
                    5,
                    QTableWidgetItem(inc.recovered_at or inc.updated_at),
                )
                self.incidents_table.setItem(
                    row, 6, QTableWidgetItem(inc.peak_value_text or "—")
                )
        else:
            self.incidents_table.setRowCount(0)
            self.incidents_table.hide()
            self.incidents_empty_label.show()

        if snapshot.events:
            self.events_empty_label.hide()
            self.events_table.show()
            self.events_table.setRowCount(len(snapshot.events))
            for row, ev in enumerate(snapshot.events):
                self.events_table.setItem(row, 0, QTableWidgetItem(ev.summary))
                self.events_table.setItem(row, 1, QTableWidgetItem(ev.timestamp))
                self.events_table.setItem(row, 2, QTableWidgetItem(ev.event_type))
                self.events_table.setItem(
                    row,
                    3,
                    QTableWidgetItem(str(ev.pid) if ev.pid is not None else "—"),
                )
                self.events_table.setItem(
                    row,
                    4,
                    QTableWidgetItem(
                        str(ev.n_restarts) if ev.n_restarts is not None else "—"
                    ),
                )
        else:
            self.events_table.setRowCount(0)
            self.events_table.hide()
            self.events_empty_label.show()
