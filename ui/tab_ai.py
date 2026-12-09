"""
Panel "Explicar con IA": envía los datos del escaneo a Claude y muestra la explicación mientras se escribe,
con preguntas de seguimiento. La llamada corre en un hilo aparte (no bloquea el hilo del ELM327).
"""

import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core import ai
from ui import theme
from ui.common import hint_label

WELCOME = """### Explicación con IA (Claude Opus 5.5)

Presiona **Explicar el escaneo actual** después de un Escaneo completo, o usa **Explicar con IA** en el Historial
para un escaneo guardado.

La IA recibe los códigos, monitores, freeze frame, Modo 06, datos en vivo, las pruebas de motor y batería, y el escaneo
anterior del mismo auto. **No se envía el VIN**, solo marca, modelo y año.

Después puedes hacer preguntas de seguimiento, por ejemplo: *¿Puedo manejar así a carretera?* o
*¿Cómo cambio la bujía del cilindro 1?*
"""


class AiPanel(QWidget):
    sig_text = Signal(str)
    sig_done = Signal(str)
    sig_error = Signal(str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.conv = None
        self.source = None          # ("current", None) o ("history", sid)
        self.session_data = None
        self.streaming = ""
        self.busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)

        top = QHBoxLayout()
        self.btn_explain = QPushButton("Explicar el escaneo actual")
        theme.set_variant(self.btn_explain, "primary")
        self.btn_explain.setMinimumHeight(36)
        self.btn_explain.setCursor(Qt.PointingHandCursor)
        self.btn_explain.clicked.connect(self.explain_current)
        self.btn_new = QPushButton("Nueva conversación")
        self.btn_new.clicked.connect(self.reset)
        self.btn_stop = QPushButton("Detener")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop)
        for b in (self.btn_explain, self.btn_new, self.btn_stop):
            top.addWidget(b)
        self.lbl_source = hint_label("")
        top.addWidget(self.lbl_source, 1)
        self.lbl_cost = QLabel("")
        self.lbl_cost.setObjectName("statSub")
        top.addWidget(self.lbl_cost)
        self.btn_key = QPushButton("Clave de IA")
        theme.set_variant(self.btn_key, "ghost")
        self.btn_key.clicked.connect(self.configure_key)
        top.addWidget(self.btn_key)
        lay.addLayout(top)

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setStyleSheet("QTextBrowser { padding: 14px 18px; font-size: 10.5pt; }")
        lay.addWidget(self.view, 1)

        row = QHBoxLayout()
        self.ed_q = QLineEdit()
        self.ed_q.setPlaceholderText("Haz una pregunta de seguimiento…")
        self.ed_q.returnPressed.connect(self.send_question)
        self.btn_send = QPushButton("Enviar")
        self.btn_send.clicked.connect(self.send_question)
        row.addWidget(self.ed_q, 1)
        row.addWidget(self.btn_send)
        lay.addLayout(row)
        lay.addWidget(hint_label(
            "La IA orienta, pero puede equivocarse: confirma revisando la pieza antes de comprar refacciones. "
            "Cada explicación cuesta centavos de dólar de tu saldo en Anthropic."
        ))

        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.render)
        self.sig_text.connect(self._on_text)
        self.sig_done.connect(self._on_done)
        self.sig_error.connect(self._on_error)
        self.reset()

    # ------------------------------------------------------------------ clave
    def configure_key(self):
        current = ai.load_api_key()
        text, ok = QInputDialog.getText(
            self, "Clave de IA",
            "Pega tu clave de la API de Anthropic (empieza con sk-ant-).\n"
            "Créala en platform.claude.com → API Keys. Se guarda cifrada solo en esta computadora.\n"
            "Deja el campo vacío para borrarla.\n\n"
            f"Actual: {ai.mask_key(current) or 'ninguna'}",
            QLineEdit.Password,
        )
        if not ok:
            return bool(current)
        text = text.strip()
        if text and not text.startswith("sk-ant-"):
            QMessageBox.warning(self, "Clave de IA", "Esa no parece una clave de Anthropic (debe empezar con sk-ant-).")
            return False
        try:
            ai.save_api_key(text)
        except OSError as exc:
            QMessageBox.warning(self, "Clave de IA", str(exc))
            return False
        self.app.set_status("Clave de IA guardada" if text else "Clave de IA borrada")
        return bool(text)

    # ------------------------------------------------------------------ inicio
    def explain_current(self):
        s = self.app.current_session()
        if not (s.get("readiness") or s.get("dtcs") or s.get("live") or s.get("battery_test") or s.get("ev_battery")):
            QMessageBox.information(self, "Explicar con IA", "Primero haz un Escaneo completo (o alguna prueba) para tener datos.")
            return
        self._start(s, self._previous(s), ("current", None), "Escaneo actual")

    def _previous(self, s):
        h = self.app.history
        if self.app.session_id and s.get("vin"):
            prev_id = h.previous_session(s["vin"], self.app.session_id)
            return h.session_data(prev_id) if prev_id else None
        return None

    def explain_step(self, question):
        """Pregunta sobre un paso del checkout: sigue la conversación actual o empieza una con el escaneo actual."""
        if self.busy:
            QMessageBox.information(self, "Explicar con IA", "Espera a que termine la respuesta en curso.")
            return
        if self.conv and self.source == ("current", None):
            self._ask(question)
            return
        s = self.app.current_session()
        self._start(s, self._previous(s), ("current", None), "Escaneo actual · paso del checkout",
                    first_question=question)

    def explain_session(self, sid, data, previous):
        self._start(data, previous, ("history", sid), f"Escaneo #{sid} del historial")

    def _start(self, session, previous, source, label, first_question=None):
        if self.busy:
            return
        key = ai.load_api_key()
        if not key and not self.configure_key():
            return
        key = ai.load_api_key()
        try:
            self.conv = ai.AiConversation(key, session, previous)
        except ImportError:
            QMessageBox.critical(self, "Explicar con IA", "Falta la librería 'anthropic' en esta instalación.")
            return
        self.source = source
        self.session_data = session
        veh = session.get("vehicle") or {}
        name = " ".join(str(x) for x in (veh.get("make"), veh.get("model"), veh.get("year")) if x)
        self.lbl_source.setText(f"{label}{' · ' + name if name else ''}" + (" · con comparación al anterior" if previous else ""))
        self._ask(first_question)

    def send_question(self):
        q = self.ed_q.text().strip()
        if not q or self.busy:
            return
        if not self.conv:
            QMessageBox.information(self, "Explicar con IA", "Primero pide la explicación de un escaneo.")
            return
        self.ed_q.clear()
        self._ask(q)

    def _ask(self, question):
        conv = self.conv
        self._set_busy(True)
        self.streaming = ""

        def run():
            try:
                text = conv.ask(question, on_text=self.sig_text.emit)
                self.sig_done.emit(text)
            except Exception as exc:  # noqa: BLE001 — se muestra un mensaje amigable
                self.sig_error.emit(ai.friendly_error(exc))

        threading.Thread(target=run, daemon=True, name="claude").start()
        self._timer.start()
        self.render()

    def stop(self):
        if self.conv:
            self.conv.stop_requested = True

    def reset(self):
        if self.busy:
            return
        self.conv = None
        self.source = None
        self.lbl_source.setText("")
        self.lbl_cost.setText("")
        self.view.setMarkdown(WELCOME)

    # ------------------------------------------------------------------ eventos
    def _set_busy(self, on):
        self.busy = on
        for b in (self.btn_explain, self.btn_new, self.btn_send, self.btn_key):
            b.setEnabled(not on)
        self.btn_stop.setEnabled(on)
        if not on and self.conv:
            self.conv.stop_requested = False

    def _on_text(self, chunk):
        self.streaming += chunk

    def _on_done(self, _text):
        self._timer.stop()
        self._set_busy(False)
        self.streaming = ""
        self.render()
        self.lbl_cost.setText(f"Costo de esta conversación: ~{self.conv.cost_usd:.3f} USD")
        self._save()

    def _on_error(self, msg):
        self._timer.stop()
        self._set_busy(False)
        self.streaming = ""
        self.render()
        QMessageBox.warning(self, "Explicar con IA", msg)

    def render(self):
        if not self.conv:
            return
        parts = []
        for t in self.conv.turns:
            if t["role"] == "user":
                parts.append(f"**Tú:** {t['text']}")
            else:
                parts.append(t["text"])
            parts.append("---")
        if self.busy:
            parts.append(self.streaming or "*Analizando los datos del vehículo…*")
        sb = self.view.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 40
        self.view.setMarkdown("\n\n".join(parts))
        if at_bottom or self.busy:
            sb.setValue(sb.maximum())

    def _save(self):
        """Guarda la conversación en la sesión correspondiente del historial."""
        turns = list(self.conv.turns)
        if self.source and self.source[0] == "current":
            self.app.session["ai"] = turns
            self.app.persist_if_connected()
        elif self.source and self.source[0] == "history":
            sid = self.source[1]
            data = dict(self.session_data)
            data["ai"] = turns
            self.app.history.update_session(sid, self.app._session_summary(data), data)
            self.app.history_tab.refresh()
