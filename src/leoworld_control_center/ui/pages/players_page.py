from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center.core.server_config import (
    OFFLINE_MODE_WARNING,
    ServerConfigInfo,
)
from leoworld_control_center.models.players import (
    PlayerDataState,
    PlayerInventory,
)
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    MetricTile,
    StatusBadge,
)
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.pages.helpers import configure_readonly_table


class PlayersPage(BasePage):
    """Read-only online player, whitelist, operator, and offline-UUID visibility."""

    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Players",
            "Read-only player visibility, whitelist/operator inventory, and offline-mode identity diagnostics.",
            parent,
        )

        self._last_config: ServerConfigInfo | None = None

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh player and access inventory")
        self.refresh_button.setAccessibleDescription(
            "Re-run read-only inspection of online players, whitelist, operators, and usercache."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        notice = InfoBanner(
            "Read-only visibility only: whitelist.json, ops.json, usercache.json, server.properties, "
            "and authentication files are never modified. offline-utils-auth.json is never inspected.",
            "info",
        )
        self.page_layout.addWidget(notice)

        self.auth_banner = InfoBanner("", "warning")
        self.auth_banner.hide()
        self.page_layout.addWidget(self.auth_banner)

        self.identity_banner = InfoBanner("", "warning")
        self.identity_banner.hide()
        self.page_layout.addWidget(self.identity_banner)

        metrics_row = QGridLayout()
        metrics_row.setSpacing(12)
        self.online_tile = MetricTile("ONLINE PLAYERS", "—", "Checking status")
        self.whitelist_tile = MetricTile("WHITELIST", "—", "Checking server.properties")
        self.ops_tile = MetricTile("OPERATORS", "—", "ops.json")
        self.cache_tile = MetricTile("CACHED PROFILES", "—", "usercache.json (cached)")
        metrics_row.addWidget(self.online_tile, 0, 0)
        metrics_row.addWidget(self.whitelist_tile, 0, 1)
        metrics_row.addWidget(self.ops_tile, 0, 2)
        metrics_row.addWidget(self.cache_tile, 0, 3)
        self.page_layout.addLayout(metrics_row)

        self.online_badge = StatusBadge("Checking", "neutral")
        self.online_card = Card("ONLINE PLAYERS", accessory=self.online_badge)
        self.online_status_label = QLabel("Checking live player status...")
        self.online_status_label.setObjectName("muted")
        self.online_status_label.setWordWrap(True)
        self.online_card.body_layout.addWidget(self.online_status_label)

        self.online_table = QTableWidget()
        configure_readonly_table(
            self.online_table,
            ["Username", "UUID", "Source", "Freshness"],
        )
        self.online_table.setAccessibleName("Online players table")
        self.online_table.setMinimumHeight(130)
        self.online_table.hide()
        self.online_card.body_layout.addWidget(self.online_table)

        self.journal_evidence_label = QLabel("")
        self.journal_evidence_label.setObjectName("muted")
        self.journal_evidence_label.setWordWrap(True)
        self.journal_evidence_label.hide()
        self.online_card.body_layout.addWidget(self.journal_evidence_label)
        self.page_layout.addWidget(self.online_card)

        self.policy_badge = StatusBadge("Checking", "neutral")
        self.policy_card = Card(
            "ACCESS POLICY & IDENTITY DIAGNOSTICS", accessory=self.policy_badge
        )
        self.policy_kv = KeyValueGrid()
        self.policy_kv.add_row("owner", "Owner-Confirmed Identity", "Checking...")
        self.policy_kv.add_row("owner_wl", "Owner UUID in Whitelist", "Checking...")
        self.policy_kv.add_row("owner_ops", "Owner UUID in Operators", "Checking...")
        self.policy_kv.add_row("auth", "Authentication Mode (online-mode)", "Checking...")
        self.policy_kv.add_row("whitelist_cfg", "Whitelist Enforcement", "Checking...")
        self.policy_kv.add_row("visibility", "Player Visibility (hide-online-players)", "Checking...")
        self.policy_kv.add_row("banned", "Banned Players (banned-players.json)", "—")
        self.policy_kv.add_row("notes", "Diagnostics", "—")
        self.policy_card.body_layout.addWidget(self.policy_kv)

        self.warnings_table = QTableWidget()
        configure_readonly_table(
            self.warnings_table,
            ["Finding", "Severity", "Identities", "Details"],
        )
        self.warnings_table.setAccessibleName("Identity and access warnings table")
        self.warnings_table.setMinimumHeight(140)
        self.warnings_table.hide()
        self.policy_card.body_layout.addWidget(self.warnings_table)
        self.page_layout.addWidget(self.policy_card)

        lists_grid = QGridLayout()
        lists_grid.setSpacing(16)
        lists_grid.setColumnStretch(0, 1)
        lists_grid.setColumnStretch(1, 1)

        self.wl_badge = StatusBadge("Checking", "neutral")
        self.wl_card = Card("WHITELIST (whitelist.json)", accessory=self.wl_badge)
        self.wl_empty_label = QLabel("No whitelist entries.")
        self.wl_empty_label.setObjectName("muted")
        self.wl_empty_label.setWordWrap(True)
        self.wl_card.body_layout.addWidget(self.wl_empty_label)
        self.whitelist_table = QTableWidget()
        configure_readonly_table(
            self.whitelist_table,
            ["Username", "Stored UUID", "Offline UUIDv3 Check"],
        )
        self.whitelist_table.setAccessibleName("Whitelist entries table")
        self.whitelist_table.setMinimumHeight(160)
        self.wl_card.body_layout.addWidget(self.whitelist_table)

        self.ops_badge = StatusBadge("Checking", "neutral")
        self.ops_card = Card("OPERATORS (ops.json)", accessory=self.ops_badge)
        self.ops_empty_label = QLabel("No server operators configured.")
        self.ops_empty_label.setObjectName("muted")
        self.ops_empty_label.setWordWrap(True)
        self.ops_card.body_layout.addWidget(self.ops_empty_label)
        self.ops_table = QTableWidget()
        configure_readonly_table(
            self.ops_table,
            ["Username", "Level", "Bypass Limit", "Stored UUID"],
        )
        self.ops_table.setAccessibleName("Operators table")
        self.ops_table.setMinimumHeight(160)
        self.ops_card.body_layout.addWidget(self.ops_table)

        lists_grid.addWidget(self.wl_card, 0, 0)
        lists_grid.addWidget(self.ops_card, 0, 1)
        self.page_layout.addLayout(lists_grid)

        self.cache_badge = StatusBadge("Cached", "neutral")
        self.cache_card = Card(
            "RECENTLY SEEN PLAYERS (CACHED: usercache.json)",
            accessory=self.cache_badge,
        )
        self.cache_empty_label = QLabel("No cached player records found.")
        self.cache_empty_label.setObjectName("muted")
        self.cache_empty_label.setWordWrap(True)
        self.cache_card.body_layout.addWidget(self.cache_empty_label)
        self.cache_table = QTableWidget()
        configure_readonly_table(
            self.cache_table,
            ["Username", "Cached UUID", "Expires On", "Offline UUIDv3 Check"],
        )
        self.cache_table.setAccessibleName("Cached player profiles table")
        self.cache_table.setMinimumHeight(160)
        self.cache_card.body_layout.addWidget(self.cache_table)
        self.page_layout.addWidget(self.cache_card, 1)

    def update_server_config(self, config: ServerConfigInfo) -> None:
        self._last_config = config
        if config.exists and config.online_mode is False:
            self.auth_banner.set_message(OFFLINE_MODE_WARNING, "warning")
            self.auth_banner.show()
            self.policy_kv.set_value(
                "auth",
                "Disabled (online-mode=false — unauthenticated usernames)",
            )
        elif config.exists and config.online_mode is True:
            self.auth_banner.hide()
            self.policy_kv.set_value("auth", "Enabled (online-mode=true)")
        else:
            self.auth_banner.hide()
            self.policy_kv.set_value("auth", "Unavailable")

        if config.exists:
            wl = (
                "Enabled"
                if config.whitelist is True
                else ("Disabled" if config.whitelist is False else "Unknown")
            )
            enf = (
                "enforce-whitelist=true"
                if config.enforce_whitelist is True
                else (
                    "enforce-whitelist=false"
                    if config.enforce_whitelist is False
                    else "enforce unknown"
                )
            )
            self.policy_kv.set_value("whitelist_cfg", f"{wl} ({enf})")
            if config.hide_online_players is True:
                self.policy_kv.set_value(
                    "visibility", "Hidden in SLP (hide-online-players=true)"
                )
            elif config.hide_online_players is False:
                self.policy_kv.set_value(
                    "visibility", "Visible in SLP (hide-online-players=false)"
                )
            else:
                self.policy_kv.set_value("visibility", "Default")
        else:
            self.policy_kv.set_value("whitelist_cfg", "Unavailable")
            self.policy_kv.set_value("visibility", "Unavailable")

    def update_players(self, inv: PlayerInventory) -> None:
        tone_map = {
            PlayerDataState.LIVE_VERIFIED: "success",
            PlayerDataState.LIVE_PARTIAL: "info",
            PlayerDataState.CACHED_OFFLINE: "neutral",
            PlayerDataState.UNAVAILABLE: "warning",
        }
        badge_tone = tone_map.get(inv.data_state, "neutral")
        self.online_badge.set_state(inv.state_label, badge_tone)
        self.online_status_label.setText(inv.data_source_note or inv.state_label)

        max_str = str(inv.max_players) if inv.max_players is not None else "?"
        if inv.data_state == PlayerDataState.CACHED_OFFLINE:
            self.online_tile.set_value("0 (Offline)", "Server stopped")
        elif inv.online_count is not None:
            self.online_tile.set_value(
                f"{inv.online_count} / {max_str}", inv.state_label
            )
        else:
            self.online_tile.set_value("Unavailable", inv.state_label)

        if self._last_config and self._last_config.exists:
            wl_state = (
                "Enabled"
                if self._last_config.whitelist is True
                else (
                    "Disabled"
                    if self._last_config.whitelist is False
                    else "Unknown"
                )
            )
            enf = (
                "enforce on"
                if self._last_config.enforce_whitelist is True
                else "enforce off"
            )
            self.whitelist_tile.set_value(
                wl_state, f"{len(inv.whitelist)} listed · {enf}"
            )
        else:
            self.whitelist_tile.set_value(
                f"{len(inv.whitelist)} entries", "whitelist.json"
            )

        self.ops_tile.set_value(
            str(len(inv.ops)), f"ops.json ({inv.ops_file_state})"
        )
        self.cache_tile.set_value(
            str(len(inv.usercache)),
            f"usercache.json (cached · {inv.usercache_file_state})",
        )

        if inv.online_players:
            self.online_table.setRowCount(len(inv.online_players))
            for row, player in enumerate(inv.online_players):
                self.online_table.setItem(row, 0, QTableWidgetItem(player.name))
                self.online_table.setItem(
                    row, 1, QTableWidgetItem(player.uuid or "—")
                )
                self.online_table.setItem(
                    row, 2, QTableWidgetItem(player.source or "—")
                )
                self.online_table.setItem(
                    row, 3, QTableWidgetItem(player.state_label)
                )
            self.online_table.show()
        else:
            self.online_table.setRowCount(0)
            self.online_table.hide()

        if inv.journal_sessions:
            names = ", ".join(s.name for s in inv.journal_sessions)
            self.journal_evidence_label.setText(
                f"Recent journal session evidence (unverified, not live-confirmed): {names}"
            )
            self.journal_evidence_label.show()
        else:
            self.journal_evidence_label.hide()

        owner = inv.owner_identity
        if owner is not None:
            self.policy_kv.set_value(
                "owner",
                f"{owner.confirmed_username} (exact case · offline UUIDv3: {owner.expected_offline_uuid})",
            )
            if owner.whitelist_uuid_present:
                self.policy_kv.set_value("owner_wl", "Present (exact UUID match)")
            elif owner.conflicting_whitelist_variants:
                variants = ", ".join(owner.conflicting_whitelist_variants)
                self.policy_kv.set_value(
                    "owner_wl",
                    f"NOT present — only separate identity '{variants}' is listed (whitelist enforcement may block owner)",
                )
            elif owner.whitelist_name_present:
                self.policy_kv.set_value(
                    "owner_wl",
                    "Exact name present, but stored UUID differs from expected offline UUIDv3",
                )
            else:
                self.policy_kv.set_value("owner_wl", "Not present in whitelist.json")

            if owner.ops_uuid_present:
                lvl = f"level {owner.ops_level}" if owner.ops_level is not None else "present"
                self.policy_kv.set_value("owner_ops", f"Present ({lvl})")
            elif owner.conflicting_ops_variants:
                variants = ", ".join(owner.conflicting_ops_variants)
                self.policy_kv.set_value(
                    "owner_ops",
                    f"Not present (different-case '{variants}' in ops.json)",
                )
            else:
                self.policy_kv.set_value("owner_ops", "Not present in ops.json")
        else:
            self.policy_kv.set_value("owner", "Not configured in application settings")
            self.policy_kv.set_value("owner_wl", "—")
            self.policy_kv.set_value("owner_ops", "—")

        self.policy_kv.set_value(
            "banned",
            f"{len(inv.banned_players)} entry/entries ({inv.banned_file_state})",
        )
        self.policy_kv.set_value(
            "notes",
            inv.error or (
                f"{len(inv.identity_warnings)} identity/access warning(s)"
                if inv.identity_warnings
                else "No file errors or UUID mismatches detected"
            ),
        )

        if inv.identity_warnings:
            has_warning = any(
                w.severity == "warning" for w in inv.identity_warnings
            )
            banner_tone = "warning" if has_warning else "info"
            self.policy_badge.set_state(
                f"{len(inv.identity_warnings)} Notice(s)", banner_tone
            )
            self.identity_banner.set_message(
                " · ".join(w.title for w in inv.identity_warnings),
                banner_tone,
            )
            self.identity_banner.show()

            self.warnings_table.setRowCount(len(inv.identity_warnings))
            for row, w in enumerate(inv.identity_warnings):
                self.warnings_table.setItem(row, 0, QTableWidgetItem(w.title))
                self.warnings_table.setItem(
                    row, 1, QTableWidgetItem(w.severity.upper())
                )
                self.warnings_table.setItem(
                    row,
                    2,
                    QTableWidgetItem(", ".join(w.identities) or "Policy"),
                )
                self.warnings_table.setItem(row, 3, QTableWidgetItem(w.detail))
            self.warnings_table.show()
        else:
            self.policy_badge.set_state("Clean", "success")
            self.identity_banner.hide()
            self.warnings_table.setRowCount(0)
            self.warnings_table.hide()

        online_mode = (
            self._last_config.online_mode
            if (self._last_config and self._last_config.exists)
            else None
        )

        self.wl_badge.set_state(
            f"{len(inv.whitelist)} Listed",
            "neutral" if inv.whitelist_file_state == "loaded" else "warning",
        )
        if inv.whitelist:
            self.wl_empty_label.hide()
            self.whitelist_table.show()
            self.whitelist_table.setRowCount(len(inv.whitelist))
            for row, entry in enumerate(inv.whitelist):
                self.whitelist_table.setItem(row, 0, QTableWidgetItem(entry.name))
                self.whitelist_table.setItem(row, 1, QTableWidgetItem(entry.uuid))
                if online_mode is True:
                    check_text = "N/A (online-mode=true)"
                elif entry.uuid_matches_offline is True:
                    check_text = "Matches offline UUIDv3"
                elif entry.uuid_matches_offline is False:
                    check_text = f"Differs (offline UUIDv3: {entry.expected_offline_uuid})"
                else:
                    check_text = "—"
                self.whitelist_table.setItem(row, 2, QTableWidgetItem(check_text))
        else:
            self.whitelist_table.setRowCount(0)
            self.whitelist_table.hide()
            self.wl_empty_label.setText(
                "No whitelist entries."
                if inv.whitelist_file_state == "loaded"
                else f"whitelist.json is {inv.whitelist_file_state}."
            )
            self.wl_empty_label.show()

        self.ops_badge.set_state(
            f"{len(inv.ops)} Ops",
            "neutral" if inv.ops_file_state == "loaded" else "warning",
        )
        if inv.ops:
            self.ops_empty_label.hide()
            self.ops_table.show()
            self.ops_table.setRowCount(len(inv.ops))
            for row, op in enumerate(inv.ops):
                self.ops_table.setItem(row, 0, QTableWidgetItem(op.name))
                self.ops_table.setItem(
                    row,
                    1,
                    QTableWidgetItem(str(op.level) if op.level is not None else "—"),
                )
                self.ops_table.setItem(
                    row,
                    2,
                    QTableWidgetItem("Yes" if op.bypasses_player_limit else "No"),
                )
                self.ops_table.setItem(row, 3, QTableWidgetItem(op.uuid))
        else:
            self.ops_table.setRowCount(0)
            self.ops_table.hide()
            self.ops_empty_label.setText(
                "No server operators configured."
                if inv.ops_file_state == "loaded"
                else f"ops.json is {inv.ops_file_state}."
            )
            self.ops_empty_label.show()

        self.cache_badge.set_state(
            f"Cached · {len(inv.usercache)}",
            "neutral" if inv.usercache_file_state == "loaded" else "warning",
        )
        if inv.usercache:
            self.cache_empty_label.hide()
            self.cache_table.show()
            self.cache_table.setRowCount(len(inv.usercache))
            for row, cached in enumerate(inv.usercache):
                self.cache_table.setItem(row, 0, QTableWidgetItem(cached.name))
                self.cache_table.setItem(row, 1, QTableWidgetItem(cached.uuid))
                self.cache_table.setItem(
                    row, 2, QTableWidgetItem(cached.expires_on or "—")
                )
                if online_mode is True:
                    match_text = "N/A (online-mode=true)"
                elif cached.uuid_matches_offline is True:
                    match_text = "Matches offline UUIDv3"
                elif cached.uuid_matches_offline is False:
                    match_text = "Differs from offline UUIDv3"
                else:
                    match_text = "—"
                self.cache_table.setItem(row, 3, QTableWidgetItem(match_text))
        else:
            self.cache_table.setRowCount(0)
            self.cache_table.hide()
            self.cache_empty_label.setText(
                "No cached player records found."
                if inv.usercache_file_state == "loaded"
                else f"usercache.json is {inv.usercache_file_state}."
            )
            self.cache_empty_label.show()
