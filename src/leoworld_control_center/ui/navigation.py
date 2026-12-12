from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from leoworld_control_center import __version__

NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("overview", "Overview", "Dashboard summary of server and host health"),
    ("server", "Server", "Systemd service details and guarded server controls"),
    ("performance", "Performance", "Resource telemetry, history trends, and overload alerts"),
    ("console", "Live Console", "Read-only systemd journal viewer"),
    ("players", "Players", "Read-only online players, whitelist, operators, and UUID checks"),
    ("backups", "Backups", "Automated backup schedule and snapshot inventory"),
    ("restore", "Restore", "Read-only backup inspection and restore preview"),
    ("storage", "Storage", "Read-only filesystem, Btrfs, and backup usage"),
    ("network", "Network", "Read-only Tailscale and local port diagnostics"),
    ("settings", "Settings", "Application preferences and diagnostics"),
)


class SidebarNav(QFrame):
    """Accessible keyboard-navigable sidebar for switching application pages."""

    page_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(216)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 24, 16, 18)
        layout.setSpacing(4)

        brand = QLabel("LEOWORLD")
        brand.setObjectName("brand")
        layout.addWidget(brand)

        subtitle = QLabel("CONTROL CENTER")
        subtitle.setObjectName("brandSubtitle")
        layout.addWidget(subtitle)
        layout.addSpacing(24)

        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}

        for index, (key, label, description) in enumerate(NAV_ITEMS, start=1):
            btn = QPushButton(label)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setAccessibleName(label)
            btn.setAccessibleDescription(description)
            shortcut_hint = (
                f"Alt+{index}" if index <= 9 else ("Alt+0" if index == 10 else "")
            )
            btn.setToolTip(
                f"{description} ({shortcut_hint})" if shortcut_hint else description
            )
            btn.clicked.connect(lambda _checked=False, k=key: self._on_clicked(k))

            self._button_group.addButton(btn)
            self._buttons[key] = btn
            layout.addWidget(btn)

        layout.addStretch()

        version_label = QLabel(f"LeoWorld CC  ·  v{__version__}")
        version_label.setObjectName("muted")
        layout.addWidget(version_label)

        mode_label = QLabel("systemd user · local-first")
        mode_label.setObjectName("brandSubtitle")
        layout.addWidget(mode_label)

        self.set_current_page("overview")

    def _on_clicked(self, key: str) -> None:
        self.page_selected.emit(key)

    def set_current_page(self, key: str) -> None:
        button = self._buttons.get(key)
        if button is not None:
            button.setChecked(True)

    def button_for(self, key: str) -> QPushButton | None:
        return self._buttons.get(key)
