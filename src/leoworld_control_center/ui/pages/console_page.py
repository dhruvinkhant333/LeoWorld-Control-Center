from collections import deque

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from leoworld_control_center import __version__
from leoworld_control_center.ui.components import Card, InfoBanner, StatusBadge
from leoworld_control_center.ui.pages.base import BasePage


class ConsolePage(BasePage):
    """Read-only live systemd journal viewer for leoworld-26.4.service."""

    reload_requested = Signal()
    follow_toggled = Signal(bool)

    def __init__(self, max_lines: int = 500, parent=None):
        super().__init__(
            "Live Console",
            "Read-only systemd journal stream (`journalctl --user -u leoworld-26.4.service`).",
            parent,
        )

        self._max_lines = max(50, max_lines)
        self._buffer: deque[str] = deque(maxlen=self._max_lines)
        self._paused_queue: list[str] = []
        self._paused = False
        self._following = False
        self._search_text = ""

        self.stream_badge = StatusBadge("Stopped", "neutral")
        self.header.add_action(self.stream_badge)

        self.notice_banner = InfoBanner(
            "Read-only journal viewer: server input and administrative console "
            f"commands are disabled in v{__version__}.",
            "info",
        )
        self.page_layout.addWidget(self.notice_banner)

        viewer_card = Card("JOURNAL OUTPUT")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.follow_button = QPushButton("Follow Live")
        self.follow_button.setCheckable(True)
        self.follow_button.setAccessibleName("Follow live console logs")
        self.follow_button.setAccessibleDescription(
            "Toggle live streaming of new systemd journal lines."
        )
        self.follow_button.clicked.connect(self._on_follow_clicked)

        self.pause_button = QPushButton("Pause")
        self.pause_button.setCheckable(True)
        self.pause_button.setAccessibleName("Pause console output")
        self.pause_button.setAccessibleDescription(
            "Pause appending incoming log lines to the visible viewer without stopping the stream."
        )
        self.pause_button.clicked.connect(self._on_pause_clicked)

        self.reload_button = QPushButton("Reload History")
        self.reload_button.setAccessibleName("Reload journal history")
        self.reload_button.setAccessibleDescription(
            "Fetch recent read-only journal history lines from systemd."
        )
        self.reload_button.clicked.connect(self.reload_requested.emit)

        self.scroll_bottom_button = QPushButton("Scroll to Latest")
        self.scroll_bottom_button.setAccessibleName("Scroll console to latest line")
        self.scroll_bottom_button.setAccessibleDescription(
            "Jump the log viewer scrollbar to the most recent buffered entry."
        )
        self.scroll_bottom_button.clicked.connect(self.scroll_to_latest)

        self.clear_button = QPushButton("Clear View")
        self.clear_button.setAccessibleName("Clear console display buffer")
        self.clear_button.setAccessibleDescription(
            "Clear only the visible console buffer without modifying systemd journal files."
        )
        self.clear_button.setToolTip("Clears only the visible UI buffer; never touches journal files.")
        self.clear_button.clicked.connect(self.clear_view)

        toolbar.addWidget(self.follow_button)
        toolbar.addWidget(self.pause_button)
        toolbar.addWidget(self.reload_button)
        toolbar.addWidget(self.scroll_bottom_button)
        toolbar.addWidget(self.clear_button)
        toolbar.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setAccessibleName("Filter live console logs")
        self.search_input.setAccessibleDescription(
            "Case-insensitive text filter applied to buffered console log lines."
        )
        self.search_input.setPlaceholderText("Filter visible logs...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMaximumWidth(260)
        self.search_input.textChanged.connect(self._on_search_changed)
        toolbar.addWidget(self.search_input)

        viewer_card.body_layout.addLayout(toolbar)

        self.log_output = QPlainTextEdit()
        self.log_output.setObjectName("logViewer")
        self.log_output.setAccessibleName("Server journal log output")
        self.log_output.setAccessibleDescription(
            "Read-only systemd journal viewer for the managed Minecraft server."
        )
        self.log_output.setReadOnly(True)
        self.log_output.setMinimumHeight(380)
        self.log_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_output.setMaximumBlockCount(self._max_lines)
        viewer_card.body_layout.addWidget(self.log_output, 1)

        footer = QHBoxLayout()
        self.count_label = QLabel("0 lines buffered")
        self.count_label.setObjectName("muted")
        footer.addWidget(self.count_label)
        footer.addStretch()
        viewer_card.body_layout.addLayout(footer)

        # Make the viewer card expand with available height.
        self.page_layout.addWidget(viewer_card, 1)

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def buffered_lines(self) -> list[str]:
        return list(self._buffer)

    def apply_preferences(self, max_lines: int, wrap_lines: bool) -> None:
        self._max_lines = max(50, max_lines)
        old_lines = list(self._buffer)
        self._buffer = deque(old_lines[-self._max_lines :], maxlen=self._max_lines)
        self.log_output.setMaximumBlockCount(self._max_lines)
        self.log_output.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if wrap_lines
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self._render_visible_lines()

    def set_follow_active(self, active: bool) -> None:
        self._following = active
        self.follow_button.setChecked(active)
        self.follow_button.setText("Stop Follow" if active else "Follow Live")
        self._update_stream_badge()

    def _on_follow_clicked(self, checked: bool) -> None:
        self.follow_toggled.emit(checked)

    def _on_pause_clicked(self, checked: bool) -> None:
        self.set_paused(checked)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.pause_button.setChecked(paused)
        self.pause_button.setText("Resume" if paused else "Pause")
        if not paused and self._paused_queue:
            queued = self._paused_queue
            self._paused_queue = []
            self.append_lines(queued)
        self._update_stream_badge()

    def _update_stream_badge(self) -> None:
        if self._paused:
            self.stream_badge.set_state("Paused", "warning")
        elif self._following:
            self.stream_badge.set_state("Following", "success")
        else:
            self.stream_badge.set_state("Snapshot", "neutral")

    def set_history(self, lines: list[str]) -> None:
        self._buffer.clear()
        self._paused_queue.clear()
        for line in lines[-self._max_lines :]:
            self._buffer.append(line)
        self._render_visible_lines()
        self.scroll_to_latest()

    def append_lines(self, lines: list[str]) -> None:
        if not lines:
            return
        if self._paused:
            self._paused_queue.extend(lines)
            if len(self._paused_queue) > self._max_lines:
                self._paused_queue = self._paused_queue[-self._max_lines :]
            self._update_count_label()
            return

        scrollbar = self.log_output.verticalScrollBar()
        at_bottom = scrollbar.value() >= max(0, scrollbar.maximum() - 4)

        needle = self._search_text.lower()
        for line in lines:
            self._buffer.append(line)
            if not needle or needle in line.lower():
                self.log_output.appendPlainText(line)

        self._update_count_label()
        if at_bottom:
            self.scroll_to_latest()

    def clear_view(self) -> None:
        self._buffer.clear()
        self._paused_queue.clear()
        self.log_output.clear()
        self._update_count_label()

    def scroll_to_latest(self) -> None:
        scrollbar = self.log_output.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip()
        self._render_visible_lines()

    def _render_visible_lines(self) -> None:
        needle = self._search_text.lower()
        if needle:
            filtered = [line for line in self._buffer if needle in line.lower()]
        else:
            filtered = list(self._buffer)

        self.log_output.setPlainText("\n".join(filtered))
        self._update_count_label(len(filtered))

    def _update_count_label(self, visible_count: int | None = None) -> None:
        total = len(self._buffer)
        if visible_count is None:
            if self._search_text:
                needle = self._search_text.lower()
                visible_count = sum(1 for line in self._buffer if needle in line.lower())
            else:
                visible_count = total

        parts = [f"{visible_count} shown / {total} buffered (max {self._max_lines})"]
        if self._paused and self._paused_queue:
            parts.append(f"{len(self._paused_queue)} new lines held while paused")
        self.count_label.setText("  ·  ".join(parts))
