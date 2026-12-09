"""
Pestaña de datos en vivo: tabla de PIDs con valores, mínimos/máximos, gráficas y registro CSV.
"""

import os
import time
from collections import deque
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.pids import get_pid
from core.storage import CsvLogger, app_data_dir
from ui import theme
from ui.common import hint_label, style_table

COL_VIEW, COL_GRAPH, COL_PID, COL_NAME, COL_VALUE, COL_UNIT, COL_MIN, COL_MAX = range(8)
BASIC_PIDS = [0x0C, 0x0D, 0x05, 0x04, 0x11, 0x0F, 0x10, 0x0B, 0x06, 0x07, 0x42, 0x5C, 0x2F]
COLORS = theme.CHART_COLORS
MAX_GRAPHS = 6


class LiveTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.rows = {}           # pid -> fila
        self.stats = {}          # pid -> [min, max]
        self.series = {}         # pid -> deque[(t, v)]
        self.plots = {}          # pid -> (PlotItem, PlotDataItem)
        self.t0 = time.monotonic()
        self.logger = None
        self._updating = False

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn_load = QPushButton("Cargar PIDs soportados")
        self.btn_load.clicked.connect(self.load_pids)
        self.btn_start = QPushButton("▶ Iniciar")
        self.btn_start.setCheckable(True)
        theme.set_variant(self.btn_start, "primary")
        self.btn_start.toggled.connect(self.toggle_live)
        self.btn_basic = QPushButton("Selección básica")
        self.btn_basic.clicked.connect(self.select_basic)
        self.btn_none = QPushButton("Ninguno")
        self.btn_none.clicked.connect(lambda: self.select_all(False))
        self.btn_all = QPushButton("Todos")
        self.btn_all.clicked.connect(lambda: self.select_all(True))
        self.btn_rec = QPushButton("● Grabar CSV")
        self.btn_rec.setCheckable(True)
        theme.set_variant(self.btn_rec, "danger")
        self.btn_rec.toggled.connect(self.toggle_record)
        self.btn_reset = QPushButton("Reiniciar mín/máx")
        self.btn_reset.clicked.connect(self.reset_stats)
        # Fila 1: acciones principales
        self.btn_start.setMinimumWidth(110)
        for w in (self.btn_start, self.btn_rec, self.btn_load):
            top.addWidget(w)
        top.addStretch(1)
        top.addWidget(QLabel("Ventana gráfica"))
        self.spin_window = QSpinBox()
        self.spin_window.setRange(10, 600)
        self.spin_window.setValue(60)
        self.spin_window.setSuffix(" s")
        self.spin_window.setMinimumWidth(90)
        top.addWidget(self.spin_window)
        self.lbl_rate = QLabel("0.0 lecturas/s")
        self.lbl_rate.setObjectName("chip")
        top.addWidget(self.lbl_rate)
        lay.addLayout(top)

        # Fila 2: selección de PIDs
        sel = QHBoxLayout()
        sel.setSpacing(4)
        sel.addWidget(QLabel("Selección:"))
        for w in (self.btn_basic, self.btn_all, self.btn_none, self.btn_reset):
            w.setProperty("variant", "ghost")
            sel.addWidget(w)
        sel.addSpacing(12)
        hint = hint_label("Marca 'Ver' para leer el PID y 'Gráf.' para graficarlo (máx. 6). Menos PIDs = mayor frecuencia.")
        sel.addWidget(hint, 1)
        lay.addLayout(sel)

        split = QSplitter(Qt.Horizontal)
        self.tbl = QTableWidget(0, 8)
        self.tbl.setHorizontalHeaderLabels(["Ver", "Gráf.", "PID", "Parámetro", "Valor", "Unidad", "Mín", "Máx"])
        style_table(self.tbl)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hdr = self.tbl.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        self.tbl.itemChanged.connect(self._item_changed)
        split.addWidget(self.tbl)

        pg.setConfigOptions(antialias=True, foreground=theme.MUTED)
        self.graph = pg.GraphicsLayoutWidget()
        self.graph.setBackground(theme.CARD)
        self.graph.ci.setSpacing(14)
        graph_card = QFrame()
        graph_card.setObjectName("card")
        gl = QVBoxLayout(graph_card)
        gl.setContentsMargins(10, 10, 10, 10)
        gl.addWidget(self.graph)
        split.addWidget(graph_card)
        split.setSizes([720, 520])
        lay.addWidget(split, 1)

        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.redraw)
        self.timer.start()

        app.worker.live_data.connect(self.on_data)

    # ------------------------------------------------------------------ PIDs
    def load_pids(self):
        if not self.app.require_connection():
            return

        def done(_):
            self.populate(sorted(self.app.scanner.all_supported))

        self.app.worker.submit(self.app.scanner.discover_pids, on_done=done)

    def populate(self, pids):
        self._updating = True
        self.tbl.setRowCount(0)
        self.rows = {}
        for pid in pids:
            d = get_pid(pid)
            if pid in (0x01, 0x02, 0x41):
                continue
            r = self.tbl.rowCount()
            self.tbl.insertRow(r)
            view = QTableWidgetItem()
            view.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            view.setCheckState(Qt.Checked if pid in BASIC_PIDS else Qt.Unchecked)
            graph = QTableWidgetItem()
            if d.graphable:
                graph.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                graph.setCheckState(Qt.Checked if pid in (0x0C, 0x0D, 0x05) else Qt.Unchecked)
            else:
                graph.setFlags(Qt.ItemIsEnabled)
            self.tbl.setItem(r, COL_VIEW, view)
            self.tbl.setItem(r, COL_GRAPH, graph)
            pid_item = QTableWidgetItem(f"{pid:02X}")
            pid_item.setData(Qt.UserRole, pid)
            self.tbl.setItem(r, COL_PID, pid_item)
            self.tbl.setItem(r, COL_NAME, QTableWidgetItem(d.name))
            val = QTableWidgetItem("")
            f = val.font()
            f.setBold(True)
            val.setFont(f)
            self.tbl.setItem(r, COL_VALUE, val)
            self.tbl.setItem(r, COL_UNIT, QTableWidgetItem(d.unit))
            self.tbl.setItem(r, COL_MIN, QTableWidgetItem(""))
            self.tbl.setItem(r, COL_MAX, QTableWidgetItem(""))
            self.rows[pid] = r
        self._updating = False
        self.rebuild_plots()
        self.app.set_status(f"{len(self.rows)} PIDs disponibles para datos en vivo")

    def selected_pids(self):
        out = []
        for pid, r in self.rows.items():
            if self.tbl.item(r, COL_VIEW).checkState() == Qt.Checked:
                out.append(pid)
        return out

    def graph_pids(self):
        out = []
        for pid, r in self.rows.items():
            it = self.tbl.item(r, COL_GRAPH)
            if it.flags() & Qt.ItemIsUserCheckable and it.checkState() == Qt.Checked:
                out.append(pid)
        return out[:MAX_GRAPHS]

    def select_basic(self):
        self._set_checks(lambda pid: pid in BASIC_PIDS)

    def select_all(self, state):
        self._set_checks(lambda pid: state)

    def _set_checks(self, fn):
        self._updating = True
        for pid, r in self.rows.items():
            self.tbl.item(r, COL_VIEW).setCheckState(Qt.Checked if fn(pid) else Qt.Unchecked)
        self._updating = False
        self._selection_changed()

    def _item_changed(self, it):
        if self._updating:
            return
        if it.column() == COL_VIEW:
            self._selection_changed()
        elif it.column() == COL_GRAPH:
            r = it.row()
            if it.checkState() == Qt.Checked:
                self._updating = True
                self.tbl.item(r, COL_VIEW).setCheckState(Qt.Checked)
                self._updating = False
                self._selection_changed()
            self.rebuild_plots()

    def _selection_changed(self):
        if self.btn_start.isChecked():
            self.app.worker.set_live(self.selected_pids())

    # ------------------------------------------------------------------ live
    def toggle_live(self, on):
        if on:
            if not self.app.require_connection():
                self.btn_start.setChecked(False)
                return
            if not self.rows:
                self.btn_start.setChecked(False)
                self.load_pids()
                return
            pids = self.selected_pids()
            if not pids:
                QMessageBox.information(self, "Datos en vivo", "Selecciona al menos un PID en la columna 'Ver'.")
                self.btn_start.setChecked(False)
                return
            self.btn_start.setText("■ Detener")
            self.app.update_live()
        else:
            self.btn_start.setText("▶ Iniciar")
            self.app.update_live()
            if self.btn_rec.isChecked():
                self.btn_rec.setChecked(False)

    def stop(self):
        if self.btn_start.isChecked():
            self.btn_start.setChecked(False)

    def on_data(self, values, rate):
        self.lbl_rate.setText(f"{rate:.1f} lecturas/s")
        now = time.monotonic() - self.t0
        self._updating = True
        for pid, (value, text, ecu) in values.items():
            r = self.rows.get(pid)
            if r is None:
                continue
            self.tbl.item(r, COL_VALUE).setText(text)
            if isinstance(value, (int, float)):
                st = self.stats.setdefault(pid, [value, value])
                st[0] = min(st[0], value)
                st[1] = max(st[1], value)
                self.tbl.item(r, COL_MIN).setText(self._fmt(st[0]))
                self.tbl.item(r, COL_MAX).setText(self._fmt(st[1]))
                self.series.setdefault(pid, deque(maxlen=20000)).append((now, float(value)))
        self._updating = False
        if self.logger:
            self.logger.write(values)

    @staticmethod
    def _fmt(v):
        if isinstance(v, int) or float(v).is_integer():
            return f"{v:.0f}"
        return f"{v:.2f}"

    def snapshot(self):
        """Resumen de lo leído en vivo (para guardar en la sesión y comparar después)."""
        out = []
        for pid, data in self.series.items():
            if not data:
                continue
            vals = [v for _, v in data]
            d = get_pid(pid)
            st = self.stats.get(pid, [min(vals), max(vals)])
            out.append({
                "pid": pid, "name": d.name, "unit": d.unit or "",
                "avg": round(sum(vals) / len(vals), 3), "min": st[0], "max": st[1],
                "last": vals[-1], "n": len(vals),
            })
        return out

    def reset_stats(self):
        self.stats = {}
        self.series = {}
        self.t0 = time.monotonic()
        for r in self.rows.values():
            self.tbl.item(r, COL_MIN).setText("")
            self.tbl.item(r, COL_MAX).setText("")

    # ------------------------------------------------------------------ gráficas
    def rebuild_plots(self):
        self.graph.clear()
        self.plots = {}
        prev = None
        for i, pid in enumerate(self.graph_pids()):
            d = get_pid(pid)
            p = self.graph.addPlot(row=i, col=0)
            p.showGrid(x=True, y=True, alpha=0.12)
            p.setLabel("left", d.unit or "", color=theme.MUTED)
            p.setTitle(f"<span style='font-weight:600'>{d.name}</span>", size="10pt", color=theme.TEXT)
            p.setMenuEnabled(False)
            p.hideButtons()
            for ax in ("left", "bottom"):
                axis = p.getAxis(ax)
                axis.setPen(pg.mkPen(theme.BORDER))
                axis.setTextPen(pg.mkPen(theme.MUTED))
            if prev is not None:
                p.setXLink(prev)
            curve = p.plot(pen=pg.mkPen(COLORS[i % len(COLORS)], width=2.2))
            self.plots[pid] = (p, curve)
            prev = p

    def redraw(self):
        if not self.plots:
            return
        window = self.spin_window.value()
        now = time.monotonic() - self.t0
        for pid, (p, curve) in self.plots.items():
            data = self.series.get(pid)
            if not data:
                continue
            xs = [t for t, _ in data if t >= now - window]
            ys = [v for t, v in data if t >= now - window]
            curve.setData(xs, ys)
            p.setXRange(max(0, now - window), max(window, now), padding=0)

    # ------------------------------------------------------------------ CSV
    def toggle_record(self, on):
        if on:
            pids = self.selected_pids()
            if not pids:
                self.btn_rec.setChecked(False)
                return
            default = os.path.join(app_data_dir(), f"log_{datetime.now():%Y%m%d_%H%M%S}.csv")
            path, _ = QFileDialog.getSaveFileName(self, "Guardar registro CSV", default, "CSV (*.csv)")
            if not path:
                self.btn_rec.setChecked(False)
                return
            self.logger = CsvLogger(path, pids)
            self.btn_rec.setText("■ Grabando...")
            if not self.btn_start.isChecked():
                self.btn_start.setChecked(True)
        else:
            if self.logger:
                path = self.logger.path
                rows = self.logger.rows
                self.logger.close()
                self.logger = None
                self.app.set_status(f"Registro guardado: {path} ({rows} filas)")
            self.btn_rec.setText("● Grabar CSV")
