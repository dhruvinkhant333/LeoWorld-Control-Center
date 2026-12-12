from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from leoworld_control_center.ui.components import PageHeader


class BasePage(QWidget):
    """Scrollable page wrapper ensuring responsive layouts without clipping."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("scrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.viewport().setObjectName("scrollViewport")

        self.canvas = QWidget()
        self.canvas.setObjectName("pageCanvas")
        self.page_layout = QVBoxLayout(self.canvas)
        self.page_layout.setContentsMargins(28, 24, 28, 24)
        self.page_layout.setSpacing(18)

        self.header = PageHeader(title, subtitle)
        self.page_layout.addWidget(self.header)

        self.scroll_area.setWidget(self.canvas)
        outer.addWidget(self.scroll_area)
