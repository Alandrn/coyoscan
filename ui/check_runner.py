"""
Ventana que ejecuta una verificación automática (core/checks.py) fase por fase.

Cada fase muestra su instrucción; al presionar "Comenzar" la medición corre en el hilo del ELM327 (app.worker) y el
progreso llega por una señal. Al terminar muestra la conclusión y la entrega a `on_result` (el checkout la agrega
como evidencia de la falla). Con el simulador, la ventana "apaga" o "enciende" el motor simulado según la fase.
"""

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from core import checks as ck
from ui import theme
from ui.common import hint_label

log = logging.getLogger(__name__)

TONE_COLOR = {ck.OK: theme.SUCCESS, ck.WARN: theme.WARNING, ck.BAD: theme.DANGER, ck.INFO: theme.INFO}
TONE_WORD = {ck.OK: "Bien", ck.WARN: "Atención", ck.BAD: "Problema", ck.INFO: "Información"}


class CheckDialog(QDialog):
    tick = Signal(str, float)

    def __init__(self, app, key, on_result=None, parent=None):
        super().__init__(parent)
        self.app = app
        self.check = ck.CHECKS[key]
        self.on_result = on_result
        self.results = {}
        self.index = 0
        self.running = False
        self.closing = False
        self.result = None
        self.ctx = ck.Ctx(app.scanner, tick=self.tick.emit, vehicle=dict(app.session.get("vehicle") or {}),
                          modules=list(app.session.get("modules") or []))
        self.setWindowTitle(f"Verificación: {self.check.title}")
        self.setMinimumWidth(560)
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        t = QLabel(self.check.title)
        t.setStyleSheet("font-size: 14pt; font-weight: 700;")
        lay.addWidget(t)
        lay.addWidget(hint_label(self.check.intro))
        self.lbl_phase = QLabel("")
        self.lbl_phase.setObjectName("statLabel")
        lay.addWidget(self.lbl_phase)
        self.lbl_prompt = QLabel("")
        self.lbl_prompt.setWordWrap(True)
        self.lbl_prompt.setStyleSheet("font-size: 11pt;")
        lay.addWidget(self.lbl_prompt)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(8)
        lay.addWidget(self.bar)
        self.lbl_status = hint_label("")
        lay.addWidget(self.lbl_status)
        self.lbl_result = QLabel("")
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_result.hide()
        lay.addWidget(self.lbl_result)

        row = QHBoxLayout()
        self.btn_go = QPushButton("Comenzar")
        theme.set_variant(self.btn_go, "primary")
        self.btn_go.clicked.connect(self._start_phase)
        self.btn_finish = QPushButton("Terminar")
        self.btn_finish.setToolTip("Termina esta medición con lo que ya se juntó")
        self.btn_finish.clicked.connect(self.ctx.stop_event.set)
        self.btn_close = QPushButton("Cancelar")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_go)
        row.addWidget(self.btn_finish)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.tick.connect(self._on_tick)
        self._show_phase()

    # ------------------------------------------------------------------ fases
    def _show_phase(self):
        ph = self.check.phases[self.index]
        n = len(self.check.phases)
        self.lbl_phase.setText(f"PASO {self.index + 1} DE {n}" if n > 1 else "INSTRUCCIONES")
        self.lbl_prompt.setText(ph.prompt)
        self.bar.setValue(0)
        self.lbl_status.setText("Prepara el vehículo y presiona Comenzar." if self.index == 0 else
                                "Cuando estés listo, presiona Continuar.")
        self.btn_go.setText("Comenzar" if self.index == 0 else "Continuar")
        self.btn_go.setEnabled(True)
        self.btn_finish.setVisible(False)

    def _sim_engine(self, engine):
        sim = getattr(getattr(self.app.elm, "transport", None), "simulator", None)
        if sim is not None and engine:
            sim.engine_on = engine == "on"

    def _start_phase(self):
        if self.result is not None:
            self._accept_result()
            return
        if not self.app.require_connection():
            return
        if self.check.needs_can and not self.app.elm.is_can:
            QMessageBox.information(self, self.check.title, "Esta verificación necesita un auto con protocolo CAN "
                                    "(la mayoría de 2008 en adelante).")
            return
        ph = self.check.phases[self.index]
        if self.check.key == ck.CHK_CLEAR and ph.key == "clear":
            mods = [m.get("name") for m in self.ctx.modules if m.get("dtcs")]
            extra = f"\n\nTambién se borrarán estos módulos: {', '.join(mods)}." if mods else ""
            if QMessageBox.warning(
                self, "Borrar códigos",
                "Se borrarán los códigos y el freeze frame, y se reiniciarán los monitores de emisiones (el auto puede "
                "no pasar la verificación vehicular hasta manejar unos días)." + extra + "\n\n¿Continuar?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                return
        self._sim_engine(ph.engine)
        self.running = True
        self.btn_go.setEnabled(False)
        self.btn_finish.setVisible(ph.finish_button or ph.seconds >= 15)
        self.btn_close.setText("Cancelar")
        self.lbl_status.setText("Midiendo…")
        idx = self.index
        self.app.worker.submit(ck.run_phase, self.check, idx, self.ctx, dict(self.results),
                               on_done=lambda res: self._phase_done(idx, res), on_error=self._phase_error)

    def _on_tick(self, text, frac):
        self.lbl_status.setText(text)
        self.bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))

    def _phase_done(self, idx, res):
        self.running = False
        if self.closing:
            self.close()
            return
        self.results[self.check.phases[idx].key] = res
        if idx + 1 < len(self.check.phases):
            self.index = idx + 1
            self._show_phase()
            return
        self._finish()

    def _phase_error(self, msg):
        self.running = False
        if self.closing:
            self.close()
            return
        self.lbl_status.setText(f"Error de comunicación: {msg}")
        self.btn_go.setEnabled(True)
        self.btn_go.setText("Reintentar")
        self.btn_finish.setVisible(False)

    def _finish(self):
        try:
            self.result = self.check.conclude(self.results, self.ctx.vehicle)
        except Exception:
            log.exception("No se pudo concluir la verificación %s", self.check.key)
            self.lbl_status.setText("No se pudo interpretar la medición (detalle en el registro).")
            return
        r = self.result
        color = TONE_COLOR.get(r.tone, theme.INFO)
        html = (f"<p style='color:{color}; font-size:12pt; font-weight:700'>{TONE_WORD.get(r.tone, '')}: "
                f"{r.conclusion}</p>")
        if r.details:
            html += "<ul>" + "".join(f"<li>{d}</li>" for d in r.details) + "</ul>"
        self.lbl_result.setText(html)
        self.lbl_result.show()
        self.lbl_prompt.hide()
        self.lbl_phase.setText("RESULTADO")
        self.bar.setValue(1000)
        self.lbl_status.setText("")
        self.btn_finish.setVisible(False)
        self.btn_go.setText("Guardar como evidencia" if self.on_result else "Listo")
        self.btn_go.setEnabled(True)
        self.btn_close.setText("Cerrar")
        checks = self.app.session.setdefault("checks", {})
        checks[r.key] = r.to_dict()
        if r.key == ck.CHK_CLEAR and "verify" in self.results:
            self.app.session["dtcs"] = self.results["verify"].get("dtcs", [])
            self.app.set_status("Códigos borrados y vueltos a leer. Lee 'Códigos de falla' para ver la lista nueva.")
        self._sim_engine("on")

    def _accept_result(self):
        if self.on_result and self.result is not None:
            self.on_result(self.result)
        self.close()

    def closeEvent(self, event):
        if self.running:
            # la medición sigue en el hilo del ELM: se pide terminar y la ventana se cierra al regresar
            self.closing = True
            self.ctx.stop_event.set()
            self.lbl_status.setText("Terminando la medición…")
            self.btn_close.setEnabled(False)
            event.ignore()
            return
        self._sim_engine("on")
        super().closeEvent(event)


def run_check(app, key, on_result=None, parent=None):
    """Abre la ventana de la verificación `key` (si hay conexión)."""
    if not app.require_connection():
        return None
    dlg = CheckDialog(app, key, on_result, parent)
    dlg.show()
    return dlg
