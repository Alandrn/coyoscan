"""
Funciones del vehículo: identifica marca/modelo/año por el VIN, muestra las funciones especiales del
paquete de esa marca y, para el Nissan Leaf, la salud de la batería de alto voltaje.
"""

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.leaf import LeafBattery
from core.vehicles import MANUAL_CHOICES, PACKAGES, VehicleId, identify
from ui import theme
from ui.common import FindingList, StatCard, hint_label


class FeatureCard(QFrame):
    def __init__(self, feature):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(3)
        top = QHBoxLayout()
        t = QLabel(feature.title)
        t.setStyleSheet("font-weight: 700;")
        t.setWordWrap(True)
        top.addWidget(t, 1)
        color = theme.SUCCESS if feature.available else theme.MUTED
        badge = QLabel("DISPONIBLE" if feature.available else "PRÓXIMAMENTE")
        badge.setStyleSheet(
            f"color: {color}; border: 1px solid {color}; border-radius: 8px; padding: 1px 7px; font-size: 7.5pt; font-weight: 700;"
        )
        top.addWidget(badge, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addWidget(hint_label(feature.description))


class LeafPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        row = QHBoxLayout()
        self.btn_read = QPushButton("Leer batería")
        theme.set_variant(self.btn_read, "primary")
        self.btn_read.setMinimumHeight(36)
        self.btn_read.setCursor(Qt.PointingHandCursor)
        self.btn_read.clicked.connect(self.read)
        row.addWidget(self.btn_read)
        row.addWidget(QLabel("Batería:"))
        self.cmb_pack = QComboBox()
        self.cmb_pack.addItem("Detectar", None)
        self.cmb_pack.addItem("24 kWh (2011-2016 S)", 24)
        self.cmb_pack.addItem("30 kWh (2016-2017 SV/SL)", 30)
        row.addWidget(self.cmb_pack)
        row.addWidget(hint_label("Encendido en ON o READY. Solo lectura: no modifica nada en el auto."), 1)
        lay.addLayout(row)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {}
        tips = {
            "soh": "Estado de salud (SOH): capacidad que conserva la batería respecto a nueva",
            "bars": "Barras de capacidad aproximadas, como las muestra el tablero (12 = nueva)",
            "ah": "Capacidad actual en amperes-hora",
            "soc": "Estado de carga real (SOC) según el controlador de la batería",
            "pack_v": "Voltaje total del paquete de alto voltaje",
            "spread": "Diferencia entre la celda más alta y la más baja; ≤ 50 mV es bueno",
            "temp": "Temperatura de los sensores del paquete",
            "hx": "Conductancia interna: cuanto más alto, menor resistencia (mejor)",
        }
        specs = [
            ("soh", "SALUD", "check"), ("bars", "BARRAS", "chart"), ("ah", "CAPACIDAD", "bolt"),
            ("soc", "CARGA", "gauge"), ("pack_v", "VOLTAJE", "pulse"),
            ("cell_min", "CELDA MÍN.", "chart"), ("cell_max", "CELDA MÁX.", "chart"),
            ("spread", "DIFERENCIA", "warning"), ("temp", "TEMP.", "gauge"), ("hx", "Hx", "flask"),
        ]
        for i, (key, label, icon) in enumerate(specs):
            c = StatCard(label, icon)
            c.setToolTip(tips.get(key, ""))
            self.cards[key] = c
            grid.addWidget(c, i // 5, i % 5)
        lay.addLayout(grid)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        pg.setConfigOptions(antialias=True, foreground=theme.MUTED)
        self.plot = pg.PlotWidget()
        self.plot.setBackground(theme.CARD)
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(False, False)
        self.plot.hideButtons()
        self.plot.setTitle("Voltaje de las 96 celdas (V)", color=theme.MUTED, size="9pt")
        for ax in ("left", "bottom"):
            a = self.plot.getAxis(ax)
            a.setPen(pg.mkPen(theme.BORDER))
            a.setTextPen(pg.mkPen(theme.MUTED))
        split.addWidget(self.plot)
        self.findings = FindingList("Presiona 'Leer batería' con el Leaf encendido.")
        split.addWidget(self.findings)
        split.setSizes([620, 420])
        lay.addWidget(split, 1)

    def read(self):
        if not self.app.require_connection():
            return
        self.app.live_tab.stop()
        self.btn_read.setEnabled(False)
        reader = LeafBattery(self.app.elm)
        pack = self.cmb_pack.currentData()

        def job():
            return reader.read(pack, progress=self.app.worker.progress.emit)

        def done(res):
            self.btn_read.setEnabled(True)
            self.show_result(res)
            self.app.session["ev_battery"] = {k: v for k, v in res.items() if k != "findings"}
            self.app.session["ev_battery"]["findings"] = [list(x) for x in res["findings"]]
            self.app.persist_if_connected()
            self.app.set_status(f"Batería del Leaf leída: salud {res.get('soh')} %")

        def err(msg):
            self.btn_read.setEnabled(True)
            QMessageBox.warning(
                self, "Batería del Leaf",
                f"{msg}\n\nRevisa que el auto esté en ON o READY y que sea un Leaf 2011-2017. "
                "Si el problema sigue, copia el panel 'Tráfico ELM327'.",
            )

        self.app.worker.submit(job, on_done=done, on_error=err)

    def show_result(self, r):
        soh = r.get("soh")
        good = theme.SUCCESS if soh and soh >= 85 else (theme.WARNING if soh and soh >= 70 else theme.DANGER)
        self.cards["soh"].set(f"{soh:.1f} %" if soh is not None else "—", r.get("soh_source", "").split(" por la")[0], good if soh else None)
        bars = r.get("bars")
        self.cards["bars"].set(f"{bars}" if bars is not None else "—", "de 12 (aprox.)", good if bars else None)
        self.cards["ah"].set(f"{r['ah']:.1f} Ah", f"nueva {66.2 if r['pack_kwh'] == 24 else 79.0} Ah")
        self.cards["soc"].set(f"{r['soc']:.0f} %", "carga real")
        self.cards["pack_v"].set(f"{r['pack_v']:.1f} V", f"{r['current_a']:+.1f} A")
        self.cards["hx"].set(f"{r['hx']:.1f} %", "más alto = mejor")
        cells = r.get("cells") or []
        if cells:
            lo, hi = min(cells), max(cells)
            spread = r.get("cell_spread_mv", 0)
            sc = theme.SUCCESS if spread <= 50 else (theme.WARNING if spread <= 100 else theme.DANGER)
            self.cards["cell_min"].set(f"{lo:.3f} V", f"celda {cells.index(lo) + 1}")
            self.cards["cell_max"].set(f"{hi:.3f} V", f"celda {cells.index(hi) + 1}")
            self.cards["spread"].set(f"{spread} mV", "bien si ≤ 50 mV", sc)
            self._plot_cells(cells)
        else:
            for k in ("cell_min", "cell_max", "spread"):
                self.cards[k].set("—", r.get("cells_error", "sin datos"))
            self.plot.clear()
        temps = r.get("temps") or []
        self.cards["temp"].set(f"{max(temps)} °C" if temps else "—", " / ".join(f"{t}°" for t in temps) or "sin datos")
        self.findings.set_findings([
            {"severity": tone, "title": text, "detail": "", "checks": [], "source": ""} for tone, text in r["findings"]
        ])

    def _plot_cells(self, cells):
        self.plot.clear()
        lo = min(cells)
        brushes = [pg.mkBrush(theme.DANGER if v == lo else theme.ACCENT) for v in cells]
        bars = pg.BarGraphItem(x=list(range(1, len(cells) + 1)), height=[v - (lo - 0.02) for v in cells], width=0.75,
                               y0=lo - 0.02, brushes=brushes, pen=pg.mkPen(None))
        self.plot.addItem(bars)
        self.plot.setYRange(lo - 0.02, max(cells) + 0.01)
        self.plot.setXRange(0, len(cells) + 1)


class VehicleTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.auto_vid = VehicleId()
        self.vid = VehicleId()
        lay = QHBoxLayout(self)

        # ---- columna izquierda: vehículo + funciones
        left = QVBoxLayout()
        left.setSpacing(10)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(4)
        cap = QLabel("VEHÍCULO")
        cap.setObjectName("statLabel")
        cl.addWidget(cap)
        self.lbl_name = QLabel("No identificado")
        self.lbl_name.setStyleSheet("font-size: 15pt; font-weight: 700;")
        self.lbl_name.setWordWrap(True)
        cl.addWidget(self.lbl_name)
        self.lbl_sub = hint_label("Haz un Escaneo completo para leer el VIN, o elige el vehículo a mano.")
        cl.addWidget(self.lbl_sub)
        cl.addSpacing(6)
        self.cmb = QComboBox()
        self.cmb.addItem("Automático (por VIN)", None)
        for key, label in MANUAL_CHOICES:
            self.cmb.addItem(label, key)
        self.cmb.currentIndexChanged.connect(self._apply)
        cl.addWidget(self.cmb)
        self.btn_modules = QPushButton("Buscar módulos de esta marca")
        self.btn_modules.setToolTip("Abre 'Módulos' con la lista de direcciones de esta marca")
        self.btn_modules.clicked.connect(self.go_modules)
        cl.addWidget(self.btn_modules)
        left.addWidget(card)

        cap2 = QLabel("FUNCIONES PARA ESTE VEHÍCULO")
        cap2.setObjectName("statLabel")
        left.addWidget(cap2)
        self.features_box = QVBoxLayout()
        self.features_box.setSpacing(8)
        left.addLayout(self.features_box)
        self.lbl_notes = hint_label("")
        left.addWidget(self.lbl_notes)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        left.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(lw)

        # ---- panel derecho: contenido de la función
        self.panels = QStackedWidget()
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setContentsMargins(0, 0, 0, 0)
        self.lbl_empty = hint_label("")
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        el.addStretch(1)
        el.addWidget(self.lbl_empty)
        el.addStretch(2)
        self.panels.addWidget(empty)
        self.leaf = LeafPanel(app)
        self.panels.addWidget(self.leaf)
        lay.addWidget(self.panels, 1)
        self._apply()

    # ------------------------------------------------------------------ identificación
    def set_vin(self, vin):
        self.auto_vid = identify(vin)
        self._apply()
        return self.vid

    def _apply(self):
        manual = self.cmb.currentData()
        if manual:
            vid = VehicleId(vin=self.auto_vid.vin, make=self.auto_vid.make, model=self.auto_vid.model,
                            year=self.auto_vid.year, package=manual, ev=manual == "leaf")
        else:
            vid = self.auto_vid
        self.vid = vid
        pkg = PACKAGES.get(vid.package, PACKAGES["generic"])
        if vid.make:
            self.lbl_name.setText(vid.label)
        elif manual:
            self.lbl_name.setText(self.cmb.currentText())
        else:
            self.lbl_name.setText("No identificado")
        sub = []
        if vid.vin:
            sub.append(f"VIN {vid.vin}")
        sub.append(f"Paquete: {pkg.title}" + (" (elegido a mano)" if manual else ""))
        if not vid.vin and not manual:
            sub = ["Haz un Escaneo completo para leer el VIN, o elige el vehículo a mano."]
        self.lbl_sub.setText("\n".join(sub))
        while self.features_box.count():
            it = self.features_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for f in pkg.features:
            self.features_box.addWidget(FeatureCard(f))
        self.lbl_notes.setText(pkg.notes)
        if pkg.key == "leaf":
            self.panels.setCurrentWidget(self.leaf)
        else:
            self.lbl_empty.setText(
                "Las funciones especiales para esta marca (pruebas de actuadores, reaprendizajes, servicios) llegan en las "
                "próximas entregas.\nMientras tanto, todo el diagnóstico OBD-II y el escaneo de módulos funcionan normal."
                if vid.package != "generic" or manual else
                ("No se reconoció la marca por el VIN. Elige el vehículo a mano en la lista de la izquierda."
                 if vid.vin else
                 "Identifica el vehículo con un Escaneo completo o elígelo a mano en la lista de la izquierda.")
            )
            self.panels.setCurrentIndex(0)
        self.btn_modules.setEnabled(bool(pkg.modules_preset))
        self.app.on_vehicle_changed(vid, pkg)

    def go_modules(self):
        pkg = PACKAGES.get(self.vid.package, PACKAGES["generic"])
        self.app.modules_tab.set_preset(pkg.modules_preset)
        self.app.show_page(self.app.modules_tab)
