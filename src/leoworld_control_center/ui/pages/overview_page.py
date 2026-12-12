import platform
import sys

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center import __version__
from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.core.remote_access import assess_remote_access
from leoworld_control_center.core.server_config import (
    OFFLINE_MODE_WARNING,
    ServerConfigInfo,
)
from leoworld_control_center.models.backup_status import (
    BackupInventory,
    BackupServiceStatus,
    BackupTimerStatus,
)
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    RemoteAccessState,
    StorageStatus,
)
from leoworld_control_center.models.notifications import AlertEvent
from leoworld_control_center.models.performance import (
    OverloadSeverity,
    PerformanceSnapshot,
)
from leoworld_control_center.models.players import PlayerDataState, PlayerInventory
from leoworld_control_center.models.server_status import (
    ServerProcessHealth,
    ServerStatus,
    format_duration_seconds,
)
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    MetricTile,
    StatusBadge,
)
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.pages.helpers import (
    configure_readonly_table,
    systemd_tone,
)


class OverviewPage(BasePage):
    """Unified dashboard summarizing server, backups, storage, and network."""

    refresh_requested = Signal()
    control_requested = Signal(str)
    clear_alerts_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Overview",
            "Live status across the existing LeoWorld server and host infrastructure.",
            parent,
        )

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh dashboard")
        self.refresh_button.setAccessibleDescription(
            "Refresh server, player, backup, storage, and network diagnostics."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        self.server_badge = StatusBadge("Checking", "neutral")
        self.server_card = Card("MINECRAFT SERVER", accessory=self.server_badge)

        self.server_state_label = QLabel("Checking service...")
        self.server_state_label.setObjectName("metric")
        self.server_card.body_layout.addWidget(self.server_state_label)

        self.server_kv = KeyValueGrid()
        self.server_kv.add_row("unit", "Systemd Unit", "leoworld-26.4.service")
        self.server_kv.add_row("pid", "Process ID")
        self.server_kv.add_row("started", "Started")
        self.server_kv.add_row("endpoint", "Local Bind", "Checking...")
        self.server_kv.add_row("auth", "Player Auth (online-mode)", "Checking...")
        self.server_kv.add_row("load", "Load & Overload Status", "Checking...")
        self.server_card.body_layout.addWidget(self.server_kv)

        health_strip = QGridLayout()
        health_strip.setSpacing(10)
        self.uptime_tile = MetricTile("UPTIME", "—")
        self.memory_tile = MetricTile("MEMORY", "—")
        self.cpu_tile = MetricTile("CPU / THREADS", "—")
        self.players_tile = MetricTile("PLAYERS", "—")
        health_strip.addWidget(self.uptime_tile, 0, 0)
        health_strip.addWidget(self.memory_tile, 0, 1)
        health_strip.addWidget(self.cpu_tile, 0, 2)
        health_strip.addWidget(self.players_tile, 0, 3)
        self.server_card.body_layout.addLayout(health_strip)

        self.auth_banner = InfoBanner("", "warning")
        self.auth_banner.hide()
        self.server_card.body_layout.addWidget(self.auth_banner)

        self.operation_banner = InfoBanner("", "info")
        self.operation_banner.hide()
        self.server_card.body_layout.addWidget(self.operation_banner)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.start_button = QPushButton("Start")
        self.start_button.setAccessibleName("Start Minecraft server")
        self.start_button.setAccessibleDescription(
            "Prompt for confirmation and start the managed Minecraft server service."
        )
        self.start_button.setProperty("variant", "primary")
        self.stop_button = QPushButton("Stop")
        self.stop_button.setAccessibleName("Stop Minecraft server")
        self.stop_button.setAccessibleDescription(
            "Prompt for confirmation and stop the managed Minecraft server service."
        )
        self.stop_button.setProperty("variant", "danger")
        self.restart_button = QPushButton("Restart")
        self.restart_button.setAccessibleName("Restart Minecraft server")
        self.restart_button.setAccessibleDescription(
            "Prompt for confirmation and restart the managed Minecraft server service."
        )

        self.start_button.clicked.connect(lambda: self.control_requested.emit("start"))
        self.stop_button.clicked.connect(lambda: self.control_requested.emit("stop"))
        self.restart_button.clicked.connect(lambda: self.control_requested.emit("restart"))

        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.restart_button)
        controls.addStretch()
        self.server_card.body_layout.addLayout(controls)
        self.page_layout.addWidget(self.server_card)

        grid = QGridLayout()
        grid.setSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self.backup_badge = StatusBadge("Checking", "neutral")
        self.backup_card = Card("AUTOMATED BACKUPS", accessory=self.backup_badge)
        self.backup_kv = KeyValueGrid()
        self.backup_kv.add_row("timer", "Timer State", "Checking timer...")
        self.backup_kv.add_row("next", "Next Execution")
        self.backup_kv.add_row("last", "Last Service Run")
        self.backup_kv.add_row("inventory", "Snapshots")
        self.backup_card.body_layout.addWidget(self.backup_kv)
        self.backup_card.body_layout.addStretch()

        self.storage_badge = StatusBadge("Checking", "neutral")
        self.storage_card = Card("STORAGE", accessory=self.storage_badge)
        self.storage_kv = KeyValueGrid()
        self.storage_kv.add_row("filesystem", "Filesystem")
        self.storage_kv.add_row("capacity", "Used / Total")
        self.storage_kv.add_row("available", "Available")
        self.storage_kv.add_row("backups", "Backup Footprint")
        self.storage_card.body_layout.addWidget(self.storage_kv)
        self.storage_card.body_layout.addStretch()

        self.network_badge = StatusBadge("Checking", "neutral")
        self.network_card = Card("NETWORK & ACCESS", accessory=self.network_badge)
        self.network_kv = KeyValueGrid()
        self.network_kv.add_row("tailscale", "Tailscale")
        self.network_kv.add_row("ts_ip", "Tailnet Address")
        self.network_kv.add_row("listener", "Local Listener (25565)")
        self.network_kv.add_row("reachability", "Remote Tailscale Access")
        self.network_card.body_layout.addWidget(self.network_kv)
        self.network_card.body_layout.addStretch()

        self.app_card = Card("APPLICATION & ENVIRONMENT")
        self.app_kv = KeyValueGrid()
        self.app_kv.add_row("version", "LeoWorld CC", f"v{__version__}")
        self.app_kv.add_row("minecraft", "Server Runtime", "Checking...")
        self.app_kv.add_row(
            "platform",
            "Host Platform",
            f"Linux {platform.release()} · KDE / Qt {self._qt_version()}",
        )
        self.app_kv.add_row(
            "python",
            "Python Runtime",
            f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )
        self.app_card.body_layout.addWidget(self.app_kv)
        self.app_card.body_layout.addStretch()

        grid.addWidget(self.backup_card, 0, 0)
        grid.addWidget(self.storage_card, 0, 1)
        grid.addWidget(self.network_card, 1, 0)
        grid.addWidget(self.app_card, 1, 1)
        self.page_layout.addLayout(grid)

        self.alerts_badge = StatusBadge("0 alerts", "neutral")
        self.alerts_card = Card("RECENT ALERTS", accessory=self.alerts_badge)
        self.alerts_table = QTableWidget()
        self.alerts_table.setAccessibleName("Recent server and host alerts")
        self.alerts_table.setAccessibleDescription(
            "Read-only table of recent sanitized server, backup, storage, network, and performance alerts."
        )
        configure_readonly_table(
            self.alerts_table,
            ["Time", "Severity", "Alert", "Summary"],
        )
        hdr = self.alerts_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.alerts_table.setMaximumHeight(165)
        self.alerts_card.body_layout.addWidget(self.alerts_table)

        alert_actions = QHBoxLayout()
        self.clear_alerts_button = QPushButton("Clear Alerts")
        self.clear_alerts_button.setAccessibleName("Clear recent alert history")
        self.clear_alerts_button.setAccessibleDescription(
            "Clear recorded alerts from the in-app recent alerts list."
        )
        self.clear_alerts_button.clicked.connect(self.clear_alerts_requested.emit)
        alert_actions.addStretch()
        alert_actions.addWidget(self.clear_alerts_button)
        self.alerts_card.body_layout.addLayout(alert_actions)
        self.alerts_card.hide()
        self.page_layout.addWidget(self.alerts_card)

        notice = QLabel(
            "Read-only monitoring is active. Refreshing the dashboard never edits "
            "server configuration, world files, or backup data."
        )
        notice.setObjectName("muted")
        notice.setWordWrap(True)
        self.page_layout.addWidget(notice)
        self.page_layout.addStretch()

    @staticmethod
    def _qt_version() -> str:
        from PySide6.QtCore import qVersion

        return qVersion()

    def update_server(self, status: ServerStatus) -> None:
        self.server_state_label.setText(
            f"{status.active_state.upper()}  ·  {status.sub_state}"
        )
        self.server_badge.set_state(
            status.active_state.upper(),
            systemd_tone(status.active_state),
        )
        self.server_kv.set_value("unit", status.unit_name)
        self.server_kv.set_value("pid", status.display_pid)
        self.server_kv.set_value("started", status.display_started)
        if status.memory_current_bytes is not None:
            self.memory_tile.set_value(format_bytes(status.memory_current_bytes))
        elif not status.is_active:
            self.memory_tile.set_value("Inactive")

    def update_server_health(self, health: ServerProcessHealth) -> None:
        if health.uptime_seconds is not None:
            self.uptime_tile.set_value(
                format_duration_seconds(health.uptime_seconds)
            )
        else:
            self.uptime_tile.set_value("Unavailable")

        if health.rss_bytes is not None:
            pct = (
                f"{health.mem_percent:.1f}% RSS"
                if health.mem_percent is not None
                else "RSS"
            )
            self.memory_tile.set_value(format_bytes(health.rss_bytes), pct)

        if health.cpu_percent is not None:
            threads = (
                f"{health.threads} threads"
                if health.threads is not None
                else ""
            )
            self.cpu_tile.set_value(f"{health.cpu_percent:.1f}%", threads)
        else:
            self.cpu_tile.set_value("Unavailable", "")

        if health.slp_available and health.players_online is not None:
            max_p = health.players_max if health.players_max is not None else "?"
            self.players_tile.set_value(
                f"{health.players_online} / {max_p}",
                health.slp_version or "Verified SLP",
            )
        elif health.slp_available is False:
            self.players_tile.set_value("Unavailable", health.slp_note or "Offline")
        else:
            self.players_tile.set_value("Unavailable", health.slp_note or "")

        runtime_parts = []
        if health.slp_version:
            runtime_parts.append(f"Minecraft {health.slp_version}")
        if health.is_java and health.process_name:
            runtime_parts.append(f"Java {health.process_name}")
        self.app_kv.set_value(
            "minecraft",
            " · ".join(runtime_parts) if runtime_parts else "Unavailable",
        )

    def update_players(self, inv: PlayerInventory) -> None:
        if inv.data_state == PlayerDataState.CACHED_OFFLINE:
            self.players_tile.set_value(
                "0 (Offline)",
                f"{len(inv.whitelist)} whitelisted · {len(inv.usercache)} cached",
            )
            return

        if inv.online_count is not None:
            max_p = inv.max_players if inv.max_players is not None else "?"
            sub = inv.state_label
            if inv.identity_warnings:
                sub = f"{inv.state_label} · {len(inv.identity_warnings)} notice(s)"
            self.players_tile.set_value(f"{inv.online_count} / {max_p}", sub)
            return

        self.players_tile.set_value("Unavailable", inv.state_label)

    def update_performance(self, snapshot: PerformanceSnapshot) -> None:
        latest = snapshot.latest_sample
        if latest is not None and latest.active_state == "active":
            if latest.instant_cpu_percent is not None:
                threads = (
                    f"{latest.threads} threads"
                    if latest.threads is not None
                    else ""
                )
                cum = (
                    f" · Cum: {format_duration_seconds(latest.cumulative_cpu_seconds)}"
                    if latest.cumulative_cpu_seconds is not None
                    else ""
                )
                self.cpu_tile.set_value(
                    f"{latest.instant_cpu_percent:.1f}%",
                    f"{threads}{cum}".strip(" ·"),
                )
            if latest.effective_memory_bytes is not None:
                peak = format_bytes(latest.cgroup_memory_peak_bytes)
                self.memory_tile.set_value(
                    format_bytes(latest.effective_memory_bytes),
                    f"Peak: {peak}" if peak != "—" else latest.memory_source,
                )

        if snapshot.overall_severity == OverloadSeverity.CRITICAL:
            self.server_kv.set_value("load", f"CRITICAL — {snapshot.overall_summary}")
        elif snapshot.overall_severity == OverloadSeverity.ELEVATED:
            self.server_kv.set_value("load", f"ELEVATED — {snapshot.overall_summary}")
        elif snapshot.overall_severity == OverloadSeverity.RECOVERED:
            self.server_kv.set_value("load", f"RECOVERED — {snapshot.overall_summary}")
        elif snapshot.overall_severity == OverloadSeverity.NORMAL:
            restarts = (
                f" · {latest.n_restarts} restart(s)"
                if (latest and latest.n_restarts is not None)
                else ""
            )
            self.server_kv.set_value(
                "load", f"{snapshot.overall_summary}{restarts}"
            )
        else:
            self.server_kv.set_value("load", snapshot.overall_summary)

    def update_server_config(self, config: ServerConfigInfo) -> None:
        if not config.exists:
            self.server_kv.set_value("endpoint", "Unavailable")
            self.server_kv.set_value("auth", "Unavailable (server.properties not found)")
            self.auth_banner.hide()
            return

        ip = config.server_ip or "0.0.0.0"
        max_p = f"max {config.max_players} players" if config.max_players else "default limits"
        self.server_kv.set_value("endpoint", f"{ip}:{config.server_port} ({max_p})")

        if config.online_mode is False:
            self.server_kv.set_value(
                "auth",
                "Disabled (online-mode=false — no Mojang/Microsoft verification)",
            )
            self.auth_banner.set_message(OFFLINE_MODE_WARNING, "warning")
            self.auth_banner.show()
        elif config.online_mode is True:
            self.server_kv.set_value("auth", "Enabled (online-mode=true)")
            self.auth_banner.hide()
        else:
            self.server_kv.set_value("auth", "Unknown")
            self.auth_banner.hide()

    def set_controls_enabled(self, can_start: bool, can_stop: bool) -> None:
        self.start_button.setEnabled(can_start)
        self.stop_button.setEnabled(can_stop)
        self.restart_button.setEnabled(can_stop)

    def set_operation_feedback(self, message: str, tone: str = "info") -> None:
        if not message:
            self.operation_banner.hide()
            return
        self.operation_banner.set_message(message, tone)
        self.operation_banner.show()

    def update_backup_timer(self, timer: BackupTimerStatus) -> None:
        self.backup_badge.set_state(
            timer.active_state.upper(),
            systemd_tone(timer.active_state),
        )
        self.backup_kv.set_value(
            "timer", f"{timer.active_state.upper()} · {timer.sub_state}"
        )
        self.backup_kv.set_value("next", timer.next_elapse or "—")

    def update_backup_service(self, service: BackupServiceStatus) -> None:
        suffix = f" ({service.result})" if service.result else ""
        self.backup_kv.set_value("last", f"{service.last_execution}{suffix}")

    def update_backup_inventory(self, inventory: BackupInventory) -> None:
        if not inventory.root_exists:
            self.backup_kv.set_value("inventory", "Directory unavailable")
            return
        total = format_bytes(inventory.total_size_bytes)
        self.backup_kv.set_value(
            "inventory", f"{len(inventory.entries)} entries · {total}"
        )

    def update_storage(self, storage: StorageStatus) -> None:
        if storage.error and storage.total_bytes is None:
            self.storage_badge.set_state("Unavailable", "warning")
            self.storage_kv.set_value("filesystem", "Unavailable")
            return

        pct_text = (
            f"{storage.usage_percent:.1f}%"
            if storage.usage_percent is not None
            else "—"
        )
        tone = "success"
        if storage.usage_percent is not None:
            if storage.usage_percent >= 90:
                tone = "danger"
            elif storage.usage_percent >= 80:
                tone = "warning"
        self.storage_badge.set_state(f"{pct_text} used", tone)

        comp = (
            f" ({storage.compression})"
            if storage.compression and storage.compression != "unavailable"
            else ""
        )
        self.storage_kv.set_value(
            "filesystem", f"{storage.filesystem_type}{comp}"
        )
        self.storage_kv.set_value(
            "capacity",
            f"{format_bytes(storage.used_bytes)} / {format_bytes(storage.total_bytes)}",
        )
        self.storage_kv.set_value(
            "available", format_bytes(storage.available_bytes)
        )
        self.storage_kv.set_value(
            "backups", format_bytes(storage.backup_dir_bytes)
        )

    def update_network(
        self,
        net: NetworkStatus,
        assessment: RemoteAccessAssessment | None = None,
    ) -> None:
        resolved = assessment or assess_remote_access(net)

        short_badges = {
            RemoteAccessState.LOCAL_ONLY: "Local-Only",
            RemoteAccessState.PRIVATE_TAILNET_CONFIGURED: "Tailnet Ready",
            RemoteAccessState.REMOTE_UNAVAILABLE: "Remote Off",
            RemoteAccessState.PUBLIC_EXPOSURE_DETECTED: "Public Risk",
            RemoteAccessState.POTENTIAL_LAN_EXPOSURE: "LAN Risk",
            RemoteAccessState.UNKNOWN_INCOMPLETE: "Incomplete",
        }
        self.network_badge.set_state(
            short_badges.get(resolved.state, resolved.state_label),
            resolved.severity,
        )

        if not net.tailscale_installed:
            self.network_kv.set_value(
                "tailscale",
                "Check failed" if net.tailscale_check_failed else "Not installed / unavailable",
            )
        elif net.tailscale_running:
            self.network_kv.set_value(
                "tailscale",
                f"Running · v{net.tailscale_version}",
            )
        else:
            self.network_kv.set_value(
                "tailscale",
                f"{net.backend_state} · v{net.tailscale_version}",
            )

        ip_text = ", ".join(net.tailscale_ips) if net.tailscale_ips else "—"
        self.network_kv.set_value("ts_ip", ip_text)

        if net.server_listening is True:
            addrs = ", ".join(net.server_bind_addresses) or "listening"
            self.network_kv.set_value("listener", f"Listening ({addrs})")
        elif net.server_listening is False:
            self.network_kv.set_value("listener", "Not listening")
        else:
            self.network_kv.set_value("listener", "Unavailable")

        if resolved.state == RemoteAccessState.PRIVATE_TAILNET_CONFIGURED:
            remote_summary = f"Serve active ({resolved.tailnet_endpoint})"
        elif resolved.state == RemoteAccessState.LOCAL_ONLY:
            remote_summary = "Local-only (Serve not configured)"
        else:
            remote_summary = resolved.headline or resolved.state_label
        self.network_kv.set_value("reachability", remote_summary)

    def update_alerts(self, alerts: tuple[AlertEvent, ...]) -> None:
        if not alerts:
            self.alerts_table.setRowCount(0)
            self.alerts_badge.set_state("0 alerts", "neutral")
            self.alerts_card.hide()
            return

        shown = alerts[:8]
        has_critical = any(a.severity == "critical" for a in shown)
        self.alerts_badge.set_state(
            f"{len(alerts)} alert(s)",
            "danger" if has_critical else "warning",
        )
        self.alerts_table.setRowCount(len(shown))
        for row, event in enumerate(shown):
            self.alerts_table.setItem(row, 0, QTableWidgetItem(event.timestamp))
            self.alerts_table.setItem(row, 1, QTableWidgetItem(event.severity.upper()))
            self.alerts_table.setItem(row, 2, QTableWidgetItem(event.title))
            self.alerts_table.setItem(row, 3, QTableWidgetItem(event.message))
        self.alerts_card.show()
