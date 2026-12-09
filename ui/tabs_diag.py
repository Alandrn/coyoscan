"""
Pestañas de diagnóstico: Resumen, Códigos de falla, Readiness, Freeze frame y Modo 06.
"""

from urllib.parse import quote_plus

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui import theme
from ui.common import AMBER, GRAY, GREEN, RED, StatCard, fill_table, hint_label, item, make_table


def dtc_color(kind):
    return {"Almacenado": RED, "Permanente": RED, "Pendiente": AMBER}.get(kind, RED)


# ====================================================================== Resumen
class SummaryTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.btn_scan = QPushButton("Escaneo completo")
        self.btn_scan.setToolTip("Lee información del vehículo, códigos de falla y monitores de preparación")
        self.btn_scan.setMinimumHeight(38)
        self.btn_scan.setCursor(Qt.PointingHandCursor)
        theme.set_variant(self.btn_scan, "primary")
        self.btn_scan.clicked.connect(self.full_scan)
        top.addWidget(self.btn_scan)
        self.lbl_state = hint_label("Conecta el adaptador y presiona Escaneo completo.")
        top.addWidget(self.lbl_state, 1)
        lay.addLayout(top)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_mil = StatCard("CHECK ENGINE", "car")
        self.card_dtc = StatCard("CÓDIGOS DE FALLA", "warning")
        self.card_volt = StatCard("BATERÍA", "bolt")
        self.card_ready = StatCard("MONITORES", "check")
        for c in (self.card_mil, self.card_dtc, self.card_volt, self.card_ready):
            cards.addWidget(c, 1)
        lay.addLayout(cards)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        g1 = QGroupBox("INFORMACIÓN DEL VEHÍCULO")
        l1 = QVBoxLayout(g1)
        self.tbl_info = make_table(["Dato", "Valor"], stretch_col=1)
        l1.addWidget(self.tbl_info)
        split.addWidget(g1)

        g2 = QGroupBox("CÓDIGOS DE FALLA DETECTADOS")
        l2 = QVBoxLayout(g2)
        self.tbl_dtc = make_table(["Código", "Tipo", "ECU", "Descripción"], stretch_col=3)
        l2.addWidget(self.tbl_dtc)
        split.addWidget(g2)
        split.setSizes([480, 620])
        lay.addWidget(split, 1)

    def full_scan(self):
        if not self.app.require_connection():
            return
        self.btn_scan.setEnabled(False)
        self.lbl_state.setText("Escaneando...")
        sc = self.app.scanner

        def job():
            prog = self.app.worker.progress.emit
            prog("Leyendo PIDs soportados...")
            if not sc.all_supported:
                sc.discover_pids()
            prog("Leyendo información del vehículo (Modo 09)...")
            info = sc.vehicle_info()
            prog("Leyendo datos generales...")
            misc = sc.misc_info()
            prog("Leyendo códigos de falla (Modos 03/07/0A)...")
            dtcs = sc.read_dtcs()
            prog("Leyendo monitores de preparación...")
            rd = sc.readiness()
            voltage = sc.elm.read_voltage()
            return {"info": info, "misc": misc, "dtcs": dtcs, "readiness": rd, "voltage": voltage}

        def done(res):
            self.btn_scan.setEnabled(True)
            self.lbl_state.setText("Escaneo completo terminado.")
            self.app.apply_full_scan(res)

        def err(msg):
            self.btn_scan.setEnabled(True)
            self.lbl_state.setText(f"Error: {msg}")

        self.app.worker.submit(job, on_done=done, on_error=err)

    def show_info(self, info, misc, voltage, readiness):
        rows = []
        rows.append([item("VIN", bold=True), item(info.get("vin") or "No disponible", bold=True)])
        rows.append(["Protocolo", self.app.elm.protocol_name if self.app.elm else ""])
        rows.append(["Adaptador", self.app.elm.version if self.app.elm else ""])
        rows.append(["Voltaje batería", f"{voltage:.1f} V" if voltage else "N/D"])
        if info.get("ecus"):
            rows.append(["ECUs OBD que responden", ", ".join(info["ecus"])])
        for k, v in misc.items():
            rows.append([k, v])
        for ecu, cal in info.get("calid", []):
            rows.append([f"Calibración ({ecu})", cal])
        for ecu, cvn in info.get("cvn", []):
            rows.append([f"CVN ({ecu})", cvn])
        for ecu, name in info.get("ecu_names", []):
            rows.append([f"Nombre ECU ({ecu})", name])
        for r in readiness:
            c, i = r.summary
            rows.append([f"Readiness ({r.ecu})", f"{c} completos, {i} incompletos — {r.ignition}"])
        fill_table(self.tbl_info, rows)
        mil = any(r.mil for r in readiness)
        if readiness:
            if mil:
                self.card_mil.set("Encendida", "La luz MIL está activa", theme.DANGER)
            else:
                self.card_mil.set("Apagada", "Sin luz de falla", theme.SUCCESS)
            done = sum(r.summary[0] for r in readiness)
            total = done + sum(r.summary[1] for r in readiness)
            color = theme.SUCCESS if total and done == total else theme.WARNING
            self.card_ready.set(f"{done} / {total}", "completos" if total else "sin monitores", color)
        if voltage:
            color = theme.SUCCESS if voltage >= 12.2 else (theme.WARNING if voltage >= 11.8 else theme.DANGER)
            self.card_volt.set(f"{voltage:.1f} V", "Voltaje en el conector OBD", color)

    def show_dtcs(self, dtcs):
        rows = []
        for d in dtcs:
            rows.append([item(d.code, dtc_color(d.kind), True), item(d.kind, dtc_color(d.kind)), d.ecu, d.description])
        if not dtcs:
            rows.append([item("—", GREEN), item("Sin códigos", GREEN), "", "No hay códigos almacenados, pendientes ni permanentes"])
        fill_table(self.tbl_dtc, rows)
        kinds = {}
        for d in dtcs:
            kinds[d.kind] = kinds.get(d.kind, 0) + 1
        sub = " · ".join(f"{n} {k.lower()}{'s' if n > 1 else ''}" for k, n in kinds.items()) or "Sin códigos"
        color = theme.DANGER if kinds.get("Almacenado") or kinds.get("Permanente") else (theme.WARNING if dtcs else theme.SUCCESS)
        self.card_dtc.set(str(len(dtcs)), sub, color)


# ====================================================================== DTC
class DtcTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.dtcs = []
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn_read = QPushButton("Leer códigos")
        theme.set_variant(self.btn_read, "primary")
        self.btn_read.clicked.connect(self.read)
        self.btn_clear = QPushButton("Borrar códigos (Modo 04)")
        theme.set_variant(self.btn_clear, "danger")
        self.btn_clear.clicked.connect(self.clear)
        self.btn_web = QPushButton("Buscar código seleccionado en la web")
        self.btn_web.clicked.connect(self.search_web)
        top.addWidget(self.btn_read)
        top.addWidget(self.btn_clear)
        top.addWidget(self.btn_web)
        top.addStretch(1)
        lay.addLayout(top)
        self.lbl = hint_label("Almacenados = confirmados (encienden MIL). Pendientes = detectados en un ciclo, aún no confirmados. Permanentes = no se borran con Modo 04, solo cuando el monitor pasa.")
        lay.addWidget(self.lbl)
        self.tbl = make_table(["Código", "Tipo", "ECU", "Sistema", "Descripción"], stretch_col=4)
        self.tbl.doubleClicked.connect(lambda _: self.search_web())
        lay.addWidget(self.tbl, 1)

    def read(self):
        if not self.app.require_connection():
            return
        self.btn_read.setEnabled(False)

        def done(dtcs):
            self.btn_read.setEnabled(True)
            self.app.session["dtcs"] = [d.to_dict() for d in dtcs]
            self.show_dtcs(dtcs)
            self.app.summary_tab.show_dtcs(dtcs)
            self.app.set_status(f"{len(dtcs)} código(s) leído(s)")

        def err(msg):
            self.btn_read.setEnabled(True)
            self.app.set_status(f"Error: {msg}")

        self.app.worker.submit(self.app.scanner.read_dtcs, on_done=done, on_error=err)

    def show_dtcs(self, dtcs):
        from core.dtc import SYSTEM_NAMES

        self.dtcs = dtcs
        rows = []
        for d in dtcs:
            rows.append([
                item(d.code, dtc_color(d.kind), True),
                item(d.kind, dtc_color(d.kind)),
                d.ecu,
                SYSTEM_NAMES.get(d.code[0], ""),
                d.description,
            ])
        fill_table(self.tbl, rows)

    def clear(self):
        if not self.app.require_connection():
            return
        resp = QMessageBox.warning(
            self,
            "Borrar códigos de falla",
            "Esto borrará los códigos almacenados y pendientes, el freeze frame y "
            "REINICIARÁ todos los monitores de preparación (readiness).\n\n"
            "Si tienes verificación vehicular próxima, el auto no pasará hasta completar los ciclos de manejo.\n\n"
            "Recomendación: encendido en ON con motor apagado.\n\n¿Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return

        def done(res):
            ok, errors = res
            if ok:
                QMessageBox.information(self, "Borrado", "La ECU confirmó el borrado de códigos.")
                self.read()
            else:
                QMessageBox.warning(self, "Borrado", f"La ECU no confirmó el borrado. {errors}")

        def err(msg):
            QMessageBox.critical(self, "Borrado", f"No se pudo borrar: hubo un error de comunicación.\n\n{msg}\n\n"
                                 "Los códigos siguen guardados. Revisa la conexión y vuelve a intentar.")

        self.app.worker.submit(self.app.scanner.clear_dtcs, on_done=done, on_error=err)

    def search_web(self):
        row = self.tbl.currentRow()
        if row < 0:
            return
        code = self.tbl.item(row, 0).text()
        q = f"{code} {self.tbl.item(row, 4).text()}"
        QDesktopServices.openUrl(QUrl(f"https://www.google.com/search?q={quote_plus(q)}"))


# ====================================================================== Readiness
class ReadinessTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn = QPushButton("Leer monitores")
        theme.set_variant(self.btn, "primary")
        self.btn.clicked.connect(self.read)
        top.addWidget(self.btn)
        self.lbl = QLabel("")
        top.addWidget(self.lbl, 1)
        lay.addLayout(top)
        self.tbl = make_table(["ECU", "Monitor", "Estado"], stretch_col=1)
        lay.addWidget(self.tbl, 1)

    def read(self):
        if not self.app.require_connection():
            return

        def done(rd):
            self.app.session["readiness"] = [
                {"ecu": r.ecu, "mil": r.mil, "dtc_count": r.dtc_count, "ignition": r.ignition, "monitors": r.monitors}
                for r in rd
            ]
            self.show_readiness(rd)

        self.app.worker.submit(self.app.scanner.readiness, on_done=done)

    def show_readiness(self, rd):
        rows = []
        texts = []
        for r in rd:
            c, i = r.summary
            texts.append(f"{r.ecu}: MIL {'ENCENDIDA' if r.mil else 'apagada'}, {r.dtc_count} DTC, {c} completos / {i} incompletos ({r.ignition})")
            for name, state in r.monitors:
                color = {"Completo": GREEN, "Incompleto": RED}.get(state, GRAY)
                rows.append([r.ecu, name, item(state, color, state != "No soportado")])
        fill_table(self.tbl, rows)
        self.lbl.setText("\n".join(texts))


# ====================================================================== Freeze frame
class FreezeTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn = QPushButton("Leer freeze frame")
        theme.set_variant(self.btn, "primary")
        self.btn.clicked.connect(self.read)
        top.addWidget(self.btn)
        self.lbl = hint_label("Instantánea de sensores guardada por la ECU en el momento en que se registró el código de falla.")
        top.addWidget(self.lbl, 1)
        lay.addLayout(top)
        self.tbl = make_table(["PID", "Parámetro", "Valor", "Unidad", "ECU"], stretch_col=1)
        lay.addWidget(self.tbl, 1)

    def read(self):
        if not self.app.require_connection():
            return
        self.btn.setEnabled(False)

        def job():
            sc = self.app.scanner
            if not sc.all_supported:
                sc.discover_pids()
            return sc.freeze_frame(0)

        def done(res):
            self.btn.setEnabled(True)
            trigger, rows = res
            self.app.session["freeze"] = {"trigger": trigger, "rows": rows}
            if not trigger:
                self.lbl.setText("No hay freeze frame almacenado (no hay DTC que lo haya generado).")
                fill_table(self.tbl, [])
                return
            self.lbl.setText(f"Freeze frame generado por: {trigger}")
            fill_table(self.tbl, [[f"{p:02X}", n, item(v, bold=True), u, e] for p, n, v, u, e in rows])

        def err(msg):
            self.btn.setEnabled(True)
            self.lbl.setText(f"Error: {msg}")

        self.app.worker.submit(job, on_done=done, on_error=err)


# ====================================================================== Modo 06
class Mode06Tab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.results = []
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn = QPushButton("Leer pruebas de monitores (Modo 06)")
        theme.set_variant(self.btn, "primary")
        self.btn.clicked.connect(self.read)
        top.addWidget(self.btn)
        self.chk_fail = QCheckBox("Mostrar solo fuera de límite")
        self.chk_fail.toggled.connect(self.render)
        top.addWidget(self.chk_fail)
        top.addStretch(1)
        lay.addLayout(top)
        info = QLabel(
            "Resultados internos de las pruebas que la ECU realiza a catalizador, sensores O2, EVAP, EGR y fallas de encendido. "
            "Un valor cerca del límite indica una falla en desarrollo aunque todavía no haya código. Las pruebas con TID ≥ $80 son definidas por el fabricante."
        )
        info.setObjectName("hint")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.tbl = make_table(["ECU", "MID", "Monitor", "TID", "Prueba", "Valor", "Mín", "Máx", "Unidad", "Resultado"], stretch_col=4)
        lay.addWidget(self.tbl, 1)

    def read(self):
        if not self.app.require_connection():
            return
        self.btn.setEnabled(False)

        def done(res):
            self.btn.setEnabled(True)
            self.results = res
            self.app.session["mode06"] = [
                {
                    "ecu": r.ecu, "mid": r.mid, "tid": r.tid, "mid_name": r.mid_name, "tid_name": r.tid_name,
                    "value": r.fmt(r.value), "min": r.fmt(r.min), "max": r.fmt(r.max), "unit": r.unit, "passed": r.passed,
                }
                for r in res
            ]
            self.render()
            self.app.set_status(f"Modo 06: {len(res)} pruebas")

        def err(msg):
            self.btn.setEnabled(True)
            QMessageBox.warning(self, "Modo 06", msg)

        self.app.worker.submit(self.app.scanner.mode06, self.app.worker.progress.emit, on_done=done, on_error=err)

    def render(self):
        rows = []
        for r in self.results:
            if self.chk_fail.isChecked() and r.passed:
                continue
            res_item = item("OK", GREEN, True) if r.passed else item("FALLA", RED, True)
            rows.append([
                r.ecu, f"${r.mid:02X}", r.mid_name, f"${r.tid:02X}", r.tid_name,
                item(r.fmt(r.value), bold=True), r.fmt(r.min), r.fmt(r.max), r.unit, res_item,
            ])
        fill_table(self.tbl, rows)
