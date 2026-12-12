from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center.core.remote_access import assess_remote_access
from leoworld_control_center.core.server_config import (
    OFFLINE_MODE_WARNING,
    ServerConfigInfo,
)
from leoworld_control_center.models.diagnostics import (
    NetworkStatus,
    RemoteAccessAssessment,
    RemoteAccessState,
)
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    StatusBadge,
)
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.pages.helpers import configure_readonly_table


class NetworkPage(BasePage):
    """Read-only remote access posture, Tailscale Serve, and local listener diagnostics."""

    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Network",
            "Read-only Tailscale remote access diagnostics, Serve forwarding inspection, and firewall posture.",
            parent,
        )

        self._last_network: NetworkStatus | None = None
        self._last_config: ServerConfigInfo | None = None
        self._current_endpoint = ""

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh network diagnostics")
        self.refresh_button.setAccessibleDescription(
            "Re-run read-only Tailscale, Serve, socket listener, and firewall checks."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        self.exposure_banner = InfoBanner("", "danger")
        self.exposure_banner.hide()
        self.page_layout.addWidget(self.exposure_banner)

        self.auth_banner = InfoBanner("", "warning")
        self.auth_banner.hide()
        self.page_layout.addWidget(self.auth_banner)

        self.remote_badge = StatusBadge("Checking", "neutral")
        self.remote_card = Card("REMOTE ACCESS POSTURE", accessory=self.remote_badge)

        headline_row = QHBoxLayout()
        headline_row.setContentsMargins(0, 0, 0, 0)
        headline_row.setSpacing(12)

        self.remote_headline = QLabel("Checking network and listener configuration...")
        self.remote_headline.setObjectName("metricSmall")
        self.remote_headline.setWordWrap(True)
        headline_row.addWidget(self.remote_headline, 1)

        self.copy_endpoint_button = QPushButton("Copy Tailnet Address")
        self.copy_endpoint_button.setAccessibleName("Copy private Tailnet address")
        self.copy_endpoint_button.setAccessibleDescription(
            "Copy the verified Tailscale endpoint address to the clipboard."
        )
        self.copy_endpoint_button.setEnabled(False)
        self.copy_endpoint_button.hide()
        self.copy_endpoint_button.clicked.connect(self._copy_endpoint)
        headline_row.addWidget(self.copy_endpoint_button)
        self.remote_card.body_layout.addLayout(headline_row)

        self.remote_explanation = QLabel(
            "Read-only inspection only. Tailscale Serve, Funnel, ACLs/Grants, firewalld, and server configs are never modified."
        )
        self.remote_explanation.setObjectName("muted")
        self.remote_explanation.setWordWrap(True)
        self.remote_card.body_layout.addWidget(self.remote_explanation)

        self.remote_kv = KeyValueGrid()
        self.remote_kv.add_row("endpoint", "Private Tailnet Endpoint", "Not exposed")
        self.remote_kv.add_row("peers", "Tailnet Peer Availability", "—")
        self.remote_kv.add_row("verification", "Verification Scope", "Configuration & listener inspection only")
        self.remote_kv.add_row("public", "Public Exposure (Funnel)", "Disabled (no Funnel / no public listen)")
        self.remote_kv.add_row("backup", "Backup :25565 Guard", "—")
        self.remote_card.body_layout.addWidget(self.remote_kv)
        self.page_layout.addWidget(self.remote_card)

        top_grid = QGridLayout()
        top_grid.setSpacing(16)
        top_grid.setColumnStretch(0, 1)
        top_grid.setColumnStretch(1, 1)

        self.ts_badge = StatusBadge("Checking", "neutral")
        self.ts_card = Card("TAILSCALE & SERVE FORWARDING", accessory=self.ts_badge)
        self.ts_kv = KeyValueGrid()
        self.ts_kv.add_row("installed", "Installed")
        self.ts_kv.add_row("version", "Version")
        self.ts_kv.add_row("state", "Backend State")
        self.ts_kv.add_row("online", "Control Plane Online")
        self.ts_kv.add_row("hostname", "Device Hostname")
        self.ts_kv.add_row("dns", "MagicDNS Name")
        self.ts_kv.add_row("ips", "Tailscale IPs")
        self.ts_kv.add_row("relay", "Home DERP Relay")
        self.ts_kv.add_row("serve", "Serve Forwarding")
        self.ts_card.body_layout.addWidget(self.ts_kv)

        self.serve_table = QTableWidget()
        configure_readonly_table(
            self.serve_table,
            ["Protocol", "Tailnet Port", "Backend Target", "Funnel"],
        )
        self.serve_table.setAccessibleName("Tailscale Serve forwarding rules")
        self.serve_table.setMaximumHeight(140)
        self.serve_table.hide()
        self.ts_card.body_layout.addWidget(self.serve_table)
        self.ts_card.body_layout.addStretch()

        self.mc_badge = StatusBadge("Checking", "neutral")
        self.mc_card = Card("LOCAL LISTENER & FIREWALL POSTURE", accessory=self.mc_badge)
        self.mc_kv = KeyValueGrid()
        self.mc_kv.add_row("configured", "Configured Bind (server.properties)", "127.0.0.1:25565")
        self.mc_kv.add_row("listening", "Local Listener")
        self.mc_kv.add_row("bind", "Live Bind Addresses")
        self.mc_kv.add_row("isolation", "Localhost Isolation")
        self.mc_kv.add_row("firewall", "Firewalld Active Zones")
        self.mc_kv.add_row("fw_ports", "Firewalld Open Ports")
        self.mc_kv.add_row("lan_posture", "LAN Exposure Posture")
        self.mc_kv.add_row("note", "Diagnostic Notes")
        self.mc_card.body_layout.addWidget(self.mc_kv)
        self.mc_card.body_layout.addStretch()

        top_grid.addWidget(self.ts_card, 0, 0)
        top_grid.addWidget(self.mc_card, 0, 1)
        self.page_layout.addLayout(top_grid)

        self.peers_card = Card("TAILNET DEVICES (NON-SENSITIVE SUMMARY)")
        self.peers_empty_label = QLabel(
            "No other devices are currently joined to this tailnet."
        )
        self.peers_empty_label.setObjectName("muted")
        self.peers_empty_label.hide()
        self.peers_card.body_layout.addWidget(self.peers_empty_label)

        self.peers_table = QTableWidget()
        configure_readonly_table(
            self.peers_table,
            ["Hostname", "OS", "Tailscale IPs", "Status"],
        )
        self.peers_table.setAccessibleName("Tailnet devices summary")
        self.peers_table.setMinimumHeight(180)
        self.peers_card.body_layout.addWidget(self.peers_table)
        self.page_layout.addWidget(self.peers_card, 1)

    def _copy_endpoint(self) -> None:
        if not self._current_endpoint:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._current_endpoint)
            self.copy_endpoint_button.setText("Copied")

    def update_network(
        self,
        net: NetworkStatus,
        assessment: RemoteAccessAssessment | None = None,
    ) -> None:
        self._last_network = net
        resolved = assessment or assess_remote_access(net, self._last_config)
        self._apply_assessment(net, resolved)

    def update_server_config(self, config: ServerConfigInfo) -> None:
        self._last_config = config
        if config.exists:
            cfg_ip = config.server_ip or "0.0.0.0 (empty)"
            cfg_port = config.server_port or "25565"
            self.mc_kv.set_value("configured", f"{cfg_ip}:{cfg_port}")
        else:
            self.mc_kv.set_value("configured", "server.properties unavailable")

        if config.exists and config.online_mode is False:
            self.auth_banner.set_message(OFFLINE_MODE_WARNING, "warning")
            self.auth_banner.show()
        else:
            self.auth_banner.hide()

        if self._last_network is not None:
            resolved = assess_remote_access(self._last_network, config)
            self._apply_assessment(self._last_network, resolved)

    def _apply_assessment(
        self,
        net: NetworkStatus,
        assessment: RemoteAccessAssessment,
    ) -> None:
        self.remote_badge.set_state(assessment.state_label, assessment.severity)
        self.remote_headline.setText(assessment.headline or assessment.state_label)
        self.remote_explanation.setText(assessment.explanation)

        if assessment.state in {
            RemoteAccessState.PUBLIC_EXPOSURE_DETECTED,
            RemoteAccessState.POTENTIAL_LAN_EXPOSURE,
            RemoteAccessState.UNKNOWN_INCOMPLETE,
        }:
            self.exposure_banner.set_message(
                f"{assessment.state_label}: {assessment.explanation}",
                assessment.severity,
            )
            self.exposure_banner.show()
        else:
            self.exposure_banner.hide()

        self._current_endpoint = assessment.tailnet_endpoint
        self.copy_endpoint_button.setText("Copy Tailnet Address")
        if assessment.tailnet_endpoint:
            endpoint_display = (
                "  ·  ".join(assessment.tailnet_endpoint_ips)
                or assessment.tailnet_endpoint
            )
            self.remote_kv.set_value("endpoint", endpoint_display)
            self.copy_endpoint_button.setEnabled(True)
            self.copy_endpoint_button.show()
        else:
            self.copy_endpoint_button.setEnabled(False)
            self.copy_endpoint_button.hide()
            if assessment.state == RemoteAccessState.LOCAL_ONLY:
                self.remote_kv.set_value(
                    "endpoint", "Not exposed (Serve not configured)"
                )
            else:
                self.remote_kv.set_value("endpoint", "Unavailable")

        self.remote_kv.set_value("peers", assessment.tailnet_availability or "—")
        if assessment.tailnet_endpoint:
            self.remote_kv.set_value(
                "verification",
                "Configuration & listener evidence only (not live-tested)",
            )
        elif assessment.state == RemoteAccessState.LOCAL_ONLY:
            self.remote_kv.set_value(
                "verification",
                "Local loopback verified via ss; Serve inactive",
            )
        else:
            self.remote_kv.set_value(
                "verification",
                "Read-only local inspection",
            )

        self.remote_kv.set_value("public", assessment.public_exposure_status)
        self.remote_kv.set_value("backup", assessment.backup_guard_note or "—")

        if not net.tailscale_installed:
            self.ts_badge.set_state(
                "Unavailable" if net.tailscale_check_failed else "Not Installed",
                "warning",
            )
        elif net.tailscale_running:
            self.ts_badge.set_state("Running", "success")
        else:
            self.ts_badge.set_state(net.backend_state or "Stopped", "warning")

        self.ts_kv.set_value(
            "installed",
            "Check failed"
            if net.tailscale_check_failed and not net.tailscale_installed
            else ("Yes" if net.tailscale_installed else "No"),
        )
        self.ts_kv.set_value("version", net.tailscale_version or "unavailable")
        self.ts_kv.set_value("state", net.backend_state or "unknown")
        if net.online is True:
            self.ts_kv.set_value("online", "Online")
        elif net.online is False:
            self.ts_kv.set_value("online", "Offline")
        else:
            self.ts_kv.set_value("online", "—")

        host_os = f" ({net.self_os})" if net.self_os else ""
        self.ts_kv.set_value(
            "hostname", f"{net.self_hostname}{host_os}" if net.self_hostname else "—"
        )
        self.ts_kv.set_value("dns", net.self_dns_name or "—")
        self.ts_kv.set_value(
            "ips", ", ".join(net.tailscale_ips) if net.tailscale_ips else "—"
        )
        self.ts_kv.set_value("relay", net.relay or "—")
        self.ts_kv.set_value("serve", assessment.serve_forwarding_status)

        all_eps = net.serve_status.tcp_endpoints + net.serve_status.web_endpoints
        if all_eps:
            self.serve_table.setRowCount(len(all_eps))
            for row, ep in enumerate(all_eps):
                self.serve_table.setItem(row, 0, QTableWidgetItem(ep.protocol.upper()))
                port_text = (
                    str(ep.listen_port)
                    if ep.listen_port is not None
                    else (ep.host_port or "—")
                )
                self.serve_table.setItem(row, 1, QTableWidgetItem(port_text))
                self.serve_table.setItem(
                    row,
                    2,
                    QTableWidgetItem(ep.backend_target or "Missing target"),
                )
                self.serve_table.setItem(
                    row,
                    3,
                    QTableWidgetItem("ENABLED" if ep.funnel_enabled else "Disabled"),
                )
            self.serve_table.show()
        else:
            self.serve_table.setRowCount(0)
            self.serve_table.hide()

        if net.server_listening is True:
            badge_tone = "danger" if assessment.dangerous_bind_detected else "success"
            self.mc_badge.set_state("Listening", badge_tone)
            self.mc_kv.set_value(
                "listening",
                "Active (non-loopback warning)"
                if assessment.dangerous_bind_detected
                else "Active on localhost",
            )
            self.mc_kv.set_value(
                "bind",
                ", ".join(net.server_bind_addresses) or "127.0.0.1:25565",
            )
        elif net.server_listening is False:
            self.mc_badge.set_state("Not Listening", "neutral")
            self.mc_kv.set_value(
                "listening",
                f"No active socket on port {net.server_port or 25565}",
            )
            self.mc_kv.set_value("bind", "—")
        else:
            self.mc_badge.set_state("Unavailable", "warning")
            self.mc_kv.set_value("listening", "Unable to inspect sockets")
            self.mc_kv.set_value("bind", "—")

        if assessment.is_localhost_only is True:
            self.mc_kv.set_value("isolation", "Yes (127.0.0.1 loopback only)")
        elif assessment.is_localhost_only is False:
            self.mc_kv.set_value(
                "isolation",
                "No (" + (", ".join(assessment.dangerous_bind_addresses) or "non-loopback") + ")",
            )
        else:
            self.mc_kv.set_value("isolation", "Unknown")

        fw_text = (
            net.firewall_zone_summary
            if net.firewall_zone_summary and net.firewall_zone_summary != "Unavailable"
            else net.firewall_state
        )
        self.mc_kv.set_value("firewall", fw_text or "Unavailable")
        self.mc_kv.set_value(
            "fw_ports",
            ", ".join(net.firewall_open_ports) if net.firewall_open_ports else "—",
        )
        self.mc_kv.set_value("lan_posture", assessment.firewall_posture or "—")
        self.mc_kv.set_value(
            "note",
            " · ".join(assessment.diagnostic_notes)
            if assessment.diagnostic_notes
            else "No issues reported",
        )

        self.peers_table.setRowCount(len(net.peers))
        if not net.peers:
            self.peers_empty_label.show()
            self.peers_table.hide()
        else:
            self.peers_empty_label.hide()
            self.peers_table.show()
            for row, peer in enumerate(net.peers):
                self.peers_table.setItem(row, 0, QTableWidgetItem(peer.hostname))
                self.peers_table.setItem(row, 1, QTableWidgetItem(peer.os_name))
                self.peers_table.setItem(
                    row,
                    2,
                    QTableWidgetItem(", ".join(peer.tailscale_ips) or "—"),
                )
                self.peers_table.setItem(
                    row,
                    3,
                    QTableWidgetItem("Online" if peer.online else "Offline"),
                )
