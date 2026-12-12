from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupInventory,
    BackupServiceStatus,
    BackupTimerStatus,
    BackupVerificationResult,
    BackupVerificationState,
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


def verification_label_and_tone(
    state: BackupVerificationState,
) -> tuple[str, str]:
    return {
        BackupVerificationState.VERIFIED_STRUCTURE: ("Verified Structure", "success"),
        BackupVerificationState.INCOMPLETE: ("Incomplete", "warning"),
        BackupVerificationState.UNREADABLE: ("Unreadable", "danger"),
        BackupVerificationState.UNKNOWN: ("Unknown", "neutral"),
    }.get(state, ("Unknown", "neutral"))


class BackupsPage(BasePage):
    """Read-only status, inventory, and structural verification for LeoWorld backups."""

    refresh_requested = Signal()
    verify_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Backups",
            "Read-only status, snapshot inventory, and structural integrity checks for existing backup units.",
            parent,
        )

        self._entries: tuple[BackupEntry, ...] = ()
        self._verifications: dict[str, BackupVerificationResult] = {}

        self.verify_button = QPushButton("Verify Snapshots")
        self.verify_button.setAccessibleName("Verify backup snapshots")
        self.verify_button.setAccessibleDescription(
            "Run read-only structural checks on discovered backup snapshots."
        )
        self.verify_button.clicked.connect(self.verify_requested.emit)
        self.header.add_action(self.verify_button)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh backup status and inventory")
        self.refresh_button.setAccessibleDescription(
            "Reload backup timer, backup service, and snapshot directory inventory."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        notice = InfoBanner(
            "Read-only inspection: uses existing `leoworld-backup.timer` and `leoworld-backup.service`. "
            "Retention (7 daily, 4 weekly) is never modified, no backups are triggered or deleted, and "
            "verified structure does not guarantee live world bootability.",
            "info",
        )
        self.page_layout.addWidget(notice)

        top_grid = QGridLayout()
        top_grid.setSpacing(16)
        top_grid.setColumnStretch(0, 1)
        top_grid.setColumnStretch(1, 1)

        self.timer_badge = StatusBadge("Checking", "neutral")
        self.timer_card = Card("BACKUP TIMER", accessory=self.timer_badge)
        self.timer_kv = KeyValueGrid()
        self.timer_kv.add_row("unit", "Unit", "leoworld-backup.timer")
        self.timer_kv.add_row("state", "Active / SubState")
        self.timer_kv.add_row("next", "Next Execution")
        self.timer_kv.add_row("last_trigger", "Last Trigger")
        self.timer_kv.add_row("schedule", "Configured Schedule", "Daily around 04:00 (retention: 7 daily, 4 weekly)")
        self.timer_card.body_layout.addWidget(self.timer_kv)

        self.service_badge = StatusBadge("Checking", "neutral")
        self.service_card = Card("BACKUP SERVICE", accessory=self.service_badge)
        self.service_kv = KeyValueGrid()
        self.service_kv.add_row("unit", "Unit", "leoworld-backup.service")
        self.service_kv.add_row("state", "Active / SubState")
        self.service_kv.add_row("last_run", "Last Execution")
        self.service_kv.add_row("result", "Last Result / Exit")
        self.service_kv.add_row("script", "Backup Script")
        self.service_card.body_layout.addWidget(self.service_kv)

        top_grid.addWidget(self.timer_card, 0, 0)
        top_grid.addWidget(self.service_card, 0, 1)
        self.page_layout.addLayout(top_grid)

        metrics_row = QGridLayout()
        metrics_row.setSpacing(12)
        self.count_tile = MetricTile("BACKUPS FOUND", "—", "Daily, weekly, and manual")
        self.used_tile = MetricTile("BACKUP FOOTPRINT", "—", "Total size in backup directory")
        self.avail_tile = MetricTile("DISK AVAILABLE", "—", "Free space on backup filesystem")
        self.trend_tile = MetricTile("STORAGE TREND", "—", "Average & latest delta")
        metrics_row.addWidget(self.count_tile, 0, 0)
        metrics_row.addWidget(self.used_tile, 0, 1)
        metrics_row.addWidget(self.avail_tile, 0, 2)
        metrics_row.addWidget(self.trend_tile, 0, 3)
        self.page_layout.addLayout(metrics_row)

        self.health_badge = StatusBadge("Checking", "neutral")
        self.health_card = Card("BACKUP HEALTH & RETENTION", accessory=self.health_badge)
        self.health_banner = InfoBanner("Inspecting backup health and trends...", "info")
        self.health_card.body_layout.addWidget(self.health_banner)
        self.health_kv = KeyValueGrid()
        self.health_kv.add_row("counts", "Retention Breakdown", "—")
        self.health_kv.add_row("range", "Snapshot Span (Oldest → Newest)", "—")
        self.health_kv.add_row("sizes", "Latest / Average Snapshot Size", "—")
        self.health_card.body_layout.addWidget(self.health_kv)
        self.page_layout.addWidget(self.health_card)

        self.inventory_card = Card("BACKUP INVENTORY")
        self.root_label = QLabel("Backup directory: —")
        self.root_label.setObjectName("muted")
        self.root_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.inventory_card.body_layout.addWidget(self.root_label)

        self.table = QTableWidget()
        configure_readonly_table(
            self.table,
            [
                "Backup Name",
                "Category",
                "Timestamp",
                "Size",
                "Structure Verification",
                "Notes",
            ],
        )
        self.table.setAccessibleName("Backup inventory table")
        self.table.setAccessibleDescription(
            "Read-only list of discovered backup snapshots; select a row to view structural checks."
        )
        self.table.setMinimumHeight(210)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.inventory_card.body_layout.addWidget(self.table)
        self.page_layout.addWidget(self.inventory_card)

        self.verify_badge = StatusBadge("Select Snapshot", "neutral")
        self.verify_card = Card(
            "SNAPSHOT STRUCTURAL VERIFICATION (READ-ONLY)",
            accessory=self.verify_badge,
        )
        self.verify_kv = KeyValueGrid()
        self.verify_kv.add_row("snapshot", "Selected Snapshot", "Select a snapshot above")
        self.verify_kv.add_row("layout", "Detected Layout", "—")
        self.verify_kv.add_row("level", "world/level.dat", "—")
        self.verify_kv.add_row("region", "world/region/", "—")
        self.verify_kv.add_row("props", "server.properties", "—")
        self.verify_kv.add_row("lists", "whitelist.json / ops.json", "—")
        self.verify_kv.add_row("auth", "offline-utils-auth.json (metadata-only)", "—")
        self.verify_kv.add_row("scope", "Verification Scope", "Structural inspection only; does not guarantee full restorability.")
        self.verify_card.body_layout.addWidget(self.verify_kv)
        self.page_layout.addWidget(self.verify_card)

        self.runs_card = Card("BACKUP SERVICE HISTORY (READ-ONLY JOURNAL)")
        self.runs_table = QTableWidget()
        configure_readonly_table(
            self.runs_table,
            ["Timestamp", "Status", "Reported Size", "Summary"],
        )
        self.runs_table.setAccessibleName("Backup service history table")
        self.runs_table.setAccessibleDescription(
            "Read-only history of recent automated backup service executions from systemd journal."
        )
        self.runs_table.setMinimumHeight(170)
        self.runs_card.body_layout.addWidget(self.runs_table)
        self.page_layout.addWidget(self.runs_card)

    def update_timer(self, timer: BackupTimerStatus) -> None:
        self.timer_badge.set_state(
            timer.active_state.upper(),
            systemd_tone(timer.active_state),
        )
        self.timer_kv.set_value("unit", timer.unit_name)
        self.timer_kv.set_value(
            "state", f"{timer.active_state} / {timer.sub_state}"
        )
        self.timer_kv.set_value("next", timer.next_elapse or "—")
        self.timer_kv.set_value("last_trigger", timer.last_trigger or "—")

    def update_service(self, service: BackupServiceStatus) -> None:
        self.service_badge.set_state(
            f"{service.active_state} / {service.sub_state}",
            systemd_tone(service.active_state),
        )
        self.service_kv.set_value("unit", service.unit_name)
        self.service_kv.set_value(
            "state", f"{service.active_state} / {service.sub_state}"
        )
        self.service_kv.set_value("last_run", service.last_execution)
        if service.exec_main_status or service.result:
            res_text = f"exit {service.exec_main_status or '—'} ({service.result or 'unknown'})"
        else:
            res_text = "—"
        self.service_kv.set_value("result", res_text)

    def update_inventory(self, inventory: BackupInventory) -> None:
        self._entries = inventory.entries
        valid_paths = {e.path for e in inventory.entries}
        self._verifications = {
            k: v for k, v in self._verifications.items() if k in valid_paths
        }
        script_state = "Present" if inventory.script_exists else "Missing"
        self.service_kv.set_value(
            "script", f"{inventory.script_path} ({script_state})"
        )
        self.root_label.setText(f"Backup directory: {inventory.backup_root}")

        self.count_tile.set_value(
            str(len(inventory.entries)) if inventory.root_exists else "Unavailable"
        )
        self.used_tile.set_value(format_bytes(inventory.total_size_bytes))
        self.avail_tile.set_value(format_bytes(inventory.available_bytes))

        self._render_entries_table()

        if inventory.health is not None:
            h = inventory.health
            tone_map = {
                "Healthy": "success",
                "Warning": "warning",
                "Attention Needed": "danger",
            }
            tone = tone_map.get(h.health_state, "neutral")
            self.health_badge.set_state(h.health_state, tone)
            self.health_banner.set_message(h.summary_text, tone if tone != "neutral" else "info")
            self.health_kv.set_value(
                "counts",
                f"{h.daily_count} daily (max 7) · {h.weekly_count} weekly (max 4) · {h.manual_count} manual",
            )
            self.health_kv.set_value(
                "range",
                f"{h.oldest_timestamp}  →  {h.newest_timestamp}",
            )
            self.health_kv.set_value(
                "sizes",
                f"Latest {format_bytes(h.latest_size_bytes)} · Avg {format_bytes(h.average_size_bytes)}",
            )
            self.trend_tile.set_value(
                format_bytes(h.average_size_bytes),
                h.size_trend_text,
            )
        else:
            self.health_badge.set_state("Unavailable", "neutral")
            self.health_banner.set_message(
                inventory.error or "Backup inventory is unavailable.",
                "warning",
            )
            self.health_kv.set_value("counts", "—")
            self.health_kv.set_value("range", "—")
            self.health_kv.set_value("sizes", "—")
            self.trend_tile.set_value("—", "Unavailable")

        self.runs_table.setRowCount(len(inventory.recent_runs))
        for row, run in enumerate(inventory.recent_runs):
            self.runs_table.setItem(row, 0, QTableWidgetItem(run.timestamp))
            self.runs_table.setItem(row, 1, QTableWidgetItem(run.status))
            self.runs_table.setItem(row, 2, QTableWidgetItem(run.reported_size or "—"))
            self.runs_table.setItem(row, 3, QTableWidgetItem(run.summary))

    def update_verifications(
        self, verifications: dict[str, BackupVerificationResult]
    ) -> None:
        self._verifications = dict(verifications)
        self._render_entries_table()

    def _render_entries_table(self) -> None:
        current_row = self.table.currentRow()
        self.table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            self.table.setItem(row, 0, QTableWidgetItem(entry.name))
            self.table.setItem(row, 1, QTableWidgetItem(entry.category))
            self.table.setItem(row, 2, QTableWidgetItem(entry.timestamp_display))
            self.table.setItem(row, 3, QTableWidgetItem(format_bytes(entry.size_bytes)))

            ver = self._verifications.get(entry.path)
            if ver is not None:
                v_label, _tone = verification_label_and_tone(ver.state)
                notes = ver.summary
            else:
                v_label = "level.dat present" if entry.has_world_level else "Not verified"
                notes = "Click Verify Snapshots to inspect full structure"
            self.table.setItem(row, 4, QTableWidgetItem(v_label))
            self.table.setItem(row, 5, QTableWidgetItem(notes))

        if self._entries:
            target_row = current_row if 0 <= current_row < len(self._entries) else 0
            self.table.selectRow(target_row)
            self._show_verification(self._entries[target_row])
        else:
            self._show_verification(None)

    def _on_selection_changed(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            self._show_verification(self._entries[row])
        else:
            self._show_verification(None)

    def _show_verification(self, entry: BackupEntry | None) -> None:
        if entry is None:
            self.verify_badge.set_state("None", "neutral")
            self.verify_kv.set_value("snapshot", "No snapshot selected")
            for k in ("layout", "level", "region", "props", "lists", "auth"):
                self.verify_kv.set_value(k, "—")
            return

        ver = self._verifications.get(entry.path)
        if ver is None:
            self.verify_badge.set_state("Not Verified", "neutral")
            self.verify_kv.set_value("snapshot", entry.name)
            self.verify_kv.set_value("layout", "Pending structural inspection")
            self.verify_kv.set_value(
                "level",
                "level.dat detected" if entry.has_world_level else "Not yet checked",
            )
            for k in ("region", "props", "lists", "auth"):
                self.verify_kv.set_value(k, "Pending")
            return

        v_label, v_tone = verification_label_and_tone(ver.state)
        self.verify_badge.set_state(v_label, v_tone)
        self.verify_kv.set_value("snapshot", f"{entry.name} ({format_bytes(entry.size_bytes)})")
        self.verify_kv.set_value("layout", ver.layout_type)
        self.verify_kv.set_value("level", ver.level_dat_status)
        self.verify_kv.set_value("region", ver.region_status)
        self.verify_kv.set_value("props", ver.server_properties_status)
        self.verify_kv.set_value(
            "lists",
            f"whitelist: {ver.whitelist_status} · ops: {ver.ops_status}",
        )
        self.verify_kv.set_value("auth", ver.auth_metadata_status)
