import re
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from leoworld_control_center.core.backup import LOW_DISK_THRESHOLD_BYTES
from leoworld_control_center.models.backup_status import (
    BackupInventory,
    BackupServiceStatus,
)
from leoworld_control_center.models.diagnostics import (
    RemoteAccessAssessment,
    RemoteAccessState,
    StorageStatus,
)
from leoworld_control_center.models.notifications import (
    AlertCategory,
    AlertEvent,
    AlertSeverity,
    NotificationPreferences,
)
from leoworld_control_center.models.performance import (
    OverloadIncident,
    OverloadSeverity,
)
from leoworld_control_center.models.server_status import ServerStatus

MAX_ALERT_HISTORY = 100
DEFAULT_INTENTIONAL_STOP_SECONDS = 240.0
EPHEMERAL_TRAY_HIDE_MS = 6500

_REDACT_PATTERNS = (
    re.compile(r"(?i)(?<![\w/])/(?:login|register|changepassword|changepass)(?:\s+[^;|\r\n]+)"),
    re.compile(r"(?i)tskey-[A-Za-z0-9_-]+"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)offline-utils(?:-auth)?\.json\b"),
    re.compile(r"""(?i)\bpassphrase\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^,;|\r\n]+)"""),
    re.compile(r"""(?i)\b(?:password|secret|token|api[-_]?key)\s*[:=]\s*(?:"[^"]*"|'[^']*'|\S+)"""),
)


def sanitize_alert_text(text: str) -> str:
    """Ensure alert titles/messages never expose credentials, tokens, or auth commands."""
    raw_lines = (text or "").splitlines()
    redacted_lines: list[str] = []
    for line in raw_lines:
        cleaned_line = " ".join(line.split())
        for pattern in _REDACT_PATTERNS:
            cleaned_line = pattern.sub("[redacted]", cleaned_line)
        if cleaned_line:
            redacted_lines.append(cleaned_line)
    cleaned = " ".join(redacted_lines)
    return cleaned[:240]


class NotificationService(QObject):
    """Deduplicated desktop and in-app notification manager (strictly read-only)."""

    alert_recorded = Signal(object)
    history_changed = Signal(object)
    activate_window_requested = Signal()
    refresh_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        preferences: NotificationPreferences | None = None,
        icon: QIcon | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._prefs = preferences or NotificationPreferences()
        self._icon = icon or QIcon()
        self._history: deque[AlertEvent] = deque(maxlen=MAX_ALERT_HISTORY)
        self._active_conditions: set[str] = set()
        self._last_notified_at: dict[str, float] = {}
        self._last_server_state: str | None = None
        self._intentional_stop_until: float = 0.0
        self._intentional_stop_pending: bool = False
        self._last_failed_backup_sig: str | None = None
        self._last_failed_backup_run_sig: str | None = None
        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._notify_tray: QSystemTrayIcon | None = None
        self._notify_hide_timer = QTimer(self)
        self._notify_hide_timer.setSingleShot(True)
        self._notify_hide_timer.timeout.connect(self._hide_notify_tray)
        self._tray_available_override: bool | None = None

    @property
    def preferences(self) -> NotificationPreferences:
        return self._prefs

    @property
    def history(self) -> tuple[AlertEvent, ...]:
        return tuple(self._history)

    @property
    def tray_active(self) -> bool:
        return self._tray is not None and self._tray.isVisible()

    def set_tray_available_for_test(self, available: bool | None) -> None:
        self._tray_available_override = available

    def _is_tray_available(self) -> bool:
        if self._tray_available_override is not None:
            return self._tray_available_override
        try:
            return QSystemTrayIcon.isSystemTrayAvailable()
        except (RuntimeError, OSError, TypeError, AttributeError):
            return False

    def configure(
        self,
        preferences: NotificationPreferences,
        icon: QIcon | None = None,
        tray_parent: QWidget | None = None,
    ) -> None:
        self._prefs = preferences
        if icon is not None and not icon.isNull():
            self._icon = icon
        self._sync_tray(tray_parent)

    def _sync_tray(self, tray_parent: QWidget | None = None) -> None:
        want_tray = self._prefs.tray_icon_enabled and self._is_tray_available()
        if want_tray:
            self._notify_hide_timer.stop()
            if self._notify_tray is not None:
                self._notify_tray.hide()
                self._notify_tray.deleteLater()
                self._notify_tray = None
            if self._tray is None:
                tray = QSystemTrayIcon(tray_parent or self.parent())
                if not self._icon.isNull():
                    tray.setIcon(self._icon)
                tray.setToolTip("LeoWorld Control Center")
                menu = QMenu(tray_parent)
                open_act = QAction("Open Control Center", menu)
                open_act.triggered.connect(self.activate_window_requested.emit)
                refresh_act = QAction("Refresh Status", menu)
                refresh_act.triggered.connect(self.refresh_requested.emit)
                quit_act = QAction("Quit", menu)
                quit_act.triggered.connect(self.quit_requested.emit)
                menu.addAction(open_act)
                menu.addAction(refresh_act)
                menu.addSeparator()
                menu.addAction(quit_act)
                tray.setContextMenu(menu)
                tray.activated.connect(self._on_tray_activated)
                self._tray = tray
                self._tray_menu = menu
            if not self._icon.isNull():
                self._tray.setIcon(self._icon)
            self._tray.show()
        else:
            self.teardown_tray()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.activate_window_requested.emit()

    def _hide_notify_tray(self) -> None:
        if self._notify_tray is not None:
            self._notify_tray.hide()

    def teardown_tray(self) -> None:
        self._notify_hide_timer.stop()
        if self._tray is not None:
            self._tray.hide()
            self._tray.setContextMenu(None)
            self._tray.deleteLater()
            self._tray = None
        if self._tray_menu is not None:
            self._tray_menu.close()
            self._tray_menu.clear()
            self._tray_menu.deleteLater()
            self._tray_menu = None
        if self._notify_tray is not None:
            self._notify_tray.hide()
            self._notify_tray.deleteLater()
            self._notify_tray = None

    def mark_intentional_server_action(
        self,
        action: str,
        duration_seconds: float = DEFAULT_INTENTIONAL_STOP_SECONDS,
    ) -> None:
        """Suppress unexpected-stop notifications during confirmed user stop/restart."""
        if action in {"stop", "restart"}:
            self._intentional_stop_until = time.monotonic() + max(5.0, duration_seconds)

    def set_intentional_operation_pending(self, pending: bool, grace_seconds: float = 10.0) -> None:
        """Track active stop/restart systemd verification so slow shutdowns do not false-alert."""
        self._intentional_stop_pending = pending
        if not pending and self._intentional_stop_until > 0.0:
            self._intentional_stop_until = min(
                self._intentional_stop_until,
                time.monotonic() + max(0.0, grace_seconds),
            )

    def clear_history(self) -> None:
        self._history.clear()
        self.history_changed.emit(())

    def _can_emit(self, key: str, *, allow_repeat_after_cooldown: bool = False) -> bool:
        now = time.monotonic()
        if key in self._active_conditions:
            if not allow_repeat_after_cooldown:
                return False
            last = self._last_notified_at.get(key)
            if last is not None and (now - last) < self._prefs.cooldown_seconds:
                return False
        self._active_conditions.add(key)
        self._last_notified_at[key] = now
        return True

    def _clear_condition(self, key: str) -> None:
        self._active_conditions.discard(key)

    def _emit_alert(
        self,
        *,
        event_key: str,
        category: AlertCategory,
        severity: AlertSeverity,
        title: str,
        message: str,
        source_page: str,
        timestamp: str | None = None,
    ) -> AlertEvent:
        event = AlertEvent(
            event_key=event_key,
            category=category,
            severity=severity,
            title=sanitize_alert_text(title),
            message=sanitize_alert_text(message),
            timestamp=timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            source_page=source_page,
        )
        self._history.appendleft(event)
        self.alert_recorded.emit(event)
        self.history_changed.emit(self.history)

        if self._prefs.desktop_notifications_enabled:
            self._send_desktop_notification(event)
        return event

    def _send_desktop_notification(self, event: AlertEvent) -> None:
        if not self._is_tray_available():
            return
        tray = self._tray
        ephemeral = False
        if tray is None:
            try:
                self._notify_hide_timer.stop()
                if self._notify_tray is None:
                    self._notify_tray = QSystemTrayIcon(self)
                tray = self._notify_tray
                if not self._icon.isNull():
                    tray.setIcon(self._icon)
                tray.show()
                ephemeral = True
            except (RuntimeError, OSError, TypeError, AttributeError):
                return

        if not tray.supportsMessages():
            if ephemeral:
                tray.hide()
            return

        icon_map = {
            "info": QSystemTrayIcon.MessageIcon.Information,
            "warning": QSystemTrayIcon.MessageIcon.Warning,
            "critical": QSystemTrayIcon.MessageIcon.Critical,
        }
        try:
            tray.showMessage(
                event.title,
                event.message,
                icon_map.get(event.severity, QSystemTrayIcon.MessageIcon.Information),
                6000,
            )
            if ephemeral:
                self._notify_hide_timer.start(EPHEMERAL_TRAY_HIDE_MS)
        except (RuntimeError, OSError, TypeError, AttributeError):
            if ephemeral:
                tray.hide()

    def evaluate_server_status(self, status: ServerStatus) -> AlertEvent | None:
        prev = self._last_server_state
        cur = status.active_state
        self._last_server_state = cur

        if cur in {"active", "activating", "reloading"}:
            self._clear_condition("server:crash")
            if not self._intentional_stop_pending and cur == "active":
                self._intentional_stop_until = 0.0
            return None

        if not self._prefs.notify_server_crash:
            return None

        now = time.monotonic()
        intentional = self._intentional_stop_pending or (now <= self._intentional_stop_until)

        if cur == "failed":
            if self._can_emit("server:crash"):
                detail = "Check Server & Live Console for crash details."
                if status.result and status.result not in {"success", "exit-code"}:
                    detail = f"Service entered failed state ({status.result}) — check Server page."
                return self._emit_alert(
                    event_key="server:crash",
                    category="server",
                    severity="critical",
                    title="Minecraft Server Failed",
                    message=detail,
                    source_page="server",
                )
        elif (
            prev == "active"
            and cur == "inactive"
            and not intentional
            and self._can_emit("server:crash")
        ):
            unit = status.unit_name or "Minecraft server unit"
            return self._emit_alert(
                event_key="server:crash",
                category="server",
                severity="warning",
                title="Minecraft Server Stopped Unexpectedly",
                message=f"{unit} transitioned from active to inactive.",
                source_page="server",
            )
        return None

    def evaluate_backup_service(self, service: BackupServiceStatus) -> AlertEvent | None:
        failed = (
            service.active_state == "failed"
            or (service.exec_main_status not in {"", "0"})
            or (service.result not in {"", "success"})
        )
        if not failed:
            self._clear_condition("backup:failed")
            self._last_failed_backup_sig = None
            return None

        if not self._prefs.notify_backup_failure:
            return None

        sig = f"{service.last_execution}|{service.exec_main_status}|{service.result}"
        if sig != self._last_failed_backup_sig:
            self._clear_condition("backup:failed")
            self._last_failed_backup_sig = sig
        if self._can_emit("backup:failed"):
            unit = service.unit_name or "Backup service"
            return self._emit_alert(
                event_key="backup:failed",
                category="backup",
                severity="critical",
                title="Automated Backup Failed",
                message=f"{unit} reported a failure — check the Backups page.",
                source_page="backups",
            )
        return None

    def evaluate_backup_inventory(self, inventory: BackupInventory) -> AlertEvent | None:
        if not inventory.recent_runs:
            self._clear_condition("backup:run_failed")
            self._last_failed_backup_run_sig = None
            return None

        latest = inventory.recent_runs[0]
        if latest.status == "Failed":
            if not self._prefs.notify_backup_failure:
                return None
            sig = f"{latest.timestamp}|{latest.status}|{latest.summary}"
            if sig != self._last_failed_backup_run_sig:
                self._clear_condition("backup:run_failed")
                self._last_failed_backup_run_sig = sig
            if self._can_emit("backup:run_failed"):
                return self._emit_alert(
                    event_key="backup:run_failed",
                    category="backup",
                    severity="critical",
                    title="Backup Run Reported Error",
                    message="Latest backup run did not complete cleanly — inspect Backups.",
                    source_page="backups",
                )
            return None

        self._clear_condition("backup:run_failed")
        self._last_failed_backup_run_sig = None
        return None

    def evaluate_disk_space(
        self,
        storage: StorageStatus | None = None,
        backup_available_bytes: int | None = None,
    ) -> AlertEvent | None:
        avail = (
            storage.available_bytes
            if storage is not None and storage.available_bytes is not None
            else backup_available_bytes
        )
        if avail is None:
            return None

        if avail >= LOW_DISK_THRESHOLD_BYTES:
            self._clear_condition("storage:low_disk")
            return None

        if not self._prefs.notify_low_disk:
            return None

        if self._can_emit("storage:low_disk", allow_repeat_after_cooldown=True):
            gib = avail / (1024 ** 3)
            return self._emit_alert(
                event_key="storage:low_disk",
                category="storage",
                severity="warning" if gib >= 1.5 else "critical",
                title="Low Disk Space Warning",
                message=f"Less than 5.00 GiB free ({gib:.2f} GiB available) — check Storage & Backups.",
                source_page="storage",
            )
        return None

    def evaluate_remote_access(self, assessment: RemoteAccessAssessment) -> AlertEvent | None:
        if (
            assessment.state == RemoteAccessState.PUBLIC_EXPOSURE_DETECTED
            or assessment.public_exposure_detected
        ):
            self._clear_condition("network:lan_exposure")
            if self._prefs.notify_exposure and self._can_emit(
                "network:public_exposure", allow_repeat_after_cooldown=True
            ):
                return self._emit_alert(
                    event_key="network:public_exposure",
                    category="network",
                    severity="critical",
                    title="Public Tailscale Funnel Detected",
                    message="Tailscale Funnel / public exposure detected — check Network page immediately.",
                    source_page="network",
                )
            return None

        self._clear_condition("network:public_exposure")
        if (
            assessment.state == RemoteAccessState.POTENTIAL_LAN_EXPOSURE
            or assessment.lan_exposure_risk
        ):
            if self._prefs.notify_exposure and self._can_emit(
                "network:lan_exposure", allow_repeat_after_cooldown=True
            ):
                return self._emit_alert(
                    event_key="network:lan_exposure",
                    category="network",
                    severity="critical",
                    title="Potential LAN Exposure Detected",
                    message="Minecraft bind is not restricted to 127.0.0.1 — check Network page.",
                    source_page="network",
                )
            return None

        self._clear_condition("network:lan_exposure")
        return None

    def evaluate_overload_incident(self, incident: OverloadIncident) -> AlertEvent | None:
        if not self._prefs.notify_overload:
            return None
        sev: AlertSeverity = (
            "critical" if incident.severity == OverloadSeverity.CRITICAL else "warning"
        )
        key = f"perf:overload:{incident.metric}"
        if self._can_emit(key, allow_repeat_after_cooldown=True):
            return self._emit_alert(
                event_key=key,
                category="performance",
                severity=sev,
                title="Server Resource Overload",
                message=incident.summary,
                source_page="performance",
                timestamp=incident.updated_at or incident.started_at,
            )
        return None

    def clear_overload_conditions(self) -> None:
        for k in list(self._active_conditions):
            if k.startswith("perf:overload:"):
                self._active_conditions.discard(k)

    def cleanup(self) -> None:
        self.teardown_tray()
