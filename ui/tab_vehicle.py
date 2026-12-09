"""
Funciones del vehículo: identifica marca/modelo/año por el VIN, muestra las funciones especiales del
paquete de esa marca y, para el Nissan Leaf, la salud de la batería de alto voltaje.
"""

import html

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core import nhtsa
from core.leaf import LeafBattery
from core.vehicles import (
    MANUAL_CHOICES,
    PACKAGES,
    VehicleId,
    check_digit_ok,
    identify,
    merge_vehicle,
    valid_vin,
)
from ui import theme
from ui.common import FindingList, StatCard, hint_label
from ui.fuses_dialog import open_fuses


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


class VehicleEditDialog(QDialog):
    """Captura o corrección manual del vehículo (autos que no reportan VIN o datos que la NHTSA no trae)."""

    def __init__(self, parent, vid: VehicleId, allow_vin: bool):
        super().__init__(parent)
        self.setWindowTitle("Datos del vehículo")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.addWidget(hint_label(
            "Corrige o completa lo que falte. Lo que captures aquí tiene prioridad sobre la NHTSA y se guarda para este "
            "VIN. La cilindrada se usa para revisar el sensor MAF."
        ))
        form = QFormLayout()
        self.ed_vin = QLineEdit(vid.vin)
        self.ed_vin.setMaxLength(17)
        self.ed_vin.setPlaceholderText("17 caracteres (opcional si el auto no lo reporta)")
        self.ed_vin.setEnabled(allow_vin)
        self.lbl_vin = QLabel("")
        self.ed_vin.textChanged.connect(self._check_vin)
        self.ed_make = QLineEdit(vid.make)
        self.ed_model = QLineEdit(vid.model)
        self.sp_year = QSpinBox()
        self.sp_year.setRange(0, 2100)
        self.sp_year.setSpecialValueText("—")
        self.sp_year.setValue(vid.year or 0)
        self.sp_disp = QDoubleSpinBox()
        self.sp_disp.setRange(0, 10)
        self.sp_disp.setDecimals(1)
        self.sp_disp.setSingleStep(0.1)
        self.sp_disp.setSuffix(" L")
        self.sp_disp.setSpecialValueText("—")
        self.sp_disp.setValue(vid.displacement_l or 0)
        self.sp_cyl = QSpinBox()
        self.sp_cyl.setRange(0, 16)
        self.sp_cyl.setSpecialValueText("—")
        self.sp_cyl.setValue(vid.cylinders or 0)
        self.cmb_fuel = QComboBox()
        self.cmb_fuel.setEditable(True)
        self.cmb_fuel.addItems(["", "Gasolina", "Diésel", "Eléctrico", "Híbrido", "Flex (gasolina/etanol)", "Gas LP"])
        self.cmb_fuel.setCurrentText(vid.fuel)
        self.ed_engine = QLineEdit(vid.engine)
        self.ed_engine.setPlaceholderText("Ej. HR16DE, 1.6 MPI")
        form.addRow("VIN", self.ed_vin)
        form.addRow("", self.lbl_vin)
        form.addRow("Marca", self.ed_make)
        form.addRow("Modelo", self.ed_model)
        form.addRow("Año", self.sp_year)
        form.addRow("Cilindrada", self.sp_disp)
        form.addRow("Cilindros", self.sp_cyl)
        form.addRow("Combustible", self.cmb_fuel)
        form.addRow("Motor", self.ed_engine)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._check_vin()

    def _check_vin(self):
        vin = self.ed_vin.text().strip().upper()
        if not vin:
            self.lbl_vin.setText("")
        elif not valid_vin(vin):
            self.lbl_vin.setText("VIN incompleto o con letras no permitidas (I, O, Q).")
            self.lbl_vin.setStyleSheet(f"color: {theme.WARNING};")
        elif check_digit_ok(vin):
            self.lbl_vin.setText("Dígito verificador correcto.")
            self.lbl_vin.setStyleSheet(f"color: {theme.SUCCESS};")
        else:
            self.lbl_vin.setText("El dígito verificador (posición 9) no coincide: revisa que esté bien escrito.")
            self.lbl_vin.setStyleSheet(f"color: {theme.WARNING};")

    def _accept(self):
        vin = self.ed_vin.text().strip().upper()
        if vin and not valid_vin(vin):
            QMessageBox.warning(self, "VIN", "El VIN debe tener 17 caracteres, sin las letras I, O ni Q. Déjalo vacío si "
                                "el auto no lo tiene.")
            return
        self.accept()

    def values(self):
        return {
            "vin": self.ed_vin.text().strip().upper(),
            "make": self.ed_make.text().strip(),
            "model": self.ed_model.text().strip(),
            "year": self.sp_year.value() or None,
            "displacement_l": round(self.sp_disp.value(), 1) or None,
            "cylinders": self.sp_cyl.value() or None,
            "fuel": self.cmb_fuel.currentText().strip(),
            "engine": self.ed_engine.text().strip(),
        }


def recalls_html(items, vid) -> str:
    esc = html.escape
    if not items:
        return (f"<p>La NHTSA no tiene recalls registrados para <b>{esc(vid.label)}</b>.</p>"
                "<p style='color:gray'>La base de la NHTSA cubre vehículos vendidos en EE. UU.; para modelos solo de "
                "México consulta también con la agencia de la marca o en PROFECO (alertas de seguridad).</p>")
    parts = [(f"<p><b>{len(items)}</b> recall(s) para <b>{esc(vid.label)}</b>. Texto original de la NHTSA (inglés). "
             "Una agencia de la marca puede decirte con el VIN si el tuyo ya fue reparado.</p>")]
    for r in items:
        parts.append(
            f"<h3>{esc(r['component'] or 'Componente')} <span style='color:gray'>· {esc(r['campaign'])} · "
            f"{esc(r['date'])}</span></h3>"
            f"<p><b>Resumen:</b> {esc(r['summary'])}</p>"
            f"<p><b>Consecuencia:</b> {esc(r['consequence'])}</p>"
            f"<p><b>Remedio:</b> {esc(r['remedy'])}</p>"
        )
    return "".join(parts)


class VehicleTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.auto_vid = VehicleId()     # respaldo offline (WMI + año)
        self.base_vid = VehicleId()     # offline + NHTSA + captura manual
        self.vid = VehicleId()          # lo anterior + paquete elegido a mano en la lista
        self.manual_novin = None        # captura manual de un auto sin VIN (solo en memoria)
        self._net_busy = False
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
        self.lbl_engine = QLabel("")
        self.lbl_engine.setWordWrap(True)
        self.lbl_engine.setStyleSheet(f"color: {theme.TEXT};")
        cl.addWidget(self.lbl_engine)
        self.lbl_sub = hint_label("Haz un Escaneo completo para leer el VIN, o elige el vehículo a mano.")
        cl.addWidget(self.lbl_sub)
        self.lbl_warn = QLabel("")
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setStyleSheet(f"color: {theme.WARNING};")
        self.lbl_warn.hide()
        cl.addWidget(self.lbl_warn)
        cl.addSpacing(6)
        self.cmb = QComboBox()
        self.cmb.addItem("Automático (por VIN)", None)
        for key, label in MANUAL_CHOICES:
            self.cmb.addItem(label, key)
        self.cmb.currentIndexChanged.connect(self._apply)
        cl.addWidget(self.cmb)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_edit = QPushButton("Capturar / corregir")
        self.btn_edit.setToolTip("Escribe el VIN (autos que no lo reportan) o corrige marca, modelo, año y motor")
        self.btn_edit.clicked.connect(self.edit_vehicle)
        self.btn_nhtsa = QPushButton("Consultar NHTSA")
        self.btn_nhtsa.setToolTip("Decodifica el VIN con la base gratuita de la NHTSA (requiere internet)")
        self.btn_nhtsa.clicked.connect(lambda: self.query_nhtsa(silent=False))
        row.addWidget(self.btn_edit)
        row.addWidget(self.btn_nhtsa)
        cl.addLayout(row)
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.btn_recalls = QPushButton("Buscar recalls")
        self.btn_recalls.setToolTip("Llamados a revisión de seguridad registrados en la NHTSA para este modelo")
        self.btn_recalls.clicked.connect(self.search_recalls)
        self.btn_modules = QPushButton("Módulos de esta marca")
        self.btn_modules.setToolTip("Abre 'Módulos' con la lista de direcciones de esta marca")
        self.btn_modules.clicked.connect(self.go_modules)
        row2.addWidget(self.btn_recalls)
        row2.addWidget(self.btn_modules)
        cl.addLayout(row2)
        self.btn_fuses = QPushButton("Diagramas de fusibles")
        self.btn_fuses.setToolTip("Fotos o PDF de la caja de fusibles de este vehículo, con zoom")
        self.btn_fuses.clicked.connect(lambda: open_fuses(self.app, self.vid, self))
        cl.addWidget(self.btn_fuses)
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
        lw.setFixedWidth(340)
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
        """Identifica por VIN: offline al instante, luego caché/NHTSA en segundo plano."""
        self.auto_vid = identify(vin)
        self._rebuild_base()
        self._apply()
        vin = self.auto_vid.vin
        if valid_vin(vin) and self.app.history.get_vehicle_data(vin, "nhtsa") is None:
            self.query_nhtsa(silent=True)
        return self.vid

    def _rebuild_base(self):
        vin = self.auto_vid.vin
        if vin:
            decoded = self.app.history.get_vehicle_data(vin, "nhtsa")
            manual = self.app.history.get_vehicle_data(vin, "manual")
        else:
            decoded, manual = None, self.manual_novin
        self.base_vid = merge_vehicle(self.auto_vid, decoded, manual)

    def query_nhtsa(self, silent=True):
        vin = self.auto_vid.vin
        if not valid_vin(vin):
            if not silent:
                QMessageBox.information(self, "NHTSA", "Primero se necesita un VIN válido de 17 caracteres.")
            return
        if self._net_busy:
            return
        self._net_busy = True
        self.btn_nhtsa.setEnabled(False)
        self.btn_nhtsa.setText("Consultando…")

        def done(decoded):
            self._net_done()
            if decoded.get("ok"):
                self.app.history.set_vehicle_data(vin, "nhtsa", decoded)
                self._rebuild_base()
                self._apply()
                self.app.set_status(f"Vehículo identificado por la NHTSA: {self.base_vid.label}")
            else:
                msg = ("La NHTSA no reconoció este VIN (común en modelos que solo se venden en México). "
                       "Se usan los datos del VIN sin internet; puedes completarlos con 'Capturar / corregir'.")
                self.app.set_status("La NHTSA no reconoció el VIN; se usan los datos sin internet.")
                if not silent:
                    QMessageBox.information(self, "NHTSA", msg)

        def err(msg):
            self._net_done()
            self.app.set_status(f"NHTSA: {msg} Se usan los datos del VIN sin internet.")
            if not silent:
                QMessageBox.warning(self, "NHTSA", f"{msg}\n\nSe siguen usando los datos que se obtienen del VIN sin internet.")

        self.app.net.submit(nhtsa.decode_vin, vin, self.auto_vid.year, on_done=done, on_error=err)

    def _net_done(self):
        self._net_busy = False
        self.btn_nhtsa.setEnabled(True)
        self.btn_nhtsa.setText("Consultar NHTSA")

    def search_recalls(self):
        vid = self.base_vid
        if not (vid.make and vid.model and vid.year):
            QMessageBox.information(self, "Recalls", "Para buscar recalls se necesitan marca, modelo y año. Consulta la "
                                    "NHTSA o captúralos con 'Capturar / corregir'.")
            return
        self.btn_recalls.setEnabled(False)
        self.btn_recalls.setText("Buscando…")

        def restore():
            self.btn_recalls.setEnabled(True)
            self.btn_recalls.setText("Buscar recalls")

        def done(items):
            restore()
            dlg = QDialog(self)
            dlg.setWindowTitle(f"Recalls — {vid.label}")
            dlg.resize(720, 560)
            dl = QVBoxLayout(dlg)
            view = QTextBrowser()
            view.setOpenExternalLinks(True)
            view.setHtml(recalls_html(items, vid))
            dl.addWidget(view)
            bb = QDialogButtonBox(QDialogButtonBox.Close)
            bb.rejected.connect(dlg.reject)
            dl.addWidget(bb)
            dlg.exec()

        def err(msg):
            restore()
            QMessageBox.warning(self, "Recalls", msg)

        self.app.net.submit(nhtsa.recalls, vid.make, vid.model, vid.year, on_done=done, on_error=err)

    def edit_vehicle(self):
        vin = self.auto_vid.vin
        has_read_vin = valid_vin(self.app.session.get("vin") or "")
        dlg = VehicleEditDialog(self, self.base_vid, allow_vin=not has_read_vin)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.values()
        new_vin = vals.pop("vin")
        if new_vin and new_vin != vin:
            # VIN escrito a mano (el auto no lo reportó): se usa para el historial de esta sesión
            self.app.session["vin"] = new_vin
            self.auto_vid = identify(new_vin)
            vin = new_vin
        manual = {k: v for k, v in vals.items() if v not in (None, "")}
        if vin:
            if manual:
                self.app.history.set_vehicle_data(vin, "manual", manual)
            else:
                self.app.history.delete_vehicle_data(vin, "manual")
        else:
            self.manual_novin = manual or None
        self._rebuild_base()
        self._apply()
        if new_vin and self.app.history.get_vehicle_data(new_vin, "nhtsa") is None:
            self.query_nhtsa(silent=True)

    def _apply(self):
        manual_pkg = self.cmb.currentData()
        vid = VehicleId(**{k: getattr(self.base_vid, k) for k in self.base_vid.__dataclass_fields__})
        if manual_pkg:
            vid.package, vid.ev = manual_pkg, manual_pkg == "leaf" or vid.ev
        self.vid = vid
        pkg = PACKAGES.get(vid.package, PACKAGES["generic"])
        if vid.make:
            self.lbl_name.setText(vid.label)
        elif manual_pkg:
            self.lbl_name.setText(self.cmb.currentText())
        else:
            self.lbl_name.setText("No identificado")
        self.lbl_engine.setText(vid.engine_text)
        self.lbl_engine.setVisible(bool(vid.engine_text))
        sub = []
        if vid.vin:
            sub.append(f"VIN {vid.vin}")
        source = {"nhtsa": "NHTSA", "manual": "captura manual", "offline": "VIN sin internet"}.get(vid.source, vid.source)
        if vid.make:
            sub.append(f"Datos: {source}")
        sub.append(f"Paquete: {pkg.title}" + (" (elegido a mano)" if manual_pkg else ""))
        if not vid.vin and not manual_pkg and not vid.make:
            sub = ["Haz un Escaneo completo para leer el VIN, elige el vehículo a mano o usa 'Capturar / corregir'."]
        self.lbl_sub.setText("\n".join(sub))
        if vid.vin and vid.check_ok is False:
            strict = vid.vin[0] in "12345"
            self.lbl_warn.setText(
                "El dígito verificador del VIN no coincide: puede estar mal leído o mal escrito."
                + ("" if strict else " (En autos fabricados fuera de Norteamérica algunas marcas no lo usan.)")
            )
            self.lbl_warn.show()
        else:
            self.lbl_warn.hide()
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
                if vid.package != "generic" or manual_pkg else
                ("No se reconoció la marca por el VIN. Consulta la NHTSA, captura los datos o elige el vehículo en la lista."
                 if vid.vin else
                 "Identifica el vehículo con un Escaneo completo, captúralo a mano o elígelo en la lista de la izquierda.")
            )
            self.panels.setCurrentIndex(0)
        self.btn_modules.setEnabled(bool(pkg.modules_preset))
        self.btn_nhtsa.setEnabled(valid_vin(vid.vin) and not self._net_busy)
        self.btn_recalls.setEnabled(bool(vid.make and vid.model and vid.year))
        self.app.on_vehicle_changed(vid, pkg)

    def go_modules(self):
        pkg = PACKAGES.get(self.vid.package, PACKAGES["generic"])
        self.app.modules_tab.set_preset(pkg.modules_preset)
        self.app.show_page(self.app.modules_tab)
