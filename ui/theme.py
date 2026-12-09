"""
Tema visual de CoyoScan: paleta, hoja de estilos (QSS), iconos y utilidades de ventana.
"""

import logging
import os
import sys

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

# ---------------------------------------------------------------- paleta
BG = "#0f1013"          # fondo de la ventana
SURFACE = "#15171b"     # barra lateral / encabezado
CARD = "#1b1d22"        # tarjetas, tablas
CARD_ALT = "#1f2227"    # filas alternas
RAISED = "#262a31"      # botones, campos
BORDER = "#2b2f37"
BORDER_HI = "#3a3f49"
TEXT = "#eceef1"
MUTED = "#8d939e"
FAINT = "#5d636d"

ACCENT = "#ff5a36"      # rojo-naranja del logo
ACCENT_HI = "#ff7652"
ACCENT_LO = "#e2441f"
ACCENT_SOFT = "rgba(255, 90, 54, 0.14)"

SUCCESS = "#34d399"
WARNING = "#fbbf24"
DANGER = "#f87171"
INFO = "#60a5fa"

CHART_COLORS = ["#ff7a45", "#5cc8ff", "#34d399", "#fbbf24", "#c084fc", "#f472b6"]

# ---------------------------------------------------------------- iconos (Segoe Fluent Icons / MDL2)
ICON_FONT_FAMILIES = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]
ICONS = {
    "diag": "",
    "home": "",
    "warning": "",
    "gauge": "",
    "chart": "",
    "check": "",
    "camera": "",
    "flask": "",
    "chip": "",
    "terminal": "",
    "history": "",
    "save": "",
    "report": "",
    "pulse": "",
    "folder": "",
    "refresh": "",
    "car": "",
    "bolt": "",
}


def resource_path(*parts):
    """Ruta a un recurso, tanto en desarrollo como dentro del .exe de PyInstaller."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def icon_font(size_pt=12):
    families = set(QFontDatabase.families())
    for fam in ICON_FONT_FAMILIES:
        if fam in families:
            f = QFont(fam)
            f.setPointSizeF(size_pt)
            return f
    return QFont()


def ui_font_family():
    families = set(QFontDatabase.families())
    for fam in ("Segoe UI Variable Text", "Segoe UI", "Inter"):
        if fam in families:
            return fam
    return QFont().family()


def _asset_url(name):
    return resource_path("assets", name).replace("\\", "/")


def build_qss():
    font = ui_font_family()
    chevron = _asset_url("chevron-down.svg")
    chevron_up = _asset_url("chevron-up.svg")
    check = _asset_url("check.svg")
    return f"""
* {{ outline: 0; }}
QWidget {{ font-family: "{font}"; font-size: 10pt; color: {TEXT}; }}
QMainWindow, #central, #page {{ background: {BG}; }}
QStackedWidget {{ background: {BG}; }}

/* ---------- barra lateral ---------- */
#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
#brandName {{ font-size: 15pt; font-weight: 700; color: {TEXT}; }}
#brandTag {{ font-size: 8.5pt; color: {MUTED}; letter-spacing: 0.5px; }}
#navSection {{ font-size: 8pt; font-weight: 700; color: {FAINT}; letter-spacing: 1px; padding-left: 14px; }}
QListWidget#nav {{ background: transparent; border: none; padding: 0; }}
QListWidget#nav::item {{
    color: {MUTED}; padding: 7px 10px; margin: 1px 8px; border-radius: 8px; border: none;
}}
QListWidget#nav::item:hover {{ background: rgba(255,255,255,0.04); color: {TEXT}; }}
QListWidget#nav::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QPushButton#sideAction {{
    background: transparent; border: none; color: {MUTED}; text-align: left; font-weight: 400;
    padding: 8px 12px; margin: 0 8px; border-radius: 8px;
}}
QPushButton#sideAction:hover {{ background: rgba(255,255,255,0.04); color: {TEXT}; }}
QPushButton#sideAction:checked {{ color: {ACCENT_HI}; }}

/* ---------- encabezado ---------- */
#header {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
#pageTitle {{ font-size: 17pt; font-weight: 700; }}
#pageSubtitle {{ color: {MUTED}; }}
#chip {{
    background: {RAISED}; border: 1px solid {BORDER}; border-radius: 13px;
    padding: 4px 12px; color: {MUTED}; font-weight: 600; font-size: 9pt;
}}
#chip[tone="ok"] {{ color: {SUCCESS}; border-color: rgba(52,211,153,0.35); background: rgba(52,211,153,0.08); }}
#chip[tone="bad"] {{ color: {DANGER}; border-color: rgba(248,113,113,0.35); background: rgba(248,113,113,0.08); }}
#chip[tone="busy"] {{ color: {WARNING}; border-color: rgba(251,191,36,0.35); background: rgba(251,191,36,0.08); }}

/* ---------- tarjetas ---------- */
#card, QGroupBox {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px;
}}
QGroupBox {{ margin-top: 0; padding: 38px 10px 10px 10px; font-weight: 600; }}
QGroupBox::title {{
    subcontrol-origin: padding; subcontrol-position: top left;
    left: 14px; top: 12px; color: {MUTED}; font-size: 9pt; font-weight: 700;
}}
#card[current="true"] {{ border: 1px solid {ACCENT}; }}
#statLabel {{ color: {MUTED}; font-size: 9pt; font-weight: 600; }}
#statValue {{ font-size: 20pt; font-weight: 700; }}
#statSub {{ color: {MUTED}; font-size: 9pt; }}
#hint {{ color: {MUTED}; }}

/* ---------- botones ---------- */
QPushButton {{
    background: {RAISED}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 7px 14px; color: {TEXT}; font-weight: 600;
}}
QPushButton:hover {{ background: #2d323a; border-color: {BORDER_HI}; }}
QPushButton:pressed {{ background: #22262c; }}
QPushButton:disabled {{ color: {FAINT}; background: #1d2025; border-color: {BORDER}; }}
QPushButton:checked {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; color: {ACCENT_HI}; }}
QPushButton[variant="primary"] {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; }}
QPushButton[variant="primary"]:hover {{ background: {ACCENT_HI}; border-color: {ACCENT_HI}; }}
QPushButton[variant="primary"]:pressed {{ background: {ACCENT_LO}; }}
QPushButton[variant="primary"]:disabled {{ background: #5a2c22; border-color: #5a2c22; color: #c9a59c; }}
QPushButton[variant="primary"]:checked {{ background: {ACCENT_LO}; color: white; }}
QPushButton[variant="danger"] {{ background: transparent; border: 1px solid rgba(248,113,113,0.5); color: {DANGER}; }}
QPushButton[variant="danger"]:hover {{ background: rgba(248,113,113,0.10); }}
QPushButton[variant="danger"]:checked {{ background: rgba(248,113,113,0.16); border-color: {DANGER}; color: {DANGER}; }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; color: {MUTED}; }}
QPushButton[variant="ghost"]:hover {{ background: rgba(255,255,255,0.05); color: {TEXT}; }}
QPushButton#iconButton {{ padding: 6px; min-width: 22px; }}

/* ---------- campos ---------- */
QComboBox, QLineEdit, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: #121418; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 6px 10px; selection-background-color: {ACCENT}; selection-color: white;
}}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{ border-color: {BORDER_HI}; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {{ color: {FAINT}; background: #15171b; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {CARD}; border: 1px solid {BORDER_HI}; border-radius: 8px; padding: 4px;
    selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; outline: 0;
}}
QComboBox QAbstractItemView::item {{ padding: 6px 8px; border-radius: 6px; min-height: 22px; }}
QSpinBox {{ padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 20px; background: transparent; }}
QSpinBox::up-arrow {{ image: url("{chevron_up}"); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url("{chevron}"); width: 10px; height: 10px; }}
QPlainTextEdit#console, QLineEdit#console {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 9.5pt; background: #0c0d10; }}

/* ---------- casillas ---------- */
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTableView::indicator {{
    width: 16px; height: 16px; border-radius: 5px; border: 1px solid {BORDER_HI}; background: #121418;
}}
QCheckBox::indicator:hover, QTableView::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT}; image: url("{check}");
}}

/* ---------- tablas ---------- */
QTableView, QTableWidget, QListWidget, QTreeView {{
    background: {CARD}; alternate-background-color: {CARD_ALT};
    border: 1px solid {BORDER}; border-radius: 10px; gridline-color: transparent;
    selection-background-color: rgba(255, 90, 54, 0.20); selection-color: {TEXT};
}}
QTableView::item {{ padding: 0 8px; border: none; }}
QTableView::item:hover {{ background: rgba(255,255,255,0.03); }}
QGroupBox QTableView, QGroupBox QTableWidget, QGroupBox QListWidget {{ border: none; border-radius: 0; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: {CARD}; color: {MUTED}; font-size: 9pt; font-weight: 700;
    padding: 9px 8px; border: none; border-bottom: 1px solid {BORDER};
}}
QTableCornerButton::section {{ background: {CARD}; border: none; }}

/* ---------- barras de desplazamiento ---------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle {{ background: #3a3f48; border-radius: 3px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: #4b515c; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------- varios ---------- */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QSplitter::handle:vertical {{ height: 10px; }}
QStatusBar {{ background: {SURFACE}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 2px 6px; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER_HI}; border-radius: 6px; padding: 6px 8px; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_HI}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QDockWidget {{ color: {MUTED}; font-weight: 600; }}
QDockWidget::title {{ background: {SURFACE}; padding: 8px 12px; border-top: 1px solid {BORDER}; }}
QProgressBar {{ background: {RAISED}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QMessageBox, QInputDialog, QDialog {{ background: {SURFACE}; }}
"""


def apply_theme(app):
    app.setStyle("Fusion")
    p = QPalette()
    p.setColor(QPalette.Window, QColor(BG))
    p.setColor(QPalette.WindowText, QColor(TEXT))
    p.setColor(QPalette.Base, QColor(CARD))
    p.setColor(QPalette.AlternateBase, QColor(CARD_ALT))
    p.setColor(QPalette.ToolTipBase, QColor(RAISED))
    p.setColor(QPalette.ToolTipText, QColor(TEXT))
    p.setColor(QPalette.Text, QColor(TEXT))
    p.setColor(QPalette.Button, QColor(RAISED))
    p.setColor(QPalette.ButtonText, QColor(TEXT))
    p.setColor(QPalette.BrightText, QColor(DANGER))
    p.setColor(QPalette.Highlight, QColor(ACCENT))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.Link, QColor(ACCENT_HI))
    p.setColor(QPalette.PlaceholderText, QColor(FAINT))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(FAINT))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(FAINT))
    p.setColor(QPalette.Disabled, QPalette.WindowText, QColor(FAINT))
    app.setPalette(p)
    f = QFont(ui_font_family())
    f.setPointSizeF(10)
    app.setFont(f)
    app.setStyleSheet(build_qss())


def set_variant(button, variant):
    """Cambia el estilo de un botón (primary / danger / ghost / None) y lo refresca."""
    button.setProperty("variant", variant or "")
    button.style().unpolish(button)
    button.style().polish(button)


def set_tone(widget, tone):
    widget.setProperty("tone", tone or "")
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def dark_title_bar(widget):
    """Barra de título oscura en Windows 10/11 (sin efecto en otros sistemas)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(widget.winId())
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (nuevo / antiguo)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
        # Color del borde/caption en Windows 11 (DWMWA_CAPTION_COLOR = 35), formato 0x00BBGGRR
        caption = ctypes.c_int(0x0013100F)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
    except (AttributeError, OSError, ValueError):  # Windows sin DWM o versión antigua
        logging.getLogger(__name__).debug("No se pudo oscurecer la barra de título", exc_info=True)
