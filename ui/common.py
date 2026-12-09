"""
Utilidades comunes de interfaz.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui import theme

RED = QColor(theme.DANGER)
GREEN = QColor(theme.SUCCESS)
AMBER = QColor(theme.WARNING)
GRAY = QColor(theme.MUTED)

ROW_HEIGHT = 34


def style_table(t):
    """Aplica el estilo común (sin cuadrícula, filas espaciosas) a cualquier tabla."""
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setFrameShape(QFrame.NoFrame)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.horizontalHeader().setHighlightSections(False)
    t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    t.setWordWrap(False)


def hint_label(text):
    lbl = QLabel(text)
    lbl.setObjectName("hint")
    lbl.setWordWrap(True)
    return lbl


class StatCard(QFrame):
    """Tarjeta con un indicador grande: etiqueta, valor y texto secundario."""

    def __init__(self, label, icon=None):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        if icon:
            ic = QLabel(theme.ICONS.get(icon, ""))
            ic.setFont(theme.icon_font(11))
            ic.setStyleSheet(f"color: {theme.MUTED};")
            top.addWidget(ic)
        self.lbl = QLabel(label)
        self.lbl.setObjectName("statLabel")
        top.addWidget(self.lbl)
        top.addStretch(1)
        lay.addLayout(top)
        self.value = QLabel("—")
        self.value.setObjectName("statValue")
        lay.addWidget(self.value)
        self.sub = QLabel(" ")
        self.sub.setObjectName("statSub")
        lay.addWidget(self.sub)

    def set(self, value, sub=None, color=None):
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {color};" if color else "")
        if sub is not None:
            self.sub.setText(sub)


def make_table(headers, stretch_col=None):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    style_table(t)
    hdr = t.horizontalHeader()
    hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch_col is not None:
        hdr.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    else:
        hdr.setStretchLastSection(True)
    t.setContextMenuPolicy(Qt.CustomContextMenu)
    t.customContextMenuRequested.connect(lambda pos, tbl=t: _table_menu(tbl, pos))
    return t


def _table_menu(table, pos):
    menu = QMenu(table)
    act_copy = menu.addAction("Copiar fila(s)")
    act_all = menu.addAction("Copiar tabla completa")
    chosen = menu.exec(table.viewport().mapToGlobal(pos))
    if chosen == act_copy:
        rows = sorted({i.row() for i in table.selectedIndexes()})
        copy_rows(table, rows)
    elif chosen == act_all:
        copy_rows(table, range(table.rowCount()), header=True)


def copy_rows(table, rows, header=False):
    lines = []
    if header:
        lines.append("\t".join(table.horizontalHeaderItem(c).text() for c in range(table.columnCount())))
    for r in rows:
        cells = []
        for c in range(table.columnCount()):
            it = table.item(r, c)
            cells.append(it.text() if it else "")
        lines.append("\t".join(cells))
    QGuiApplication.clipboard().setText("\n".join(lines))


def item(text, color=None, bold=False, align=None, data=None):
    it = QTableWidgetItem("" if text is None else str(text))
    if color is not None:
        it.setForeground(color)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if align is not None:
        it.setTextAlignment(align)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def fill_table(table, rows, sortable=False):
    """rows: lista de listas de QTableWidgetItem o valores."""
    table.setSortingEnabled(False)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            table.setItem(r, c, val if isinstance(val, QTableWidgetItem) else item(val))
    table.setSortingEnabled(sortable)


# ---------------------------------------------------------------------- hallazgos y secciones
SEVERITY_STYLE = {
    # gravedad -> (texto de la etiqueta, color)
    "alta": ("ATENDER PRONTO", theme.DANGER),
    "media": ("REVISAR", theme.WARNING),
    "baja": ("MENOR", theme.INFO),
    "ok": ("BIEN", theme.SUCCESS),
    "bad": ("PROBLEMA", theme.DANGER),
    "warn": ("ATENCIÓN", theme.WARNING),
    "info": ("DATO", theme.INFO),
}


class FindingCard(QFrame):
    """Tarjeta de un hallazgo: franja de color, etiqueta de gravedad, título, explicación y qué revisar."""

    def __init__(self, severity, title, detail="", checks=None, source=""):
        super().__init__()
        self.setObjectName("card")
        label, color = SEVERITY_STYLE.get(severity, ("", theme.MUTED))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 14, 0)
        row.setSpacing(12)
        strip = QFrame()
        strip.setFixedWidth(4)
        strip.setStyleSheet(f"background: {color}; border: none; border-top-left-radius: 11px; border-bottom-left-radius: 11px;")
        row.addWidget(strip)
        body = QVBoxLayout()
        body.setContentsMargins(0, 10, 0, 10)
        body.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel(label)
        badge.setStyleSheet(
            f"color: {color}; border: 1px solid {color}; border-radius: 8px; padding: 1px 7px; font-size: 7.5pt; font-weight: 700;"
        )
        top.addWidget(badge, 0, Qt.AlignVCenter)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
        t.setWordWrap(True)
        top.addWidget(t, 1)
        if source:
            s = QLabel(source)
            s.setObjectName("statSub")
            top.addWidget(s, 0, Qt.AlignVCenter)
        body.addLayout(top)
        if detail:
            d = QLabel(detail)
            d.setWordWrap(True)
            d.setStyleSheet(f"color: {theme.TEXT};")
            body.addWidget(d)
        if checks:
            c = QLabel("Qué revisar:  " + "  ·  ".join(checks))
            c.setWordWrap(True)
            c.setObjectName("hint")
            body.addWidget(c)
        row.addLayout(body, 1)


class FindingList(QScrollArea):
    """Lista desplazable de FindingCard."""

    def __init__(self, empty_text=""):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._inner = QWidget()
        self._inner.setStyleSheet("background: transparent;")
        self._lay = QVBoxLayout(self._inner)
        self._lay.setContentsMargins(0, 0, 6, 0)
        self._lay.setSpacing(8)
        self.setWidget(self._inner)
        self.empty_text = empty_text
        self.set_findings([])

    def set_findings(self, findings):
        """findings: objetos Finding o dicts con severity/title/detail/checks/source."""
        while self._lay.count():
            it = self._lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for f in findings:
            d = f if isinstance(f, dict) else f.to_dict()
            self._lay.addWidget(FindingCard(d["severity"], d["title"], d.get("detail", ""), d.get("checks"), d.get("source", "")))
        if not findings and self.empty_text:
            self._lay.addWidget(hint_label(self.empty_text))
        self._lay.addStretch(1)


class Segmented(QWidget):
    """Fila de botones excluyentes que cambia la página de un QStackedWidget."""

    def __init__(self, labels, stack):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.buttons = []
        for i, text in enumerate(labels):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.select(i))
            lay.addWidget(b)
            self.buttons.append(b)
        lay.addStretch(1)
        self.stack = stack
        self.select(0)

    def select(self, i):
        for j, b in enumerate(self.buttons):
            b.setChecked(j == i)
        self.stack.setCurrentIndex(i)
