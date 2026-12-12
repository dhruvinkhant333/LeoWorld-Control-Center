from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from leoworld_control_center import __version__
from leoworld_control_center.core.backup_verify import assess_restore_preflight
from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.models.backup_status import (
    BackupEntry,
    BackupInventory,
    BackupVerificationResult,
)
from leoworld_control_center.models.diagnostics import NetworkStatus
from leoworld_control_center.models.server_status import ServerStatus
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    StatusBadge,
)
from leoworld_control_center.ui.pages.backups_page import verification_label_and_tone
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.pages.helpers import configure_readonly_table

_UNSET = object()


class RestorePage(BasePage):
    """Read-only backup metadata, restore preflight checklist, and manual recovery steps."""

    refresh_requested = Signal()

    def __init__(self, target_dir: Path | None = None, parent=None):
        super().__init__(
            "Restore",
            "Read-only snapshot inspection, recovery preflight checklist, and manual restore guidance.",
            parent,
        )

        self._target_dir = Path(target_dir) if target_dir is not None else None
        self._entries: tuple[BackupEntry, ...] = ()
        self._verifications: dict[str, BackupVerificationResult] = {}
        self._server_status: ServerStatus | None = None
        self._network_status: NetworkStatus | None = None
        self._available_bytes: int | None = None
        self._dest_available_bytes: int | None = None

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh restore snapshots")
        self.refresh_button.setAccessibleDescription(
            "Reload backup inventory and re-evaluate restore preflight checks."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        self.warning_banner = InfoBanner(
            f"Automated restore execution is disabled in LeoWorld Control Center v{__version__}. "
            "This page is strictly read-only: existing world and server files are never overwritten or deleted.",
            "warning",
        )
        self.page_layout.addWidget(self.warning_banner)

        list_card = Card(
            "AVAILABLE BACKUPS (READ-ONLY)",
            accessory=StatusBadge("Preview Only", "warning"),
        )
        self.table = QTableWidget()
        configure_readonly_table(
            self.table,
            ["Backup Name", "Category", "Timestamp", "Size", "Structure Check"],
        )
        self.table.setAccessibleName("Restore snapshot list")
        self.table.setAccessibleDescription(
            "Read-only list of backup snapshots available for restore preflight inspection."
        )
        self.table.setMinimumHeight(180)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        list_card.body_layout.addWidget(self.table)
        self.page_layout.addWidget(list_card)

        self.detail_card = Card("SELECTED BACKUP METADATA")
        self.detail_kv = KeyValueGrid()
        self.detail_kv.add_row("name", "Backup Name", "Select a backup above")
        self.detail_kv.add_row("category", "Category")
        self.detail_kv.add_row("timestamp", "Timestamp")
        self.detail_kv.add_row("size", "Estimated Size")
        self.detail_kv.add_row("path", "Location")
        self.detail_kv.add_row("world", "Structure Verification")
        self.detail_kv.add_row(
            "action",
            "Restore Action",
            f"Disabled in v{__version__} — world data and server files remain untouched.",
        )
        self.detail_card.body_layout.addWidget(self.detail_kv)
        self.page_layout.addWidget(self.detail_card)

        self.preflight_badge = StatusBadge("Blocked", "danger")
        self.preflight_card = Card(
            "RESTORE PREFLIGHT CHECKLIST (READ-ONLY)",
            accessory=self.preflight_badge,
        )
        self.preflight_kv = KeyValueGrid()
        self.preflight_kv.add_row("target", "Target Directory", "—")
        self.preflight_kv.add_row("space", "Disk Space (Available / Est. Required)", "—")
        self.preflight_card.body_layout.addWidget(self.preflight_kv)

        self.preflight_table = QTableWidget()
        configure_readonly_table(
            self.preflight_table,
            ["Preflight Check", "Status", "Details"],
        )
        self.preflight_table.setAccessibleName("Restore preflight checklist table")
        self.preflight_table.setAccessibleDescription(
            "Read-only safety checklist verifying snapshot integrity, stopped server, free port, disk space, and collisions."
        )
        self.preflight_table.setMinimumHeight(190)
        self.preflight_card.body_layout.addWidget(self.preflight_table)
        self.page_layout.addWidget(self.preflight_card)

        self.instructions_card = Card("MANUAL RECOVERY INSTRUCTIONS (NON-DESTRUCTIVE)")
        self.instructions_edit = QPlainTextEdit()
        self.instructions_edit.setObjectName("consoleView")
        self.instructions_edit.setReadOnly(True)
        self.instructions_edit.setMinimumHeight(170)
        self.instructions_edit.setAccessibleName("Manual recovery commands")
        self.instructions_edit.setAccessibleDescription(
            "Non-destructive shell-quoted CLI commands for manual offline recovery."
        )
        self.instructions_card.body_layout.addWidget(self.instructions_edit)

        instr_actions = QHBoxLayout()
        self.ack_checkbox = QCheckBox(
            "I have reviewed these manual recovery steps (never overwrite existing world in place)"
        )
        self.ack_checkbox.setAccessibleName("Acknowledge manual recovery steps")
        self.ack_checkbox.setAccessibleDescription(
            "Confirm that you have reviewed the non-destructive manual recovery steps."
        )
        self.ack_checkbox.toggled.connect(self._refresh_preflight)
        self.copy_button = QPushButton("Copy Recovery Steps")
        self.copy_button.setAccessibleName("Copy manual recovery steps")
        self.copy_button.setAccessibleDescription(
            "Copy the manual recovery shell commands to the system clipboard."
        )
        self.copy_button.clicked.connect(self._copy_instructions)
        instr_actions.addWidget(self.ack_checkbox, 1)
        instr_actions.addWidget(self.copy_button)
        self.instructions_card.body_layout.addLayout(instr_actions)
        self.page_layout.addWidget(self.instructions_card)

    def _copy_instructions(self) -> None:
        text = self.instructions_edit.toPlainText()
        if not text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
            self.copy_button.setText("Copied")

    def set_target_dir(self, target_dir: Path | None) -> None:
        self._target_dir = Path(target_dir) if target_dir is not None else None
        self._refresh_preflight()

    def update_inventory(self, inventory: BackupInventory) -> None:
        self._entries = inventory.entries
        valid_paths = {e.path for e in inventory.entries}
        self._verifications = {
            k: v for k, v in self._verifications.items() if k in valid_paths
        }
        self._available_bytes = inventory.available_bytes
        self._render_entries_table()

    def update_verifications(
        self, verifications: dict[str, BackupVerificationResult]
    ) -> None:
        self._verifications = dict(verifications)
        self._render_entries_table()

    def update_preflight_context(
        self,
        server_status: ServerStatus | None | object = _UNSET,
        network_status: NetworkStatus | None | object = _UNSET,
        available_bytes: int | None | object = _UNSET,
        dest_available_bytes: int | None | object = _UNSET,
    ) -> None:
        if server_status is not _UNSET:
            self._server_status = server_status  # type: ignore[assignment]
        if network_status is not _UNSET:
            self._network_status = network_status  # type: ignore[assignment]
        if available_bytes is not _UNSET:
            self._available_bytes = available_bytes  # type: ignore[assignment]
        if dest_available_bytes is not _UNSET:
            self._dest_available_bytes = dest_available_bytes  # type: ignore[assignment]
        self._refresh_preflight()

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
                v_label, _ = verification_label_and_tone(ver.state)
            else:
                v_label = "Verified" if entry.has_world_level else "Directory"
            self.table.setItem(row, 4, QTableWidgetItem(v_label))

        if self._entries:
            target = current_row if 0 <= current_row < len(self._entries) else 0
            self.table.selectRow(target)
            self._show_entry(self._entries[target])
        else:
            self._show_entry(None)

    def _on_selection_changed(self) -> None:
        self.copy_button.setText("Copy Recovery Steps")
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            self._show_entry(self._entries[row])
        else:
            self._show_entry(None)

    def _selected_entry(self) -> BackupEntry | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _show_entry(self, entry: BackupEntry | None) -> None:
        if entry is None:
            self.detail_kv.set_value("name", "No backup selected")
            self.detail_kv.set_value("category", "—")
            self.detail_kv.set_value("timestamp", "—")
            self.detail_kv.set_value("size", "—")
            self.detail_kv.set_value("path", "—")
            self.detail_kv.set_value("world", "—")
            self._refresh_preflight()
            return

        self.detail_kv.set_value("name", entry.name)
        self.detail_kv.set_value("category", entry.category)
        self.detail_kv.set_value("timestamp", entry.timestamp_display)
        self.detail_kv.set_value("size", format_bytes(entry.size_bytes))
        self.detail_kv.set_value("path", entry.path)
        ver = self._verifications.get(entry.path)
        if ver is not None:
            self.detail_kv.set_value("world", ver.summary)
        else:
            self.detail_kv.set_value(
                "world",
                "world/level.dat present (full verification pending)"
                if entry.has_world_level
                else "No level.dat detected at top level",
            )
        self._refresh_preflight()

    def _refresh_preflight(self) -> None:
        entry = self._selected_entry()
        ver = self._verifications.get(entry.path) if entry else None
        report = assess_restore_preflight(
            entry=entry,
            verification=ver,
            server_status=self._server_status,
            network_status=self._network_status,
            available_bytes=self._available_bytes,
            target_dir=self._target_dir,
            manual_steps_acknowledged=self.ack_checkbox.isChecked(),
            dest_available_bytes=self._dest_available_bytes,
        )
        tone_map = {
            "blocked": "danger",
            "attention": "warning",
            "ready_for_manual": "success",
        }
        self.preflight_badge.set_state(
            report.readiness_label,
            tone_map.get(report.readiness_state, "neutral"),
        )
        self.preflight_kv.set_value("target", report.target_dir or "—")
        self.preflight_kv.set_value(
            "space",
            f"{format_bytes(report.available_bytes)} free / {format_bytes(report.estimated_required_bytes)} est. required",
        )

        self.preflight_table.setRowCount(len(report.checks))
        for row, chk in enumerate(report.checks):
            self.preflight_table.setItem(row, 0, QTableWidgetItem(chk.label))
            self.preflight_table.setItem(
                row, 1, QTableWidgetItem(chk.status.upper())
            )
            self.preflight_table.setItem(row, 2, QTableWidgetItem(chk.detail))

        self.instructions_edit.setPlainText(report.manual_instructions)
