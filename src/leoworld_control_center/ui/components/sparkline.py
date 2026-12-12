from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class TrendChartWidget(QWidget):
    """Lightweight read-only QPainter trend chart supporting None gaps and thresholds."""

    def __init__(
        self,
        unit: str = "",
        accent_color: str = "#4f8ff7",
        warn_color: str = "#d99b38",
        crit_color: str = "#e05c65",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._unit = unit
        self._accent = QColor(accent_color)
        self._warn_color = QColor(warn_color)
        self._crit_color = QColor(crit_color)
        self._values: tuple[float | None, ...] = ()
        self._warn_threshold: float | None = None
        self._crit_threshold: float | None = None
        self._empty_text = "No samples recorded yet"

        self.setMinimumHeight(130)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_series(
        self,
        values: tuple[float | None, ...],
        warn_threshold: float | None = None,
        crit_threshold: float | None = None,
        empty_text: str = "No samples recorded yet",
    ) -> None:
        self._values = tuple(values)
        self._warn_threshold = warn_threshold
        self._crit_threshold = crit_threshold
        self._empty_text = empty_text
        self.update()

    def set_palette_colors(
        self, accent: str, warn: str, crit: str
    ) -> None:
        self._accent = QColor(accent)
        self._warn_color = QColor(warn)
        self._crit_color = QColor(crit)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = self.rect().adjusted(8, 10, -8, -10)
        if rect.width() <= 20 or rect.height() <= 20:
            return

        # Subtle baseline frame
        grid_color = QColor(255, 255, 255, 22)
        painter.setPen(QPen(grid_color, 1))
        for frac in (0.0, 0.5, 1.0):
            y = rect.top() + frac * rect.height()
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        numeric = [v for v in self._values if v is not None]
        if not numeric:
            painter.setPen(QColor("#798396"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._empty_text)
            return

        y_candidates = list(numeric)
        if self._warn_threshold is not None:
            y_candidates.append(self._warn_threshold)
        if self._crit_threshold is not None:
            y_candidates.append(self._crit_threshold)

        y_min = 0.0
        y_max = max(y_candidates) * 1.1
        if y_max <= y_min:
            y_max = 10.0

        def map_y(val: float) -> float:
            ratio = (val - y_min) / (y_max - y_min)
            ratio = max(0.0, min(1.0, ratio))
            return rect.bottom() - ratio * rect.height()

        # Draw threshold reference lines
        for thresh, color in (
            (self._warn_threshold, self._warn_color),
            (self._crit_threshold, self._crit_color),
        ):
            if thresh is not None:
                ty = map_y(thresh)
                pen = QPen(color, 1, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawLine(
                    QPointF(rect.left(), ty), QPointF(rect.right(), ty)
                )

        n = len(self._values)
        step_x = rect.width() / max(1, n - 1) if n > 1 else 0.0

        # Build broken segments across None gaps (never fabricate 0 for missing data)
        segments: list[list[QPointF]] = []
        current: list[QPointF] = []
        for idx, val in enumerate(self._values):
            if val is None:
                if current:
                    segments.append(current)
                    current = []
                continue
            x = rect.left() + (idx * step_x if n > 1 else rect.width() * 0.5)
            y = map_y(val)
            current.append(QPointF(x, y))
        if current:
            segments.append(current)

        fill_color = QColor(self._accent)
        fill_color.setAlpha(42)

        line_pen = QPen(self._accent, 2)
        for seg in segments:
            if len(seg) == 1:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._accent)
                painter.drawEllipse(seg[0], 3.0, 3.0)
                continue

            line_path = QPainterPath()
            line_path.moveTo(seg[0])
            for pt in seg[1:]:
                line_path.lineTo(pt)

            area_path = QPainterPath(line_path)
            area_path.lineTo(QPointF(seg[-1].x(), rect.bottom()))
            area_path.lineTo(QPointF(seg[0].x(), rect.bottom()))
            area_path.closeSubpath()

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill_color)
            painter.drawPath(area_path)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(line_pen)
            painter.drawPath(line_path)
