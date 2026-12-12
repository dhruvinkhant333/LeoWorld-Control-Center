from dataclasses import dataclass
from typing import Literal

AlertSeverity = Literal["info", "warning", "critical"]
AlertCategory = Literal["server", "backup", "storage", "network", "performance"]


@dataclass(frozen=True)
class AlertEvent:
    """Sanitized read-only desktop/in-app alert derived from monitoring state."""

    event_key: str
    category: AlertCategory
    severity: AlertSeverity
    title: str
    message: str
    timestamp: str
    source_page: str = "overview"


@dataclass(frozen=True)
class NotificationPreferences:
    """User preferences governing desktop alerts, cooldowns, and tray icon."""

    desktop_notifications_enabled: bool = True
    tray_icon_enabled: bool = False
    cooldown_seconds: int = 300
    notify_server_crash: bool = True
    notify_backup_failure: bool = True
    notify_low_disk: bool = True
    notify_exposure: bool = True
    notify_overload: bool = True
