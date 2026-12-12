from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QProgressBar, QPushButton

from leoworld_control_center.core.process import format_bytes
from leoworld_control_center.models.diagnostics import StorageStatus
from leoworld_control_center.ui.components import (
    Card,
    InfoBanner,
    KeyValueGrid,
    MetricTile,
    StatusBadge,
)
from leoworld_control_center.ui.pages.base import BasePage


class StoragePage(BasePage):
    """Read-only filesystem, Btrfs, and backup storage monitoring."""

    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Storage",
            "Read-only capacity, mount options, Btrfs layout, and backup footprint.",
            parent,
        )

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setAccessibleName("Refresh storage diagnostics")
        self.refresh_button.setAccessibleDescription(
            "Re-run read-only filesystem, Btrfs, and backup usage diagnostics."
        )
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.header.add_action(self.refresh_button)

        notice = InfoBanner(
            "Read-only storage diagnostics: no sudo, mounting, formatting, resizing, or subvolume edits.",
            "info",
        )
        self.page_layout.addWidget(notice)

        metrics = QGridLayout()
        metrics.setSpacing(12)
        self.total_tile = MetricTile("TOTAL CAPACITY", "—")
        self.used_tile = MetricTile("USED CAPACITY", "—")
        self.avail_tile = MetricTile("AVAILABLE", "—")
        self.backup_tile = MetricTile("BACKUP DIRECTORY", "—")
        metrics.addWidget(self.total_tile, 0, 0)
        metrics.addWidget(self.used_tile, 0, 1)
        metrics.addWidget(self.avail_tile, 0, 2)
        metrics.addWidget(self.backup_tile, 0, 3)
        self.page_layout.addLayout(metrics)

        self.usage_badge = StatusBadge("Checking", "neutral")
        self.usage_card = Card("FILESYSTEM UTILIZATION", accessory=self.usage_badge)
        self.usage_bar = QProgressBar()
        self.usage_bar.setAccessibleName("Filesystem utilization progress bar")
        self.usage_bar.setAccessibleDescription(
            "Percentage of disk capacity currently used on the host filesystem."
        )
        self.usage_bar.setRange(0, 100)
        self.usage_bar.setValue(0)
        self.usage_card.body_layout.addWidget(self.usage_bar)

        self.fs_kv = KeyValueGrid()
        self.fs_kv.add_row("mount", "Mount Point")
        self.fs_kv.add_row("device", "Source Device")
        self.fs_kv.add_row("fstype", "Filesystem Type")
        self.fs_kv.add_row("compression", "Compression")
        self.fs_kv.add_row("subvolume", "Subvolume")
        self.fs_kv.add_row("options", "Mount Options")
        self.fs_kv.add_row("backup_path", "Backup Directory Path")
        self.usage_card.body_layout.addWidget(self.fs_kv)
        self.page_layout.addWidget(self.usage_card)

        self.btrfs_badge = StatusBadge("Checking", "neutral")
        self.btrfs_card = Card("BTRFS ALLOCATION DETAILS", accessory=self.btrfs_badge)
        self.btrfs_note = QLabel("")
        self.btrfs_note.setObjectName("muted")
        self.btrfs_note.setWordWrap(True)
        self.btrfs_note.hide()
        self.btrfs_card.body_layout.addWidget(self.btrfs_note)

        self.btrfs_kv = KeyValueGrid()
        self.btrfs_kv.add_row("dev_size", "Device Size")
        self.btrfs_kv.add_row("allocated", "Device Allocated")
        self.btrfs_kv.add_row("unallocated", "Device Unallocated")
        self.btrfs_kv.add_row("used", "Btrfs Used")
        self.btrfs_kv.add_row("free_est", "Free (Estimated)")
        self.btrfs_kv.add_row("profiles", "Data / Metadata Profiles")
        self.btrfs_card.body_layout.addWidget(self.btrfs_kv)
        self.page_layout.addWidget(self.btrfs_card)
        self.page_layout.addStretch()

    def update_storage(self, status: StorageStatus) -> None:
        self.total_tile.set_value(format_bytes(status.total_bytes))
        self.used_tile.set_value(format_bytes(status.used_bytes))
        self.avail_tile.set_value(format_bytes(status.available_bytes))
        self.backup_tile.set_value(
            format_bytes(status.backup_dir_bytes),
            status.backup_dir_path or "",
        )

        if status.usage_percent is not None:
            pct = max(0, min(100, round(status.usage_percent)))
            self.usage_bar.setValue(pct)
            self.usage_bar.setFormat(f"{status.usage_percent:.1f}% used")
            tone = "success"
            if status.usage_percent >= 90:
                tone = "danger"
            elif status.usage_percent >= 80:
                tone = "warning"
            self.usage_badge.set_state(f"{status.usage_percent:.1f}% used", tone)
        else:
            self.usage_bar.setValue(0)
            self.usage_bar.setFormat("Unavailable")
            self.usage_badge.set_state("Unavailable", "warning")

        self.fs_kv.set_value("mount", status.mount_point or "—")
        self.fs_kv.set_value("device", status.source_device or "—")
        self.fs_kv.set_value("fstype", status.filesystem_type or "—")
        self.fs_kv.set_value("compression", status.compression or "—")
        self.fs_kv.set_value("subvolume", status.subvolume or "—")
        self.fs_kv.set_value("options", status.mount_options or "—")
        self.fs_kv.set_value("backup_path", status.backup_dir_path or "—")

        if status.btrfs_available:
            self.btrfs_badge.set_state("Btrfs Active", "info")
            self.btrfs_note.hide()
            self.btrfs_kv.set_value("dev_size", format_bytes(status.btrfs_device_size))
            self.btrfs_kv.set_value("allocated", format_bytes(status.btrfs_allocated))
            self.btrfs_kv.set_value("unallocated", format_bytes(status.btrfs_unallocated))
            self.btrfs_kv.set_value("used", format_bytes(status.btrfs_used))
            self.btrfs_kv.set_value("free_est", format_bytes(status.btrfs_free_estimated))
            profiles = " / ".join(
                p for p in (status.btrfs_data_profile, status.btrfs_metadata_profile) if p
            )
            self.btrfs_kv.set_value("profiles", profiles or "—")
        else:
            self.btrfs_badge.set_state("Unavailable", "neutral")
            self.btrfs_note.setText(
                "Btrfs allocation metrics are unavailable for this filesystem."
            )
            self.btrfs_note.show()
            for key in (
                "dev_size",
                "allocated",
                "unallocated",
                "used",
                "free_est",
                "profiles",
            ):
                self.btrfs_kv.set_value(key, "—")
