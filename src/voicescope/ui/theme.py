"""Central colour palette and Qt stylesheet."""

from __future__ import annotations

from pathlib import Path

BG = "#0B0F17"
BG_ALT = "#0E1420"
SURFACE = "#131A26"
SURFACE_ALT = "#182131"
SURFACE_HOVER = "#1E293B"
BORDER = "#243044"
BORDER_SOFT = "#1C2636"
TEXT = "#E8EDF7"
TEXT_SOFT = "#C3CCDB"
MUTED = "#8491A8"
FAINT = "#5B677B"
ACCENT = "#5B8CFF"
ACCENT_BRIGHT = "#7AA2FF"
ACCENT_DARK = "#3F6FE8"
CYAN = "#22D3EE"
GREEN = "#34D399"
AMBER = "#FBBF24"
RED = "#F87171"
PURPLE = "#A78BFA"

FONT_FAMILY = "Segoe UI"
ASSETS = (Path(__file__).resolve().parent.parent / "assets").as_posix()
CHEVRON_DOWN = f"{ASSETS}/chevron-down.svg"
CHEVRON_UP = f"{ASSETS}/chevron-up.svg"
CHECK = f"{ASSETS}/check.svg"


def stylesheet() -> str:
    return f"""
    * {{
        font-family: "{FONT_FAMILY}", "Inter", sans-serif;
        outline: none;
    }}
    QWidget {{
        color: {TEXT};
        font-size: 13px;
    }}
    QMainWindow, QDialog {{
        background: {BG};
    }}
    QToolTip {{
        background: {SURFACE_ALT};
        color: {TEXT};
        border: 1px solid {BORDER};
        border-radius: 6px;
        padding: 6px 8px;
    }}

    /* ---------------------------------------------------------- containers */
    QFrame#Card {{
        background: {SURFACE};
        border: 1px solid {BORDER_SOFT};
        border-radius: 14px;
    }}
    QFrame#Card[final="true"] {{
        background: rgba(52, 211, 153, 0.08);
        border: 1px solid rgba(52, 211, 153, 0.55);
    }}
    QLabel#LiveText {{
        font-size: 21px;
        font-weight: 500;
        color: {TEXT};
    }}
    QFrame#Sidebar {{
        background: {BG_ALT};
        border-right: 1px solid {BORDER_SOFT};
    }}
    QFrame#Hero {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 #162034, stop:1 #121826);
        border: 1px solid {BORDER};
        border-radius: 16px;
    }}
    QFrame#Banner {{
        background: rgba(91, 140, 255, 0.10);
        border: 1px solid rgba(91, 140, 255, 0.35);
        border-radius: 10px;
    }}
    QFrame#Banner[kind="error"] {{
        background: rgba(248, 113, 113, 0.10);
        border: 1px solid rgba(248, 113, 113, 0.40);
    }}
    QFrame#Banner[kind="success"] {{
        background: rgba(52, 211, 153, 0.10);
        border: 1px solid rgba(52, 211, 153, 0.35);
    }}
    QFrame#Banner[kind="warning"] {{
        background: rgba(251, 191, 36, 0.10);
        border: 1px solid rgba(251, 191, 36, 0.38);
    }}
    QFrame#Divider {{
        background: {BORDER_SOFT};
        max-height: 1px;
        border: none;
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    /* --------------------------------------------------------------- labels */
    QLabel {{
        background: transparent;
    }}
    QLabel#Brand {{
        font-size: 19px;
        font-weight: 700;
        letter-spacing: 0.4px;
    }}
    QLabel#PageTitle {{
        font-size: 25px;
        font-weight: 700;
    }}
    QLabel#CardTitle {{
        font-size: 15px;
        font-weight: 600;
    }}
    QLabel#HeroTitle {{
        font-size: 22px;
        font-weight: 700;
    }}
    QLabel#Muted {{
        color: {MUTED};
        font-size: 12px;
    }}
    QLabel#Faint {{
        color: {FAINT};
        font-size: 11px;
    }}
    QLabel#Value {{
        color: {ACCENT_BRIGHT};
        font-weight: 600;
    }}
    QLabel#Transcript {{
        font-size: 19px;
        font-weight: 500;
        color: {TEXT};
        line-height: 1.4;
    }}
    QLabel#BigNumber {{
        font-size: 22px;
        font-weight: 700;
    }}
    QLabel#StatePill {{
        background: rgba(132, 145, 168, 0.12);
        color: {MUTED};
        border: 1px solid {BORDER};
        border-radius: 11px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#StatePill[state="listening"] {{
        background: rgba(91, 140, 255, 0.14);
        color: {ACCENT_BRIGHT};
        border-color: rgba(91, 140, 255, 0.45);
    }}
    QLabel#StatePill[state="speech"] {{
        background: rgba(34, 211, 238, 0.14);
        color: {CYAN};
        border-color: rgba(34, 211, 238, 0.45);
    }}
    QLabel#StatePill[state="recording"] {{
        background: rgba(248, 113, 113, 0.14);
        color: {RED};
        border-color: rgba(248, 113, 113, 0.45);
    }}
    QLabel#StatePill[state="checking"] {{
        background: rgba(251, 191, 36, 0.14);
        color: {AMBER};
        border-color: rgba(251, 191, 36, 0.45);
    }}
    QLabel#StatePill[state="final"] {{
        background: rgba(52, 211, 153, 0.14);
        color: {GREEN};
        border-color: rgba(52, 211, 153, 0.45);
    }}
    QLabel#StatePill[state="processing"] {{
        background: rgba(251, 191, 36, 0.14);
        color: {AMBER};
        border-color: rgba(251, 191, 36, 0.45);
    }}
    QLabel#StatePill[state="result"] {{
        background: rgba(52, 211, 153, 0.14);
        color: {GREEN};
        border-color: rgba(52, 211, 153, 0.45);
    }}
    QLabel#StatePill[state="error"] {{
        background: rgba(248, 113, 113, 0.14);
        color: {RED};
        border-color: rgba(248, 113, 113, 0.45);
    }}
    QLabel#Chip {{
        background: {SURFACE_ALT};
        color: {TEXT_SOFT};
        border: 1px solid {BORDER_SOFT};
        border-radius: 8px;
        padding: 3px 8px;
        font-size: 11px;
    }}
    QLabel#ChipAccent {{
        background: rgba(91, 140, 255, 0.14);
        color: {ACCENT_BRIGHT};
        border: 1px solid rgba(91, 140, 255, 0.30);
        border-radius: 8px;
        padding: 3px 8px;
        font-size: 11px;
    }}

    /* -------------------------------------------------------------- buttons */
    QPushButton {{
        background: {SURFACE_ALT};
        color: {TEXT};
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background: {SURFACE_HOVER};
        border-color: #31405A;
    }}
    QPushButton:pressed {{
        background: #1A2434;
    }}
    QPushButton:disabled {{
        color: {FAINT};
        background: #141B27;
        border-color: {BORDER_SOFT};
    }}
    QPushButton[variant="primary"] {{
        background: {ACCENT};
        color: #FFFFFF;
        border: 1px solid {ACCENT};
        font-weight: 600;
        padding: 9px 18px;
    }}
    QPushButton[variant="primary"]:hover {{
        background: {ACCENT_BRIGHT};
        border-color: {ACCENT_BRIGHT};
    }}
    QPushButton[variant="primary"]:pressed {{
        background: {ACCENT_DARK};
    }}
    QPushButton[variant="primary"]:disabled {{
        background: #2A3550;
        border-color: #2A3550;
        color: #7F8BA3;
    }}
    QPushButton[variant="danger"] {{
        background: rgba(248, 113, 113, 0.10);
        color: {RED};
        border: 1px solid rgba(248, 113, 113, 0.35);
    }}
    QPushButton[variant="danger"]:hover {{
        background: rgba(248, 113, 113, 0.18);
    }}
    QPushButton[variant="ghost"] {{
        background: transparent;
        border: 1px solid transparent;
        color: {MUTED};
    }}
    QPushButton[variant="ghost"]:hover {{
        background: {SURFACE_ALT};
        color: {TEXT};
    }}
    QPushButton[variant="nav"] {{
        background: transparent;
        border: none;
        border-radius: 9px;
        color: {MUTED};
        text-align: left;
        padding: 10px 14px;
        font-size: 13.5px;
        font-weight: 500;
    }}
    QPushButton[variant="nav"]:hover {{
        background: rgba(255, 255, 255, 0.035);
        color: {TEXT_SOFT};
    }}
    QPushButton[variant="nav"]:checked {{
        background: rgba(91, 140, 255, 0.13);
        color: {TEXT};
        font-weight: 600;
    }}
    QPushButton[variant="nav"]:checked:hover {{
        background: rgba(91, 140, 255, 0.17);
    }}
    QPushButton[variant="link"] {{
        background: transparent;
        border: none;
        color: {ACCENT_BRIGHT};
        padding: 2px 0;
        text-align: left;
    }}
    QPushButton[variant="link"]:hover {{
        color: #A6BEFF;
        text-decoration: underline;
    }}
    QPushButton[variant="icon"] {{
        padding: 6px 9px;
        font-size: 15px;
        border-radius: 7px;
    }}

    /* --------------------------------------------------------------- inputs */
    QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
        background: {BG_ALT};
        border: 1px solid {BORDER};
        border-radius: 7px;
        padding: 7px 10px;
        min-height: 20px;
        selection-background-color: {ACCENT};
    }}
    QComboBox {{
        padding-right: 28px;
    }}
    QSpinBox, QDoubleSpinBox {{
        padding-right: 24px;
    }}
    QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{
        border-color: #35455F;
    }}
    QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {ACCENT};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 26px;
    }}
    QComboBox::down-arrow {{
        image: url("{CHEVRON_DOWN}");
        width: 11px;
        height: 7px;
        margin-right: 9px;
    }}
    QComboBox QAbstractItemView {{
        background: {SURFACE_ALT};
        border: 1px solid {BORDER};
        selection-background-color: {ACCENT_DARK};
        padding: 4px;
        outline: none;
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 22px;
        height: 14px;
        border: none;
        background: transparent;
        margin: 3px 3px 0 0;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 22px;
        height: 14px;
        border: none;
        background: transparent;
        margin: 0 3px 3px 0;
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url("{CHEVRON_UP}");
        width: 9px;
        height: 6px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url("{CHEVRON_DOWN}");
        width: 9px;
        height: 6px;
    }}
    QCheckBox {{
        spacing: 9px;
        color: {TEXT_SOFT};
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1px solid {BORDER};
        background: {BG_ALT};
    }}
    QCheckBox::indicator:hover {{
        border-color: {ACCENT};
    }}
    QCheckBox::indicator:checked {{
        background: {ACCENT};
        border-color: {ACCENT};
        image: url("{CHECK}");
    }}
    QSlider::groove:horizontal {{
        height: 5px;
        background: {BG_ALT};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {ACCENT};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: #DCE6FF;
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
        border: 2px solid {ACCENT};
    }}
    QSlider::handle:horizontal:hover {{
        background: #FFFFFF;
    }}
    QSlider::groove:horizontal:disabled {{
        background: #1A2231;
    }}
    QProgressBar {{
        background: {BG_ALT};
        border: 1px solid {BORDER_SOFT};
        border-radius: 5px;
        height: 8px;
        text-align: center;
        color: transparent;
    }}
    QProgressBar::chunk {{
        background: {ACCENT};
        border-radius: 4px;
    }}

    /* ---------------------------------------------------------------- tables */
    QTableWidget, QListWidget {{
        background: transparent;
        border: none;
        gridline-color: {BORDER_SOFT};
        selection-background-color: rgba(91, 140, 255, 0.16);
        selection-color: {TEXT};
    }}
    QTableWidget::item, QListWidget::item {{
        padding: 6px 8px;
        border-bottom: 1px solid {BORDER_SOFT};
    }}
    QTableWidget::item:selected, QListWidget::item:selected {{
        background: rgba(91, 140, 255, 0.14);
    }}
    QHeaderView::section {{
        background: transparent;
        color: {MUTED};
        border: none;
        border-bottom: 1px solid {BORDER};
        padding: 6px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QHeaderView {{
        background: transparent;
        border: none;
    }}
    QTableCornerButton::section {{
        background: transparent;
        border: none;
    }}

    /* ------------------------------------------------------------- scrollbars */
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #2B3850;
        min-height: 30px;
        border-radius: 3px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #3A4A66;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: #2B3850;
        min-width: 30px;
        border-radius: 3px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
    }}

    /* --------------------------------------------------------------- others */
    QStatusBar {{
        background: {BG_ALT};
        color: {MUTED};
        border-top: 1px solid {BORDER_SOFT};
        font-size: 11.5px;
    }}
    QStatusBar::item {{
        border: none;
    }}
    QMenu {{
        background: {SURFACE_ALT};
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 18px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background: rgba(91, 140, 255, 0.16);
    }}
    QMessageBox {{
        background: {SURFACE};
    }}
    QMessageBox QPushButton {{
        min-width: 80px;
    }}
    QSplitter::handle {{
        background: transparent;
        width: 12px;
    }}
    """
