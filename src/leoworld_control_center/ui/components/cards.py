from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def polish_widget(widget: QWidget) -> None:
    """Re-polish a widget so dynamic Qt stylesheet properties take effect."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class StatusBadge(QLabel):
    """Semantic pill badge for systemd, network, and infrastructure states."""

    def __init__(
        self,
        text: str = "Unknown",
        tone: str = "neutral",
        parent: QWidget | None = None,
    ):
        super().__init__(text, parent)
        self.setObjectName("statusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self.set_state(text, tone)

    def set_state(self, text: str, tone: str = "neutral") -> None:
        self.setText(text)
        self.setProperty("tone", tone)
        polish_widget(self)


class Card(QFrame):
    """Consistent elevated surface card with optional uppercase heading."""

    def __init__(
        self,
        heading: str = "",
        accessory: QWidget | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(20, 18, 20, 18)
        self.body_layout.setSpacing(12)

        if heading or accessory is not None:
            header_row = QHBoxLayout()
            header_row.setContentsMargins(0, 0, 0, 0)
            header_row.setSpacing(10)

            if heading:
                heading_label = QLabel(heading)
                heading_label.setObjectName("cardHeading")
                header_row.addWidget(heading_label)

            header_row.addStretch()

            if accessory is not None:
                header_row.addWidget(accessory)

            self.body_layout.addLayout(header_row)


class MetricTile(QFrame):
    """Compact metric display tile for summary grids."""

    def __init__(
        self,
        title: str,
        value: str = "—",
        subtitle: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("metricTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("cardHeading")

        self.value_label = QLabel(value, self)
        self.value_label.setObjectName("metricSmall")
        self.value_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("muted")
        self.subtitle_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)
        self.subtitle_label.setVisible(bool(subtitle))

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self.value_label.setText(value)
        if subtitle is not None:
            self.subtitle_label.setText(subtitle)
            self.subtitle_label.setVisible(bool(subtitle))


class InfoBanner(QFrame):
    """Subtle semantic notice banner for read-only warnings and operation status."""

    def __init__(
        self,
        text: str = "",
        tone: str = "info",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("infoBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.label)

        self.set_message(text, tone)

    def set_message(self, text: str, tone: str = "info") -> None:
        self.label.setText(text)
        self.setProperty("tone", tone)
        polish_widget(self)


class KeyValueGrid(QWidget):
    """Aligned two-column key/value grid with selectable, wrapping values."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setHorizontalSpacing(18)
        self._layout.setVerticalSpacing(8)
        self._layout.setColumnStretch(1, 1)
        self._values: dict[str, QLabel] = {}
        self._row_count = 0

    def add_row(self, key: str, label_text: str, initial: str = "—") -> QLabel:
        key_label = QLabel(label_text)
        key_label.setObjectName("kvKey")
        key_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )

        val_label = QLabel(initial)
        val_label.setObjectName("kvValue")
        val_label.setWordWrap(True)
        val_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self._layout.addWidget(key_label, self._row_count, 0)
        self._layout.addWidget(val_label, self._row_count, 1)
        self._values[key] = val_label
        self._row_count += 1
        return val_label

    def set_value(self, key: str, value: str) -> None:
        if key in self._values:
            self._values[key].setText(value or "—")


class PageHeader(QWidget):
    """Standardized page title, description, and right-aligned action strip."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("pageTitle")

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("pageSubtitle")
        self.subtitle_label.setWordWrap(True)

        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(8)

        row.addLayout(text_col, 1)
        row.addLayout(self.actions_layout)

    def add_action(self, widget: QWidget) -> None:
        self.actions_layout.addWidget(widget)
