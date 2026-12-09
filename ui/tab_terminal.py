"""
Terminal ELM327: comandos AT y peticiones OBD/UDS en crudo.
"""

from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# Servicios que modifican la ECU: se piden confirmación antes de enviarlos
RISKY_SERVICES = {
    0x08: "Control de componente a bordo (Modo 08)",
    0x10: "Cambio de sesión de diagnóstico",
    0x11: "Reinicio de ECU",
    0x27: "Acceso de seguridad",
    0x28: "Control de comunicación",
    0x2E: "Escritura de datos (WriteDataByIdentifier)",
    0x2F: "Control de entradas/salidas (actuadores)",
    0x31: "Control de rutinas",
    0x34: "Solicitud de descarga (programación)",
    0x35: "Solicitud de carga",
    0x36: "Transferencia de datos (programación)",
    0x37: "Fin de transferencia",
    0x3B: "Escritura de datos (KWP)",
    0x3D: "Escritura en memoria",
    0x85: "Control de configuración de DTC",
}

QUICK = ["ATI", "ATRV", "ATDP", "ATDPN", "0100", "0902", "03", "ATSH7DF", "ATCRA"]


class TerminalTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.history = []
        self.hidx = 0
        lay = QVBoxLayout(self)
        info = QLabel(
            "Envía comandos AT o peticiones hexadecimales tal cual al adaptador. Encabezados (ATH1) y espacios (ATS1) están activos. "
            "Ejemplo UDS: ATSH760 → ATCRA768 → 22F190. Recuerda volver a ATSH7DF y ATCRA (sin argumento) para OBD normal."
        )
        info.setWordWrap(True)
        info.setObjectName("hint")
        lay.addWidget(info)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setObjectName("console")
        lay.addWidget(self.out, 1)

        quick = QHBoxLayout()
        for q in QUICK:
            b = QPushButton(q)
            b.setProperty("variant", "ghost")
            b.clicked.connect(lambda _=False, c=q: self.send(c))
            quick.addWidget(b)
        b_clear = QPushButton("Limpiar")
        b_clear.clicked.connect(self.out.clear)
        quick.addWidget(b_clear)
        quick.addStretch(1)
        lay.addLayout(quick)

        row = QHBoxLayout()
        self.ed = QLineEdit()
        self.ed.setObjectName("console")
        self.ed.setPlaceholderText("Comando (ej. 010C, ATRV, 22F190) y Enter — flechas arriba/abajo para historial")
        self.ed.returnPressed.connect(lambda: self.send(self.ed.text()))
        self.ed.installEventFilter(self)
        row.addWidget(self.ed, 1)
        btn = QPushButton("Enviar")
        btn.setProperty("variant", "primary")
        btn.clicked.connect(lambda: self.send(self.ed.text()))
        row.addWidget(btn)
        lay.addLayout(row)

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent, Qt

        if obj is self.ed and event.type() == QEvent.KeyPress and self.history:
            if event.key() == Qt.Key_Up:
                self.hidx = max(0, self.hidx - 1)
                self.ed.setText(self.history[self.hidx])
                return True
            if event.key() == Qt.Key_Down:
                self.hidx = min(len(self.history), self.hidx + 1)
                self.ed.setText(self.history[self.hidx] if self.hidx < len(self.history) else "")
                return True
        return super().eventFilter(obj, event)

    def append(self, text):
        self.out.moveCursor(QTextCursor.End)
        self.out.insertPlainText(text + "\n")
        self.out.moveCursor(QTextCursor.End)

    def send(self, cmd):
        cmd = cmd.strip()
        if not cmd:
            return
        if not self.app.require_connection(allow_adapter_only=True):
            return
        compact = cmd.replace(" ", "").upper()
        if not compact.startswith("AT") and len(compact) >= 2:
            try:
                sid = int(compact[:2], 16)
            except ValueError:
                sid = None
            if sid in RISKY_SERVICES:
                resp = QMessageBox.warning(
                    self,
                    "Comando con efecto en la ECU",
                    f"El servicio 0x{sid:02X} ({RISKY_SERVICES[sid]}) puede modificar el comportamiento o la memoria de la ECU.\n\n"
                    "Úsalo solo si sabes exactamente lo que hace en este vehículo. ¿Enviar?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if resp != QMessageBox.Yes:
                    return
        self.history.append(cmd)
        self.hidx = len(self.history)
        self.ed.clear()
        self.app.live_tab.stop()
        self.append(f"> {cmd}")

        def job():
            elm = self.app.elm
            raw = elm.send_raw(compact, timeout=10.0)
            # El terminal puede cambiar el direccionamiento: invalidar la caché
            elm._current_header = None
            elm._current_cra = None
            elm._current_priority = None
            if compact in ("ATZ", "ATD", "ATWS") or compact in ("ATH0", "ATS0", "ATE1", "ATL1", "ATCAF0"):
                for c in ("ATE0", "ATL0", "ATS1", "ATH1", "ATCAF1"):
                    elm.at(c)
                raw += "\r[La app restauró ATE0 ATL0 ATS1 ATH1 ATCAF1 para que el parser siga funcionando]"
            return raw

        def done(raw):
            lines = [ln for ln in raw.replace("\n", "\r").split("\r") if ln.strip()]
            self.append("\n".join(lines) if lines else "(sin respuesta)")

        def err(msg):
            self.append(f"ERROR: {msg}")

        self.app.worker.submit(job, on_done=done, on_error=err)
