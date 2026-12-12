from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePalette:
    name: str
    label: str
    canvas: str
    sidebar: str
    card: str
    elevated: str
    input_bg: str
    border: str
    border_subtle: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_subtle: str
    success: str
    success_bg: str
    warning: str
    warning_bg: str
    danger: str
    danger_bg: str


THEMES: dict[str, ThemePalette] = {
    "obsidian": ThemePalette(
        name="obsidian",
        label="Obsidian Dark",
        canvas="#121418",
        sidebar="#0d0f12",
        card="#191c22",
        elevated="#21252d",
        input_bg="#14171c",
        border="#2b313c",
        border_subtle="#222730",
        text_primary="#e9edf4",
        text_secondary="#a5adbc",
        text_muted="#737b8c",
        accent="#4f8ff7",
        accent_hover="#639df9",
        accent_subtle="rgba(79, 143, 247, 0.14)",
        success="#3fb984",
        success_bg="rgba(63, 185, 132, 0.14)",
        warning="#d99b38",
        warning_bg="rgba(217, 155, 56, 0.14)",
        danger="#e05c65",
        danger_bg="rgba(224, 92, 101, 0.15)",
    ),
    "slate": ThemePalette(
        name="slate",
        label="Slate Dark",
        canvas="#151921",
        sidebar="#10131a",
        card="#1d222d",
        elevated="#252c3a",
        input_bg="#161a23",
        border="#30394a",
        border_subtle="#262d3b",
        text_primary="#edf1f7",
        text_secondary="#aab3c4",
        text_muted="#798396",
        accent="#5e97f6",
        accent_hover="#74a6f8",
        accent_subtle="rgba(94, 151, 246, 0.16)",
        success="#45c48c",
        success_bg="rgba(69, 196, 140, 0.15)",
        warning="#e0a444",
        warning_bg="rgba(224, 164, 68, 0.15)",
        danger="#e46871",
        danger_bg="rgba(228, 104, 113, 0.16)",
    ),
}


def get_palette(theme_name: str) -> ThemePalette:
    return THEMES.get(theme_name, THEMES["obsidian"])


def build_stylesheet(theme_name: str = "obsidian") -> str:
    p = get_palette(theme_name)
    return f"""
        QMainWindow, QDialog {{
            background-color: {p.canvas};
            color: {p.text_primary};
            font-family: "Inter", "Noto Sans", sans-serif;
            font-size: 13px;
        }}

        #centralWidget, #pageHost, #scrollArea, #scrollViewport, #pageCanvas {{
            background-color: {p.canvas};
            color: {p.text_primary};
            border: none;
        }}

        QLabel {{
            background-color: transparent;
            border: none;
            color: {p.text_primary};
        }}

        QLabel#brand {{
            font-size: 17px;
            font-weight: 700;
            letter-spacing: 2px;
            color: {p.text_primary};
        }}

        QLabel#brandSubtitle {{
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 1.4px;
            color: {p.text_muted};
        }}

        QLabel#pageTitle {{
            font-size: 24px;
            font-weight: 650;
            color: {p.text_primary};
        }}

        QLabel#pageSubtitle {{
            font-size: 13px;
            color: {p.text_secondary};
        }}

        QLabel#cardHeading {{
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.9px;
            color: {p.text_muted};
        }}

        QLabel#metric {{
            font-size: 22px;
            font-weight: 650;
            color: {p.text_primary};
        }}

        QLabel#metricSmall {{
            font-size: 17px;
            font-weight: 600;
            color: {p.text_primary};
        }}

        QLabel#muted {{
            color: {p.text_secondary};
        }}

        QLabel#kvKey {{
            color: {p.text_secondary};
            font-weight: 500;
        }}

        QLabel#kvValue {{
            color: {p.text_primary};
            font-weight: 500;
        }}

        QFrame#sidebar {{
            background-color: {p.sidebar};
            border-right: 1px solid {p.border_subtle};
        }}

        QPushButton#navButton {{
            background-color: transparent;
            border: 1px solid transparent;
            border-left: 3px solid transparent;
            border-radius: 6px;
            color: {p.text_secondary};
            text-align: left;
            padding: 9px 12px;
            font-size: 13px;
            font-weight: 500;
        }}

        QPushButton#navButton:hover {{
            background-color: {p.card};
            color: {p.text_primary};
        }}

        QPushButton#navButton:checked {{
            background-color: {p.elevated};
            border: 1px solid {p.border};
            border-left: 3px solid {p.accent};
            color: {p.text_primary};
            font-weight: 600;
        }}

        QPushButton#navButton:focus {{
            border: 1px solid {p.accent};
        }}

        QFrame#card {{
            background-color: {p.card};
            border: 1px solid {p.border};
            border-radius: 10px;
        }}

        QFrame#metricTile {{
            background-color: {p.elevated};
            border: 1px solid {p.border_subtle};
            border-radius: 8px;
        }}

        QLabel#statusBadge {{
            border-radius: 10px;
            padding: 3px 10px;
            font-size: 11px;
            font-weight: 600;
        }}

        QLabel#statusBadge[tone="neutral"] {{
            background-color: {p.elevated};
            border: 1px solid {p.border};
            color: {p.text_secondary};
        }}

        QLabel#statusBadge[tone="info"] {{
            background-color: {p.accent_subtle};
            border: 1px solid {p.accent};
            color: {p.accent};
        }}

        QLabel#statusBadge[tone="success"] {{
            background-color: {p.success_bg};
            border: 1px solid {p.success};
            color: {p.success};
        }}

        QLabel#statusBadge[tone="warning"] {{
            background-color: {p.warning_bg};
            border: 1px solid {p.warning};
            color: {p.warning};
        }}

        QLabel#statusBadge[tone="danger"] {{
            background-color: {p.danger_bg};
            border: 1px solid {p.danger};
            color: {p.danger};
        }}

        QFrame#infoBanner {{
            border-radius: 8px;
            padding: 2px;
        }}

        QFrame#infoBanner[tone="info"] {{
            background-color: {p.accent_subtle};
            border: 1px solid {p.accent};
        }}

        QFrame#infoBanner[tone="warning"] {{
            background-color: {p.warning_bg};
            border: 1px solid {p.warning};
        }}

        QFrame#infoBanner[tone="danger"] {{
            background-color: {p.danger_bg};
            border: 1px solid {p.danger};
        }}

        QFrame#infoBanner[tone="success"] {{
            background-color: {p.success_bg};
            border: 1px solid {p.success};
        }}

        QPushButton {{
            background-color: {p.elevated};
            border: 1px solid {p.border};
            border-radius: 6px;
            color: {p.text_primary};
            padding: 8px 15px;
            font-weight: 500;
        }}

        QPushButton:hover {{
            background-color: {p.border};
        }}

        QPushButton:pressed {{
            background-color: {p.card};
        }}

        QPushButton:focus {{
            border: 1px solid {p.accent};
        }}

        QPushButton:disabled {{
            background-color: {p.card};
            border-color: {p.border_subtle};
            color: {p.text_muted};
        }}

        QPushButton[variant="primary"] {{
            background-color: {p.accent};
            border-color: {p.accent};
            color: #ffffff;
            font-weight: 600;
        }}

        QPushButton[variant="primary"]:hover {{
            background-color: {p.accent_hover};
            border-color: {p.accent_hover};
        }}

        QPushButton[variant="primary"]:disabled {{
            background-color: {p.elevated};
            border-color: {p.border_subtle};
            color: {p.text_muted};
        }}

        QPushButton[variant="danger"] {{
            background-color: {p.danger_bg};
            border-color: {p.danger};
            color: {p.danger};
            font-weight: 600;
        }}

        QPushButton[variant="danger"]:hover {{
            background-color: {p.danger};
            color: #ffffff;
        }}

        QPushButton[variant="danger"]:disabled {{
            background-color: {p.card};
            border-color: {p.border_subtle};
            color: {p.text_muted};
        }}

        QPushButton:checked {{
            background-color: {p.accent_subtle};
            border-color: {p.accent};
            color: {p.text_primary};
        }}

        QLineEdit, QComboBox {{
            background-color: {p.input_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
            color: {p.text_primary};
            padding: 7px 10px;
            min-height: 20px;
        }}

        QLineEdit:focus, QComboBox:focus {{
            border-color: {p.accent};
        }}

        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}

        QComboBox QAbstractItemView {{
            background-color: {p.card};
            border: 1px solid {p.border};
            color: {p.text_primary};
            selection-background-color: {p.elevated};
        }}

        QCheckBox {{
            background-color: transparent;
            color: {p.text_primary};
            spacing: 8px;
        }}

        QPlainTextEdit#logViewer {{
            background-color: {p.input_bg};
            border: 1px solid {p.border};
            border-radius: 8px;
            color: {p.text_primary};
            font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
            font-size: 12px;
            padding: 10px;
            selection-background-color: {p.accent_subtle};
        }}

        QTableWidget {{
            background-color: {p.input_bg};
            alternate-background-color: {p.card};
            border: 1px solid {p.border};
            border-radius: 8px;
            color: {p.text_primary};
            gridline-color: {p.border_subtle};
            selection-background-color: {p.accent_subtle};
            selection-color: {p.text_primary};
        }}

        QTableWidget::item {{
            padding: 6px 10px;
            border-bottom: 1px solid {p.border_subtle};
        }}

        QHeaderView::section {{
            background-color: {p.elevated};
            color: {p.text_secondary};
            border: none;
            border-bottom: 1px solid {p.border};
            padding: 7px 10px;
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
        }}

        QProgressBar {{
            background-color: {p.input_bg};
            border: 1px solid {p.border};
            border-radius: 6px;
            height: 14px;
            text-align: center;
            color: {p.text_primary};
            font-size: 11px;
        }}

        QProgressBar::chunk {{
            background-color: {p.accent};
            border-radius: 5px;
        }}

        QStatusBar {{
            background-color: {p.sidebar};
            border-top: 1px solid {p.border_subtle};
            color: {p.text_secondary};
            padding: 3px 12px;
        }}

        QStatusBar::item {{
            border: none;
        }}

        QScrollBar:vertical {{
            background: transparent;
            width: 10px;
            margin: 2px;
        }}

        QScrollBar::handle:vertical {{
            background: {p.border};
            border-radius: 4px;
            min-height: 24px;
        }}

        QScrollBar::handle:vertical:hover {{
            background: {p.text_muted};
        }}

        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
            height: 0px;
        }}

        QScrollBar:horizontal {{
            background: transparent;
            height: 10px;
            margin: 2px;
        }}

        QScrollBar::handle:horizontal {{
            background: {p.border};
            border-radius: 4px;
            min-width: 24px;
        }}

        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
            width: 0px;
        }}
    """
