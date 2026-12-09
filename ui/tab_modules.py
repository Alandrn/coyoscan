"""
Pestaña de módulos: escaneo de ECUs por UDS/KWP2000 (ABS, Airbag, BCM, TCM, etc.).
"""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.uds import PRESETS, ModuleInfo, ModuleScanner
from ui import theme
from ui.common import GREEN, RED, fill_table, item, make_table


class ModulesTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.modules = []
        self.ms = None
        lay = QVBoxLayout(self)

        warn = QLabel(
            "Escaneo experimental de módulos por UDS (ISO 14229) / KWP2000 sobre CAN. Solo lectura de identificación y DTC, "
            "más borrado de DTC con confirmación. Requiere vehículo CAN. Las direcciones varían por marca: si un preset no encuentra módulos usa un barrido completo."
        )
        warn.setWordWrap(True)
        warn.setObjectName("hint")
        lay.addWidget(warn)

        row = QHBoxLayout()
        row.addWidget(QLabel("Marca / lista:"))
        self.cmb = QComboBox()
        self.cmb.addItems(list(PRESETS.keys()))
        self.cmb.setMinimumWidth(330)
        row.addWidget(self.cmb)
        row.addWidget(QLabel("Timeout (ms):"))
        self.spin_to = QSpinBox()
        self.spin_to.setRange(20, 1000)
        self.spin_to.setValue(100)
        row.addWidget(self.spin_to)
        self.btn_scan = QPushButton("Buscar módulos")
        theme.set_variant(self.btn_scan, "primary")
        self.btn_scan.clicked.connect(self.scan)
        self.btn_stop = QPushButton("Detener")
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        self.btn_read_all = QPushButton("Leer todos (ID + DTC)")
        self.btn_read_all.clicked.connect(self.read_all)
        row.addWidget(self.btn_scan)
        row.addWidget(self.btn_stop)
        row.addWidget(self.btn_read_all)
        row.addStretch(1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Módulo manual  TX:"))
        self.ed_tx = QLineEdit()
        self.ed_tx.setPlaceholderText("760 o 18DA28F1")
        self.ed_tx.setMaximumWidth(120)
        row2.addWidget(self.ed_tx)
        row2.addWidget(QLabel("RX:"))
        self.ed_rx = QLineEdit()
        self.ed_rx.setPlaceholderText("768 o 18DAF128")
        self.ed_rx.setMaximumWidth(120)
        row2.addWidget(self.ed_rx)
        self.btn_manual = QPushButton("Agregar y leer")
        self.btn_manual.clicked.connect(self.add_manual)
        row2.addWidget(self.btn_manual)
        row2.addStretch(1)
        lay.addLayout(row2)

        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setFormat("")
        lay.addWidget(self.progress)

        split = QSplitter(Qt.Horizontal)
        left = QGroupBox("MÓDULOS ENCONTRADOS")
        ll = QVBoxLayout(left)
        self.tbl = make_table(["Módulo", "TX", "RX", "Protocolo", "DTC"], stretch_col=0)
        self.tbl.setSortingEnabled(False)
        self.tbl.itemSelectionChanged.connect(self.show_selected)
        ll.addWidget(self.tbl)
        bl = QHBoxLayout()
        self.btn_read = QPushButton("Leer módulo seleccionado")
        self.btn_read.clicked.connect(self.read_selected)
        self.btn_clear = QPushButton("Borrar DTC del módulo")
        theme.set_variant(self.btn_clear, "danger")
        self.btn_clear.clicked.connect(self.clear_selected)
        bl.addWidget(self.btn_read)
        bl.addWidget(self.btn_clear)
        ll.addLayout(bl)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        g1 = QGroupBox("IDENTIFICACIÓN")
        l1 = QVBoxLayout(g1)
        self.tbl_id = make_table(["Dato", "Valor"], stretch_col=1)
        l1.addWidget(self.tbl_id)
        rl.addWidget(g1, 1)
        g2 = QGroupBox("CÓDIGOS DE FALLA DEL MÓDULO")
        l2 = QVBoxLayout(g2)
        self.tbl_dtc = make_table(["Código", "Descripción", "Subtipo (FTB)", "Estado"], stretch_col=1)
        l2.addWidget(self.tbl_dtc)
        self.lbl_dtc = QLabel("")
        self.lbl_dtc.setWordWrap(True)
        l2.addWidget(self.lbl_dtc)
        rl.addWidget(g2, 2)
        split.addWidget(right)
        split.setSizes([450, 700])
        lay.addWidget(split, 1)

        app.worker.progress.connect(self._on_progress_text)

    def set_preset(self, name):
        """Selecciona la lista de direcciones de una marca (si existe)."""
        i = self.cmb.findText(name)
        if i >= 0:
            self.cmb.setCurrentIndex(i)

    def _scanner(self):
        if self.ms is None or self.ms.elm is not self.app.elm:
            self.ms = ModuleScanner(self.app.elm)
        return self.ms

    def _on_progress_text(self, txt):
        if self.btn_stop.isEnabled():
            self.progress.setFormat(txt)
            m = re.match(r"\[(\d+)/(\d+)\]", txt)
            if m:
                self.progress.setValue(int(m.group(1)))

    def _busy(self, on):
        self.btn_scan.setEnabled(not on)
        self.btn_read_all.setEnabled(not on)
        self.btn_read.setEnabled(not on)
        self.btn_clear.setEnabled(not on)
        self.btn_manual.setEnabled(not on)
        self.btn_stop.setEnabled(on)
        if self.app.live_tab:
            self.app.live_tab.stop()

    # ------------------------------------------------------------------ escaneo
    def scan(self):
        if not self.app.require_connection():
            return
        candidates = PRESETS[self.cmb.currentText()]
        ms = self._scanner()
        self.modules = []
        self.render_list()
        self._busy(True)
        self.progress.setRange(0, len(candidates))
        self.progress.setValue(0)
        to = self.spin_to.value()

        def prog(i, n, txt):
            self.app.worker.progress.emit(f"[{i}/{n}] {txt}")

        def job():
            return ms.scan(candidates, timeout_ms=to, progress=prog)

        def done(found):
            self._busy(False)
            self.modules = found
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            self.progress.setFormat(f"{len(found)} módulo(s) encontrado(s)")
            self.app.set_status(f"{len(found)} módulo(s) encontrado(s)")
            self.render_list()
            self.save_session()

        def err(msg):
            self._busy(False)
            self.progress.setFormat("")
            QMessageBox.warning(self, "Escaneo de módulos", msg)

        self.app.worker.submit(job, on_done=done, on_error=err)
        self._progress_conn = True

    def stop(self):
        if self.ms:
            self.ms.stop_requested = True

    def add_manual(self):
        if not self.app.require_connection():
            return
        tx = self.ed_tx.text().strip().upper()
        rx = self.ed_rx.text().strip().upper()
        valid = (len(tx) == 3 and len(rx) == 3) or (len(tx) == 8 and len(rx) == 8)
        try:
            int(tx, 16)
            int(rx, 16)
        except ValueError:
            valid = False
        if not valid:
            QMessageBox.warning(self, "Módulo manual", "Usa IDs de 11 bits (3 dígitos hex, ej. 760/768) o 29 bits (8 dígitos, ej. 18DA28F1/18DAF128).")
            return
        mod = ModuleInfo(tx=tx, rx=rx, name=f"Manual {tx}")
        self.modules.append(mod)
        self.render_list()
        self.tbl.selectRow(len(self.modules) - 1)
        self.read_selected()

    # ------------------------------------------------------------------ lectura
    def read_selected(self):
        mod = self.current()
        if not mod or not self.app.require_connection():
            return
        self._read([mod])

    def read_all(self):
        if not self.modules:
            QMessageBox.information(self, "Módulos", "Primero busca módulos.")
            return
        if not self.app.require_connection():
            return
        self._read(list(self.modules))

    def _read(self, mods):
        ms = self._scanner()
        self._busy(True)
        self.progress.setRange(0, len(mods))
        self.progress.setValue(0)

        def job():
            ms.stop_requested = False
            for i, m in enumerate(mods):
                if ms.stop_requested:
                    break
                ms.read_module(m, progress=self.app.worker.progress.emit)
            return mods

        def done(_):
            self._busy(False)
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            total = sum(len(m.dtcs) for m in mods)
            self.progress.setFormat(f"Lectura terminada: {total} DTC en {len(mods)} módulo(s)")
            self.app.set_status(f"Lectura de módulos terminada: {total} DTC")
            self.render_list()
            self.show_selected()
            self.save_session()

        def err(msg):
            self._busy(False)
            QMessageBox.warning(self, "Lectura de módulo", msg)

        self.app.worker.submit(job, on_done=done, on_error=err)

    def clear_selected(self):
        mod = self.current()
        if not mod or not self.app.require_connection():
            return
        resp = QMessageBox.warning(
            self,
            "Borrar DTC del módulo",
            f"Se enviará el borrado de códigos (servicio 0x14) al módulo:\n\n{mod.name} ({mod.tx})\n\n"
            "Si la falla sigue presente el código volverá a aparecer. En módulos de airbag, "
            "nunca conectes/desconectes componentes con el encendido en ON.\n\n¿Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return
        ms = self._scanner()

        def job():
            ok, msg = ms.clear_module(mod)
            ms.read_module(mod)
            return ok, msg

        def done(res):
            ok, msg = res
            (QMessageBox.information if ok else QMessageBox.warning)(self, "Borrar DTC", msg)
            self.render_list()
            self.show_selected()

        def err(msg):
            QMessageBox.critical(self, "Borrar DTC", f"No se pudo borrar: hubo un error de comunicación.\n\n{msg}\n\n"
                                 "Los códigos del módulo siguen guardados.")

        self.app.worker.submit(job, on_done=done, on_error=err)

    # ------------------------------------------------------------------ vista
    def current(self):
        r = self.tbl.currentRow()
        if 0 <= r < len(self.modules):
            return self.modules[r]
        return None

    def render_list(self):
        rows = []
        for m in self.modules:
            n = len(m.dtcs)
            dtc_item = item(str(n), RED if n else GREEN, True) if (m.identification or m.dtcs or m.dtc_error) else item("—")
            rows.append([item(m.name, bold=True), m.tx, m.rx, m.protocol, dtc_item])
        cur = self.tbl.currentRow()
        fill_table(self.tbl, rows, sortable=False)
        if 0 <= cur < len(rows):
            self.tbl.selectRow(cur)

    def show_selected(self):
        m = self.current()
        if not m:
            fill_table(self.tbl_id, [])
            fill_table(self.tbl_dtc, [])
            self.lbl_dtc.setText("")
            return
        fill_table(self.tbl_id, [[k, v] for k, v in m.identification.items()] or [["", "Sin leer (usa 'Leer módulo seleccionado')"]])
        rows = []
        for d in m.dtcs:
            rows.append([item(d.full_code, RED, True), d.description, d.ftb_text, d.status_text])
        fill_table(self.tbl_dtc, rows)
        if m.dtc_error:
            self.lbl_dtc.setText(m.dtc_error)
        elif m.identification and not m.dtcs:
            self.lbl_dtc.setText("Sin códigos de falla.")
        else:
            self.lbl_dtc.setText("")

    def save_session(self):
        self.app.session["modules"] = [m.to_dict() for m in self.modules]
