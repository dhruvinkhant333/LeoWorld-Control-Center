from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget


def systemd_tone(active_state: str) -> str:
    """Map a systemd ActiveState string to a semantic UI badge tone."""
    normalized = (active_state or "").strip().lower()
    if normalized == "active":
        return "success"
    if normalized in {"activating", "deactivating", "reloading"}:
        return "warning"
    if normalized == "failed":
        return "danger"
    return "neutral"


def configure_readonly_table(table: QTableWidget, headers: list[str]) -> None:
    """Apply consistent read-only table configuration across pages."""
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    table.verticalHeader().setVisible(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if headers:
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(headers)):
            header.setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
