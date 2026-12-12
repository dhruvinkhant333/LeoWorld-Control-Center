import platform
import sys

from PySide6.QtCore import Qt, Signal, qVersion
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
)

from leoworld_control_center import __version__
from leoworld_control_center.models.settings import (
    VALID_CPU_CRIT_THRESHOLDS,
    VALID_CPU_WARN_THRESHOLDS,
    VALID_LOG_LIMITS,
    VALID_MEM_CRIT_MIB,
    VALID_MEM_WARN_MIB,
    VALID_NOTIFICATION_COOLDOWNS,
    VALID_PERF_HISTORY_LIMITS,
    VALID_REFRESH_INTERVALS,
    VALID_SUSTAINED_SAMPLES,
    VALID_THEMES,
    AppSettings,
)
from leoworld_control_center.ui.components import Card, InfoBanner, KeyValueGrid
from leoworld_control_center.ui.pages.base import BasePage
from leoworld_control_center.ui.styles.theme import THEMES


class SettingsPage(BasePage):
    """Local application preferences and runtime diagnostics."""

    settings_submitted = Signal(object)
    reset_requested = Signal()

    def __init__(self, config_path: str = "", parent=None):
        super().__init__(
            "Settings",
            "Configure interface preferences and inspect local application diagnostics.",
            parent,
        )

        self._updating_widgets = False

        self.status_banner = InfoBanner("", "success")
        self.status_banner.hide()
        self.page_layout.addWidget(self.status_banner)

        pref_card = Card("APPLICATION PREFERENCES")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName("Application theme")
        self.theme_combo.setAccessibleDescription(
            "Select the dark color theme used across LeoWorld Control Center."
        )
        for key in VALID_THEMES:
            self.theme_combo.addItem(THEMES[key].label, key)
        self.theme_combo.currentIndexChanged.connect(self._emit_settings)

        self.refresh_combo = QComboBox()
        self.refresh_combo.setAccessibleName("Status refresh interval")
        self.refresh_combo.setAccessibleDescription(
            "Select how frequently background diagnostics refresh automatically."
        )
        for seconds in VALID_REFRESH_INTERVALS:
            self.refresh_combo.addItem(f"Every {seconds} seconds", seconds)
        self.refresh_combo.currentIndexChanged.connect(self._emit_settings)

        self.log_limit_combo = QComboBox()
        self.log_limit_combo.setAccessibleName("Log buffer limit")
        self.log_limit_combo.setAccessibleDescription(
            "Maximum number of journal lines buffered in the Live Console viewer."
        )
        for limit in VALID_LOG_LIMITS:
            self.log_limit_combo.addItem(f"{limit} lines", limit)
        self.log_limit_combo.currentIndexChanged.connect(self._emit_settings)

        self.auto_follow_check = QCheckBox(
            "Automatically start live follow when opening Live Console"
        )
        self.auto_follow_check.setAccessibleName("Auto-follow Live Console")
        self.auto_follow_check.setAccessibleDescription(
            "Start streaming new journal lines automatically when opening the Live Console page."
        )
        self.auto_follow_check.toggled.connect(self._emit_settings)

        self.wrap_lines_check = QCheckBox(
            "Wrap long log lines in Live Console"
        )
        self.wrap_lines_check.setAccessibleName("Wrap Live Console log lines")
        self.wrap_lines_check.setAccessibleDescription(
            "Wrap long log lines to fit the Live Console viewport width."
        )
        self.wrap_lines_check.toggled.connect(self._emit_settings)

        self.owner_username_edit = QLineEdit()
        self.owner_username_edit.setPlaceholderText("Exact case, e.g. PlayerOne")
        self.owner_username_edit.setAccessibleName("Owner Minecraft username")
        self.owner_username_edit.setAccessibleDescription(
            "Authoritative owner Minecraft username in exact casing for read-only identity checks."
        )
        self.owner_username_edit.editingFinished.connect(self._emit_settings)

        form.addRow("Theme", self.theme_combo)
        form.addRow("Status Refresh Interval", self.refresh_combo)
        form.addRow("Log Buffer Limit", self.log_limit_combo)
        form.addRow("Live Console Behavior", self.auto_follow_check)
        form.addRow("", self.wrap_lines_check)
        form.addRow("Owner Minecraft Username", self.owner_username_edit)
        pref_card.body_layout.addLayout(form)

        actions = QHBoxLayout()
        self.reset_button = QPushButton("Reset to Defaults")
        self.reset_button.setAccessibleName("Reset preferences to defaults")
        self.reset_button.setAccessibleDescription(
            "Restore all local application preferences to their default values."
        )
        self.reset_button.clicked.connect(self.reset_requested.emit)
        actions.addWidget(self.reset_button)
        actions.addStretch()
        pref_card.body_layout.addLayout(actions)
        self.page_layout.addWidget(pref_card)

        perf_card = Card("PERFORMANCE MONITORING & OVERLOAD ALERTS")
        perf_form = QFormLayout()
        perf_form.setContentsMargins(0, 0, 0, 0)
        perf_form.setSpacing(12)
        perf_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.perf_limit_combo = QComboBox()
        self.perf_limit_combo.setAccessibleName("Performance history retention")
        self.perf_limit_combo.setAccessibleDescription(
            "Maximum number of performance telemetry samples retained locally."
        )
        for count in VALID_PERF_HISTORY_LIMITS:
            self.perf_limit_combo.addItem(f"{count} samples (bounded)", count)
        self.perf_limit_combo.currentIndexChanged.connect(self._emit_settings)

        self.cpu_warn_combo = QComboBox()
        self.cpu_warn_combo.setAccessibleName("CPU warning threshold")
        self.cpu_warn_combo.setAccessibleDescription(
            "CPU usage percentage that triggers an elevated overload warning when sustained."
        )
        for pct in VALID_CPU_WARN_THRESHOLDS:
            self.cpu_warn_combo.addItem(f"{pct}%", pct)
        self.cpu_warn_combo.currentIndexChanged.connect(self._emit_settings)

        self.cpu_crit_combo = QComboBox()
        self.cpu_crit_combo.setAccessibleName("CPU critical threshold")
        self.cpu_crit_combo.setAccessibleDescription(
            "CPU usage percentage that triggers a critical overload alert when sustained."
        )
        for pct in VALID_CPU_CRIT_THRESHOLDS:
            self.cpu_crit_combo.addItem(f"{pct}%", pct)
        self.cpu_crit_combo.currentIndexChanged.connect(self._emit_settings)

        self.mem_warn_combo = QComboBox()
        self.mem_warn_combo.setAccessibleName("Memory warning threshold")
        self.mem_warn_combo.setAccessibleDescription(
            "Memory usage in MiB that triggers an elevated overload warning when sustained."
        )
        for mib in VALID_MEM_WARN_MIB:
            self.mem_warn_combo.addItem(f"{mib} MiB", mib)
        self.mem_warn_combo.currentIndexChanged.connect(self._emit_settings)

        self.mem_crit_combo = QComboBox()
        self.mem_crit_combo.setAccessibleName("Memory critical threshold")
        self.mem_crit_combo.setAccessibleDescription(
            "Memory usage in MiB that triggers a critical overload alert when sustained."
        )
        for mib in VALID_MEM_CRIT_MIB:
            self.mem_crit_combo.addItem(f"{mib} MiB", mib)
        self.mem_crit_combo.currentIndexChanged.connect(self._emit_settings)

        self.sustained_combo = QComboBox()
        self.sustained_combo.setAccessibleName("Sustained overload window")
        self.sustained_combo.setAccessibleDescription(
            "Number of consecutive threshold-breaching samples required before raising an overload incident."
        )
        for count in VALID_SUSTAINED_SAMPLES:
            self.sustained_combo.addItem(f"{count} consecutive samples", count)
        self.sustained_combo.currentIndexChanged.connect(self._emit_settings)

        perf_form.addRow("History Retention", self.perf_limit_combo)
        perf_form.addRow("CPU Warning Threshold", self.cpu_warn_combo)
        perf_form.addRow("CPU Critical Threshold", self.cpu_crit_combo)
        perf_form.addRow("Memory Warning Threshold", self.mem_warn_combo)
        perf_form.addRow("Memory Critical Threshold", self.mem_crit_combo)
        perf_form.addRow("Sustained Overload Window", self.sustained_combo)
        perf_card.body_layout.addLayout(perf_form)
        self.page_layout.addWidget(perf_card)

        notif_card = Card("DESKTOP NOTIFICATIONS & SYSTEM TRAY")
        notif_form = QFormLayout()
        notif_form.setContentsMargins(0, 0, 0, 0)
        notif_form.setSpacing(10)
        notif_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.notifications_enabled_check = QCheckBox(
            "Enable deduplicated KDE desktop notifications for critical alerts"
        )
        self.notifications_enabled_check.setAccessibleName("Enable desktop notifications")
        self.notifications_enabled_check.setAccessibleDescription(
            "Emit deduplicated desktop notifications via the system tray when supported."
        )
        self.notifications_enabled_check.toggled.connect(self._emit_settings)

        self.tray_icon_enabled_check = QCheckBox(
            "Show system tray icon when supported by the desktop session"
        )
        self.tray_icon_enabled_check.setAccessibleName("Show system tray icon")
        self.tray_icon_enabled_check.setAccessibleDescription(
            "Display a persistent system tray icon with quick actions when supported."
        )
        self.tray_icon_enabled_check.toggled.connect(self._emit_settings)

        self.notif_cooldown_combo = QComboBox()
        self.notif_cooldown_combo.setAccessibleName("Alert cooldown window")
        self.notif_cooldown_combo.setAccessibleDescription(
            "Minimum interval before repeating an active alert notification."
        )
        for sec in VALID_NOTIFICATION_COOLDOWNS:
            label = f"{sec // 60} minute(s)" if sec >= 60 else f"{sec} seconds"
            self.notif_cooldown_combo.addItem(label, sec)
        self.notif_cooldown_combo.currentIndexChanged.connect(self._emit_settings)

        self.notify_server_crash_check = QCheckBox(
            "Unexpected server stop or failed systemd state"
        )
        self.notify_server_crash_check.setAccessibleName("Notify on unexpected server stop or failure")
        self.notify_server_crash_check.setAccessibleDescription(
            "Emit alerts when the managed server enters a failed state or stops unexpectedly."
        )
        self.notify_server_crash_check.toggled.connect(self._emit_settings)

        self.notify_backup_failure_check = QCheckBox(
            "Automated backup failures"
        )
        self.notify_backup_failure_check.setAccessibleName("Notify on backup failure")
        self.notify_backup_failure_check.setAccessibleDescription(
            "Emit alerts when the automated backup service or backup run reports an error."
        )
        self.notify_backup_failure_check.toggled.connect(self._emit_settings)

        self.notify_low_disk_check = QCheckBox(
            "Low disk space warnings (< 5 GiB free)"
        )
        self.notify_low_disk_check.setAccessibleName("Notify on low disk space")
        self.notify_low_disk_check.setAccessibleDescription(
            "Emit alerts when free space on monitored storage drops below 5 GiB."
        )
        self.notify_low_disk_check.toggled.connect(self._emit_settings)

        self.notify_exposure_check = QCheckBox(
            "Tailscale Funnel or non-loopback LAN exposure alerts"
        )
        self.notify_exposure_check.setAccessibleName("Notify on network exposure")
        self.notify_exposure_check.setAccessibleDescription(
            "Emit alerts when public Tailscale Funnel or non-loopback server binds are detected."
        )
        self.notify_exposure_check.toggled.connect(self._emit_settings)

        self.notify_overload_check = QCheckBox(
            "Sustained CPU / memory overload incidents"
        )
        self.notify_overload_check.setAccessibleName("Notify on resource overload")
        self.notify_overload_check.setAccessibleDescription(
            "Emit alerts when sustained CPU or memory overload incidents occur."
        )
        self.notify_overload_check.toggled.connect(self._emit_settings)

        notif_form.addRow("Desktop Alerts", self.notifications_enabled_check)
        notif_form.addRow("System Tray", self.tray_icon_enabled_check)
        notif_form.addRow("Repeat Alert Cooldown", self.notif_cooldown_combo)
        notif_form.addRow("Alert Categories", self.notify_server_crash_check)
        notif_form.addRow("", self.notify_backup_failure_check)
        notif_form.addRow("", self.notify_low_disk_check)
        notif_form.addRow("", self.notify_exposure_check)
        notif_form.addRow("", self.notify_overload_check)
        notif_card.body_layout.addLayout(notif_form)
        self.page_layout.addWidget(notif_card)

        diag_card = Card("APPLICATION & DIAGNOSTICS")
        self.diag_kv = KeyValueGrid()
        self.diag_kv.add_row("app", "Application", f"LeoWorld Control Center v{__version__}")
        self.diag_kv.add_row("config", "Settings Storage", config_path or "—")
        self.diag_kv.add_row(
            "python",
            "Python",
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )
        self.diag_kv.add_row("qt", "PySide6 / Qt", qVersion())
        self.diag_kv.add_row(
            "platform",
            "Kernel / OS",
            f"{platform.system()} {platform.release()} ({platform.machine()})",
        )
        self.diag_kv.add_row(
            "units",
            "Allowlisted Units",
            "leoworld-26.4.service · leoworld-backup.timer · leoworld-backup.service",
        )
        self.diag_kv.add_row(
            "secrets",
            "Authentication Policy",
            "Never reads, stores, or logs server authentication secrets.",
        )
        diag_card.body_layout.addWidget(self.diag_kv)
        self.page_layout.addWidget(diag_card)
        self.page_layout.addStretch()

    def load_settings(self, settings: AppSettings) -> None:
        self._updating_widgets = True
        try:
            idx = self.theme_combo.findData(settings.theme)
            if idx >= 0:
                self.theme_combo.setCurrentIndex(idx)

            idx = self.refresh_combo.findData(settings.refresh_interval_seconds)
            if idx >= 0:
                self.refresh_combo.setCurrentIndex(idx)

            idx = self.log_limit_combo.findData(settings.log_history_lines)
            if idx >= 0:
                self.log_limit_combo.setCurrentIndex(idx)

            self.auto_follow_check.setChecked(settings.log_auto_follow)
            self.wrap_lines_check.setChecked(settings.log_wrap_lines)
            self.owner_username_edit.setText(settings.owner_minecraft_username)

            for combo, val in (
                (self.perf_limit_combo, settings.perf_history_max_samples),
                (self.cpu_warn_combo, settings.perf_cpu_warn_percent),
                (self.cpu_crit_combo, settings.perf_cpu_crit_percent),
                (self.mem_warn_combo, settings.perf_mem_warn_mib),
                (self.mem_crit_combo, settings.perf_mem_crit_mib),
                (self.sustained_combo, settings.perf_sustained_samples),
                (self.notif_cooldown_combo, settings.notification_cooldown_seconds),
            ):
                c_idx = combo.findData(val)
                if c_idx >= 0:
                    combo.setCurrentIndex(c_idx)

            self.notifications_enabled_check.setChecked(settings.notifications_enabled)
            self.tray_icon_enabled_check.setChecked(settings.tray_icon_enabled)
            self.notify_server_crash_check.setChecked(settings.notify_server_crash)
            self.notify_backup_failure_check.setChecked(settings.notify_backup_failure)
            self.notify_low_disk_check.setChecked(settings.notify_low_disk)
            self.notify_exposure_check.setChecked(settings.notify_exposure)
            self.notify_overload_check.setChecked(settings.notify_overload)
        finally:
            self._updating_widgets = False

    def show_saved_feedback(self, message: str, tone: str = "success") -> None:
        if not message:
            self.status_banner.hide()
            return
        self.status_banner.set_message(message, tone)
        self.status_banner.show()

    def _emit_settings(self) -> None:
        if self._updating_widgets:
            return
        settings = AppSettings.from_mapping({
            "theme": str(self.theme_combo.currentData() or "obsidian"),
            "refresh_interval_seconds": int(self.refresh_combo.currentData() or 5),
            "log_history_lines": int(self.log_limit_combo.currentData() or 500),
            "log_auto_follow": self.auto_follow_check.isChecked(),
            "log_wrap_lines": self.wrap_lines_check.isChecked(),
            "perf_history_max_samples": int(self.perf_limit_combo.currentData() or 360),
            "perf_cpu_warn_percent": int(self.cpu_warn_combo.currentData() or 85),
            "perf_cpu_crit_percent": int(self.cpu_crit_combo.currentData() or 95),
            "perf_mem_warn_mib": int(self.mem_warn_combo.currentData() or 1800),
            "perf_mem_crit_mib": int(self.mem_crit_combo.currentData() or 2200),
            "perf_sustained_samples": int(self.sustained_combo.currentData() or 3),
            "owner_minecraft_username": self.owner_username_edit.text(),
            "notifications_enabled": self.notifications_enabled_check.isChecked(),
            "tray_icon_enabled": self.tray_icon_enabled_check.isChecked(),
            "notification_cooldown_seconds": int(
                self.notif_cooldown_combo.currentData() or 300
            ),
            "notify_server_crash": self.notify_server_crash_check.isChecked(),
            "notify_backup_failure": self.notify_backup_failure_check.isChecked(),
            "notify_low_disk": self.notify_low_disk_check.isChecked(),
            "notify_exposure": self.notify_exposure_check.isChecked(),
            "notify_overload": self.notify_overload_check.isChecked(),
        })
        self.settings_submitted.emit(settings)
