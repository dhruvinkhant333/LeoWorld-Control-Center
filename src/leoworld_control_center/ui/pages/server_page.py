from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton

from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.core.server_config import (
    DEFAULT_SERVER_DIR,
    OFFLINE_MODE_WARNING,
    ServerConfigInfo,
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
from leoworld_control_center.ui.pages.helpers import systemd_tone


class ServerPage(BasePage):
    """Detailed systemd unit view and guarded server lifecycle controls."""

    refresh_requested = Signal()
    control_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(
            "Server",
            "Inspect systemd unit state and run guarded Start, Stop, or Restart operations.",
            parent,
        )

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh server status")
        self.refresh_button.setAccessibleDescription(
            "Re-query systemd unit status, process health, and server configuration."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        self.state_badge = StatusBadge("Checking", "neutral")
        self.control_card = Card("SERVICE LIFECYCLE", accessory=self.state_badge)

        self.state_heading = QLabel("Checking service...")
        self.state_heading.setObjectName("metric")
        self.control_card.body_layout.addWidget(self.state_heading)

        self.operation_banner = InfoBanner(
            "Idle. All lifecycle controls require confirmation and verify systemd state.",
            "info",
        )
        self.control_card.body_layout.addWidget(self.operation_banner)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.start_button = QPushButton("Start Server")
        self.start_button.setAccessibleName("Start Minecraft server")
        self.start_button.setAccessibleDescription(
            "Prompt for confirmation and start the managed systemd server unit."
        )
        self.start_button.setProperty("variant", "primary")
        self.stop_button = QPushButton("Graceful Stop")
        self.stop_button.setAccessibleName("Stop Minecraft server gracefully")
        self.stop_button.setAccessibleDescription(
            "Prompt for confirmation and stop the managed systemd server unit gracefully."
        )
        self.stop_button.setProperty("variant", "danger")
        self.restart_button = QPushButton("Restart Server")
        self.restart_button.setAccessibleName("Restart Minecraft server")
        self.restart_button.setAccessibleDescription(
            "Prompt for confirmation and restart the managed systemd server unit."
        )

        self.start_button.clicked.connect(lambda: self.control_requested.emit("start"))
        self.stop_button.clicked.connect(lambda: self.control_requested.emit("stop"))
        self.restart_button.clicked.connect(lambda: self.control_requested.emit("restart"))

        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.restart_button)
        buttons.addStretch()
        self.control_card.body_layout.addLayout(buttons)
        self.page_layout.addWidget(self.control_card)

        self.details_card = Card("SYSTEMD UNIT TELEMETRY")
        self.details_kv = KeyValueGrid()
        self.details_kv.add_row("unit", "Unit Name", "leoworld-26.4.service")
        self.details_kv.add_row("description", "Description")
        self.details_kv.add_row("load_state", "LoadState")
        self.details_kv.add_row("active_state", "ActiveState")
        self.details_kv.add_row("sub_state", "SubState")
        self.details_kv.add_row("unit_file", "UnitFileState")
        self.details_kv.add_row("pid", "MainPID")
        self.details_kv.add_row("started", "ActiveEnterTimestamp")
        self.details_kv.add_row("stopped", "InactiveEnterTimestamp")
        self.details_kv.add_row("exit", "Exit Status / Result")
        self.details_kv.add_row("restarts", "Service Restarts (NRestarts)")
        self.details_card.body_layout.addWidget(self.details_kv)
        self.page_layout.addWidget(self.details_card)

        self.health_badge = StatusBadge("Checking", "neutral")
        self.health_card = Card("PROCESS & RUNTIME HEALTH", accessory=self.health_badge)
        health_tiles = QGridLayout()
        health_tiles.setSpacing(10)
        self.uptime_tile = MetricTile("UPTIME", "—")
        self.mem_tile = MetricTile("MEMORY (CURRENT / PEAK)", "—")
        self.cpu_tile = MetricTile("CPU / THREADS", "—")
        self.players_tile = MetricTile("PLAYERS (LOCAL SLP)", "—")
        health_tiles.addWidget(self.uptime_tile, 0, 0)
        health_tiles.addWidget(self.mem_tile, 0, 1)
        health_tiles.addWidget(self.cpu_tile, 0, 2)
        health_tiles.addWidget(self.players_tile, 0, 3)
        self.health_card.body_layout.addLayout(health_tiles)

        self.health_kv = KeyValueGrid()
        self.health_kv.add_row("proc", "Main Process Verification")
        self.health_kv.add_row("cgroup_mem", "Cgroup Memory (Current / Peak)")
        self.health_kv.add_row("cpu_time", "Cumulative CPU Time")
        self.health_kv.add_row("players_note", "Player Query Status")
        self.health_card.body_layout.addWidget(self.health_kv)
        self.page_layout.addWidget(self.health_card)

        self.safety_card = Card("MANAGED INFRASTRUCTURE & SAFETY")
        self.auth_banner = InfoBanner("", "warning")
        self.auth_banner.hide()
        self.safety_card.body_layout.addWidget(self.auth_banner)

        self.safety_kv = KeyValueGrid()
        self.safety_kv.add_row(
            "server_dir",
            "Server Directory",
            str(DEFAULT_SERVER_DIR),
        )
        self.safety_kv.add_row(
            "versions",
            "Server Runtime",
            "Checking...",
        )
        self.safety_kv.add_row(
            "settings",
            "Configured Limits",
            "Checking...",
        )
        self.safety_kv.add_row(
            "auth_mode",
            "Player Authentication",
            "Checking server.properties...",
        )
        self.safety_kv.add_row(
            "access_summary",
            "Whitelist & Identity",
            "Checking whitelist.json and ops.json...",
        )
        self.safety_kv.add_row(
            "guarantees",
            "Process Safety",
            "Managed exclusively via systemd --user; never kills Java directly or edits configs.",
        )
        self.safety_card.body_layout.addWidget(self.safety_kv)
        self.page_layout.addWidget(self.safety_card)
        self.page_layout.addStretch()

    def update_server(self, status: ServerStatus) -> None:
        self.state_heading.setText(
            f"{status.active_state.upper()}  ·  {status.sub_state}"
        )
        self.state_badge.set_state(
            f"{status.active_state} / {status.sub_state}",
            systemd_tone(status.active_state),
        )
        self.details_kv.set_value("unit", status.unit_name)
        self.details_kv.set_value("description", status.description or "—")
        self.details_kv.set_value("load_state", status.load_state)
        self.details_kv.set_value("active_state", status.active_state)
        self.details_kv.set_value("sub_state", status.sub_state)
        self.details_kv.set_value("unit_file", status.unit_file_state)
        self.details_kv.set_value("pid", status.display_pid)
        self.details_kv.set_value("started", status.display_started)
        self.details_kv.set_value("stopped", status.display_stopped)
        self.details_kv.set_value("exit", status.display_exit_status)
        self.details_kv.set_value(
            "restarts",
            str(status.n_restarts) if status.n_restarts is not None else "—",
        )
        cur_mem = format_bytes(status.memory_current_bytes)
        peak_mem = format_bytes(status.memory_peak_bytes)
        self.health_kv.set_value("cgroup_mem", f"{cur_mem} / {peak_mem}")
        if status.cpu_time_seconds is not None:
            self.health_kv.set_value(
                "cpu_time", format_duration_seconds(status.cpu_time_seconds)
            )
        else:
            self.health_kv.set_value("cpu_time", "Unavailable")

    def update_server_health(self, health: ServerProcessHealth) -> None:
        if health.is_java and health.pid:
            self.health_badge.set_state("Java Healthy", "success")
            self.health_kv.set_value(
                "proc",
                f"Verified `{health.process_name}` (PID {health.pid}, state {health.proc_state})",
            )
        elif health.pid:
            self.health_badge.set_state("Running", "info")
            self.health_kv.set_value(
                "proc",
                f"{health.process_name or 'process'} (PID {health.pid})",
            )
        else:
            self.health_badge.set_state("Inactive", "neutral")
            self.health_kv.set_value("proc", "No active server process")

        self.uptime_tile.set_value(format_duration_seconds(health.uptime_seconds))
        if health.rss_bytes is not None:
            pct = (
                f"{health.mem_percent:.1f}% system RAM"
                if health.mem_percent is not None
                else ""
            )
            self.mem_tile.set_value(format_bytes(health.rss_bytes), pct)
        else:
            self.mem_tile.set_value("Unavailable", "")

        if health.cpu_percent is not None:
            thr = f"{health.threads} threads" if health.threads is not None else ""
            self.cpu_tile.set_value(f"{health.cpu_percent:.1f}%", thr)
        else:
            self.cpu_tile.set_value("Unavailable", "")

        if health.slp_available and health.players_online is not None:
            max_p = health.players_max if health.players_max is not None else "?"
            self.players_tile.set_value(
                f"{health.players_online} / {max_p}",
                f"v{health.slp_version}" if health.slp_version else "Verified",
            )
        else:
            self.players_tile.set_value("Unavailable", "")
        runtime_parts = []
        if health.slp_version:
            runtime_parts.append(f"Minecraft {health.slp_version}")
        if health.is_java and health.process_name:
            runtime_parts.append(f"Java `{health.process_name}`")
        self.safety_kv.set_value(
            "versions",
            " · ".join(runtime_parts) if runtime_parts else "Unavailable",
        )
        self.health_kv.set_value("players_note", health.slp_note or "Unavailable")

    def update_players(self, inv: PlayerInventory) -> None:
        parts = [
            f"{len(inv.whitelist)} whitelisted ({inv.whitelist_file_state})",
            f"{len(inv.ops)} ops",
        ]
        if inv.identity_warnings:
            parts.append(f"{len(inv.identity_warnings)} identity notice(s)")
        self.safety_kv.set_value("access_summary", " · ".join(parts))

        if inv.online_players:
            names = ", ".join(p.name for p in inv.online_players)
            self.health_kv.set_value(
                "players_note", f"{inv.state_label}: {names}"
            )
        elif inv.data_state == PlayerDataState.CACHED_OFFLINE:
            self.health_kv.set_value("players_note", "Server offline (0 live)")
        elif inv.data_source_note:
            self.health_kv.set_value("players_note", inv.data_source_note)

    def update_server_config(self, config: ServerConfigInfo) -> None:
        self.safety_kv.set_value("server_dir", config.server_dir)
        if not config.exists:
            self.safety_kv.set_value("settings", "Unavailable")
            self.safety_kv.set_value("auth_mode", "Unavailable (server.properties not found)")
            self.auth_banner.hide()
            return

        ip = config.server_ip or "0.0.0.0"
        limits = [f"Bind {ip}:{config.server_port}"]
        if config.max_players:
            limits.append(f"Max {config.max_players} players")
        if config.view_distance:
            limits.append(f"View {config.view_distance}")
        if config.simulation_distance:
            limits.append(f"Simulation {config.simulation_distance}")
        self.safety_kv.set_value("settings", " · ".join(limits))

        wl_text = (
            "whitelist enabled"
            if config.whitelist is True
            else ("whitelist disabled" if config.whitelist is False else "whitelist unknown")
        )
        if config.online_mode is False:
            self.safety_kv.set_value(
                "auth_mode",
                f"online-mode=false (Mojang/Microsoft auth disabled · {wl_text})",
            )
            self.auth_banner.set_message(OFFLINE_MODE_WARNING, "warning")
            self.auth_banner.show()
        elif config.online_mode is True:
            self.safety_kv.set_value(
                "auth_mode",
                f"online-mode=true (Mojang/Microsoft auth enabled · {wl_text})",
            )
            self.auth_banner.hide()
        else:
            self.safety_kv.set_value("auth_mode", f"Unknown ({wl_text})")
            self.auth_banner.hide()

    def set_controls_enabled(self, can_start: bool, can_stop: bool) -> None:
        self.start_button.setEnabled(can_start)
        self.stop_button.setEnabled(can_stop)
        self.restart_button.setEnabled(can_stop)

    def set_operation_feedback(self, message: str, tone: str = "info") -> None:
        self.operation_banner.set_message(
            message
            or "Idle. All lifecycle controls require confirmation and verify systemd state.",
            tone if message else "info",
        )
