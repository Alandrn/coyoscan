"""
Ventana principal del escáner OBD-II.
"""

import logging
import os
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.dtc import load_extra_db
from core.elm327 import ELM327, ELMError
from core.parser import PROTOCOL_NAMES
from core.report import build_report_html
from core.scanner import OBDScanner
from core.simulator import SCENARIOS
from core.storage import History, app_data_dir
from core.transport import SerialTransport, SimTransport, TcpTransport, TransportError, list_serial_ports
from ui import theme
from ui.networker import NetWorker
from ui.tab_dashboard import DashboardTab
from ui.tab_guided import GuidedTab
from ui.tab_history import HistoryTab
from ui.tab_live import LiveTab
from ui.tab_modules import ModulesTab
from ui.tab_terminal import TerminalTab
from ui.tab_vehicle import VehicleTab
from ui.tabs_diag import DtcTab, FreezeTab, Mode06Tab, ReadinessTab, SummaryTab
from ui.worker import Worker

log = logging.getLogger(__name__)

APP_TITLE = "CoyoScan"

# (título, subtítulo, icono) en el mismo orden que las páginas
PAGES = [
    ("Resumen", "Estado general del vehículo en un clic", "home"),
    ("Diagnóstico guiado", "Explicación simple, prueba de motor y de batería", "diag"),
    ("Tablero", "Indicadores del motor en tiempo real", "gauge"),
    ("Códigos de falla", "Almacenados, pendientes y permanentes (Modos 03 / 07 / 0A)", "warning"),
    ("Datos en vivo", "Todos los sensores, gráficas y grabación CSV", "chart"),
    ("Monitores", "Preparación (readiness) para verificación de emisiones", "check"),
    ("Freeze frame", "Instantánea de sensores al registrarse la falla", "camera"),
    ("Modo 06", "Resultados de pruebas internas de los monitores", "flask"),
    ("Módulos", "ABS, airbag, carrocería y otros módulos (UDS / KWP2000)", "chip"),
    ("Funciones del vehículo", "Funciones especiales según la marca, detectada por el VIN", "car"),
    ("Terminal", "Comandos AT y hexadecimales directos al adaptador", "terminal"),
    ("Historial", "Vehículos, sesiones guardadas y reportes", "history"),
]


def glyph_icon(name, color=None, size=20):
    """Icono a partir de un glifo de Segoe Fluent Icons, con versión resaltada al seleccionar."""
    icon = QIcon()
    glyph = theme.ICONS.get(name, "")
    modes = ((QIcon.Normal, color or theme.MUTED), (QIcon.Selected, theme.ACCENT_HI), (QIcon.Active, color or theme.TEXT))
    for mode, col in modes:
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(theme.icon_font(size * 0.62))
        p.setPen(QColor(col))
        p.drawText(0, 0, size, size, Qt.AlignCenter, glyph)
        p.end()
        icon.addPixmap(pm, mode)
    return icon


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1380, 880)
        self.setMinimumSize(1100, 700)
        self.elm = None
        self.scanner = None
        self.session = {}
        self.session_id = None   # id en el historial de la sesión de esta conexión
        self.live_tab = None
        self._fade = None
        self.history = History()
        extra = load_extra_db()

        self.worker = Worker()
        self.worker.progress.connect(self.set_status)
        self.worker.log.connect(self._append_log)
        self.worker.connection_lost.connect(self._on_connection_lost)
        self.net = NetWorker()       # consultas a internet (NHTSA), fuera del hilo del ELM327

        self._build_layout()
        self._build_tabs()
        self._build_log_dock()

        self.status_label = QLabel("Desconectado")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().setSizeGripEnabled(False)
        self.refresh_ports()
        self._set_connected_ui(False)
        self.nav.setCurrentRow(0)
        theme.dark_title_bar(self)
        if extra:
            self.set_status(f"{extra} descripciones de DTC adicionales cargadas desde dtc_extra.csv")

    # ------------------------------------------------------------------ construcción
    def _build_layout(self):
        central = QWidget()
        central.setObjectName("central")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._build_header())
        self.tabs = QStackedWidget()
        right.addWidget(self.tabs, 1)
        root.addLayout(right, 1)
        self.setCentralWidget(central)

    def _build_sidebar(self):
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(248)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 18, 0, 14)
        lay.setSpacing(6)

        brand = QHBoxLayout()
        brand.setContentsMargins(18, 0, 14, 10)
        brand.setSpacing(10)
        logo = QLabel()
        pm = QPixmap(theme.resource_path("assets", "coyoscan.png"))
        if not pm.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            pm = pm.scaled(int(42 * dpr), int(42 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            logo.setPixmap(pm)
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        n = QLabel("CoyoScan")
        n.setObjectName("brandName")
        t = QLabel("Diagnóstico OBD-II")
        t.setObjectName("brandTag")
        names.addWidget(n)
        names.addWidget(t)
        brand.addLayout(names, 1)
        lay.addLayout(brand)

        sec = QLabel("MENÚ")
        sec.setObjectName("navSection")
        lay.addWidget(sec)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setCursor(Qt.PointingHandCursor)
        for title, _, icon in PAGES:
            self.nav.addItem(QListWidgetItem(glyph_icon(icon), "  " + title))
        self.nav.setFixedHeight(len(PAGES) * 38 + 6)
        self.nav.currentRowChanged.connect(self._go_to_page)
        lay.addWidget(self.nav)
        lay.addStretch(1)

        # ---- tarjeta de conexión
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(8)
        cap = QLabel("CONEXIÓN")
        cap.setObjectName("statLabel")
        cl.addWidget(cap)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.cmb_port = QComboBox()
        self.cmb_port.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_port.setMinimumContentsLength(8)
        self.cmb_port.view().setMinimumWidth(380)
        self.cmb_port.setToolTip("Puerto del adaptador")
        row.addWidget(self.cmb_port, 1)
        self.btn_refresh = QPushButton(theme.ICONS["refresh"])
        self.btn_refresh.setObjectName("iconButton")
        self.btn_refresh.setFont(theme.icon_font(10))
        self.btn_refresh.setToolTip("Actualizar puertos")
        self.btn_refresh.clicked.connect(self.refresh_ports)
        row.addWidget(self.btn_refresh)
        cl.addLayout(row)
        self.cmb_proto = QComboBox()
        self.cmb_proto.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_proto.setMinimumContentsLength(8)
        self.cmb_proto.view().setMinimumWidth(340)
        self.cmb_proto.setToolTip("Protocolo OBD")
        for k, v in PROTOCOL_NAMES.items():
            if k in ("A", "B", "C"):
                continue
            self.cmb_proto.addItem(f"{k} - {v}", k)
        cl.addWidget(self.cmb_proto)
        self.btn_connect = QPushButton("Conectar")
        self.btn_connect.setMinimumHeight(38)
        self.btn_connect.setCursor(Qt.PointingHandCursor)
        self.btn_connect.clicked.connect(self.toggle_connection)
        cl.addWidget(self.btn_connect)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(12, 4, 12, 4)
        wrap.addWidget(card)
        lay.addLayout(wrap)

        # ---- acciones secundarias
        self.btn_traffic = QPushButton(" Tráfico ELM327")
        self.btn_folder = QPushButton(" Carpeta de datos")
        for b, ic in ((self.btn_traffic, "pulse"), (self.btn_folder, "folder")):
            b.setObjectName("sideAction")
            b.setIcon(glyph_icon(ic))
            b.setCursor(Qt.PointingHandCursor)
            lay.addWidget(b)
        self.btn_traffic.setCheckable(True)
        self.btn_folder.clicked.connect(self.open_data_folder)
        return side

    def _build_header(self):
        head = QFrame()
        head.setObjectName("header")
        lay = QHBoxLayout(head)
        lay.setContentsMargins(28, 16, 24, 16)
        lay.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.lbl_title = QLabel("")
        self.lbl_title.setObjectName("pageTitle")
        self.lbl_subtitle = QLabel("")
        self.lbl_subtitle.setObjectName("pageSubtitle")
        self.lbl_subtitle.setMinimumWidth(10)
        self.lbl_title.setMinimumWidth(10)
        titles.addWidget(self.lbl_title)
        titles.addWidget(self.lbl_subtitle)
        lay.addLayout(titles, 1)

        self.lbl_vehicle = QLabel("")
        self.lbl_vehicle.setObjectName("chip")
        self.lbl_vehicle.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_vehicle.hide()
        self.lbl_volt = QLabel("")
        self.lbl_volt.setObjectName("chip")
        self.lbl_volt.hide()
        self.lbl_conn = QLabel("")
        self.lbl_conn.setObjectName("chip")
        for w in (self.lbl_vehicle, self.lbl_volt, self.lbl_conn):
            lay.addWidget(w, 0, Qt.AlignVCenter)
        lay.addSpacing(8)

        self.btn_save = QPushButton(" Guardar")
        self.btn_save.setToolTip("Guardar la sesión en el historial")
        self.btn_save.clicked.connect(self.save_session)
        self.btn_pdf = QPushButton(" PDF")
        self.btn_pdf.setToolTip("Exportar reporte PDF")
        self.btn_pdf.clicked.connect(lambda: self.export_pdf(self.current_session()))
        for b, ic in ((self.btn_save, "save"), (self.btn_pdf, "report")):
            b.setIcon(glyph_icon(ic, theme.TEXT))
            b.setCursor(Qt.PointingHandCursor)
            lay.addWidget(b, 0, Qt.AlignVCenter)
        return head

    def _build_tabs(self):
        self.summary_tab = SummaryTab(self)
        self.guided_tab = GuidedTab(self)
        self.dashboard_tab = DashboardTab(self)
        self.dtc_tab = DtcTab(self)
        self.live_tab = LiveTab(self)
        self.readiness_tab = ReadinessTab(self)
        self.freeze_tab = FreezeTab(self)
        self.mode06_tab = Mode06Tab(self)
        self.modules_tab = ModulesTab(self)
        self.vehicle_tab = VehicleTab(self)
        self.terminal_tab = TerminalTab(self)
        self.history_tab = HistoryTab(self)
        for w in (
            self.summary_tab, self.guided_tab, self.dashboard_tab, self.dtc_tab, self.live_tab, self.readiness_tab,
            self.freeze_tab, self.mode06_tab, self.modules_tab, self.vehicle_tab, self.terminal_tab, self.history_tab,
        ):
            page = QWidget()
            page.setObjectName("page")
            pl = QVBoxLayout(page)
            pl.setContentsMargins(24, 18, 24, 18)
            pl.addWidget(w)
            w.layout().setContentsMargins(0, 0, 0, 0)
            w.layout().setSpacing(12)
            self.tabs.addWidget(page)
        self.tabs.currentChanged.connect(lambda i: self.nav.setCurrentRow(i))

    def _go_to_page(self, index):
        if index < 0 or index >= self.tabs.count():
            return
        title, subtitle, _ = PAGES[index]
        self.lbl_title.setText(title)
        self.lbl_subtitle.setText(subtitle)
        if self.tabs.currentIndex() != index:
            self.tabs.setCurrentIndex(index)
            self._fade_in(self.tabs.currentWidget())

    def _fade_in(self, widget):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start()
        self._fade = anim

    def show_page(self, widget):
        """Muestra la página que contiene `widget` (una de las pestañas)."""
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).isAncestorOf(widget):
                self.nav.setCurrentRow(i)
                return

    def _build_log_dock(self):
        self.log_dock = QDockWidget("Tráfico ELM327", self)
        self.log_dock.setObjectName("log")
        self.txt_log = QPlainTextEdit()
        self.txt_log.setObjectName("console")
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(4000)
        self.log_dock.setWidget(self.txt_log)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.log_dock)
        self.log_dock.hide()
        self.btn_traffic.toggled.connect(self.log_dock.setVisible)
        self.log_dock.visibilityChanged.connect(self.btn_traffic.setChecked)

    # ------------------------------------------------------------------ util
    def set_status(self, text):
        self.status_label.setText(text)

    def _append_log(self, direction, text):
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.txt_log.appendPlainText(f"{ts} {direction} {text}")

    def require_connection(self, allow_adapter_only=False):
        if self.elm and self.elm.transport.is_open and (self.elm.connected or allow_adapter_only):
            return True
        QMessageBox.information(self, "Sin conexión", "Primero conecta el adaptador al vehículo.")
        return False

    def open_data_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(app_data_dir()))

    def update_live(self):
        """Pide al hilo de datos la unión de PIDs que necesitan Datos en vivo y el Tablero."""
        pids = []
        if self.live_tab.btn_start.isChecked():
            pids += self.live_tab.selected_pids()
        if self.dashboard_tab.active:
            pids += [p for p in self.dashboard_tab.pids() if p not in pids]
        self.worker.set_live(pids)

    def _set_chip(self, label, text, tone=None, tooltip=""):
        label.setText(text)
        label.setToolTip(tooltip)
        label.setVisible(bool(text))
        theme.set_tone(label, tone)

    # ------------------------------------------------------------------ conexión
    def refresh_ports(self):
        self.cmb_port.clear()
        for dev, desc in list_serial_ports():
            self.cmb_port.addItem(f"{dev} — {desc}", ("serial", dev))
        self.cmb_port.addItem("WiFi / TCP (ej. 192.168.0.10:35000)", ("tcp",))
        self.cmb_port.addItem("Simulador (sin vehículo)", ("sim", "base"))
        for key, sc in SCENARIOS.items():
            if key != "base":
                self.cmb_port.addItem(f"Simulador: {sc['title']}", ("sim", key))
        # Preseleccionar un puerto Bluetooth si existe
        for i in range(self.cmb_port.count()):
            if "Bluetooth" in self.cmb_port.itemText(i) or "VEEPEAK" in self.cmb_port.itemText(i).upper():
                self.cmb_port.setCurrentIndex(i)
                break

    def toggle_connection(self):
        if self.elm and self.elm.transport.is_open:
            self.disconnect()
        else:
            self.connect()

    def connect(self):
        data = self.cmb_port.currentData()
        if not data:
            return
        if data[0] == "serial":
            transport = SerialTransport(data[1])
        elif data[0] == "tcp":
            text, ok = QInputDialog.getText(self, "Conexión TCP", "Host:puerto", text="192.168.0.10:35000")
            if not ok or not text.strip():
                return
            host, _, port = text.strip().partition(":")
            transport = TcpTransport(host, int(port or 35000))
        else:
            transport = SimTransport(scenario=data[1] if len(data) > 1 else "base")

        self.elm = ELM327(transport, log=lambda d, t: self.worker.log.emit(d, t))
        self.scanner = OBDScanner(self.elm)
        self.worker.scanner = self.scanner
        self.btn_connect.setEnabled(False)
        self.btn_connect.setText("Conectando…")
        self._set_chip(self.lbl_conn, "●  Conectando…", "busy")
        proto = self.cmb_proto.currentData()
        elm = self.elm

        def job():
            info = elm.connect(proto, progress=self.worker.progress.emit)
            self.worker.progress.emit("Detectando PIDs soportados...")
            self.scanner.discover_pids()
            return info

        def done(info):
            self.session = {
                "datetime": datetime.now().isoformat(timespec="seconds"),
                "protocol": info["protocol_name"],
                "adapter": f"{info['version']} {info['device']}".strip(),
                "voltage": info["voltage"],
                "vin": "",
            }
            self.session_id = None
            self.live_tab.reset_stats()
            self._set_connected_ui(True)
            short = info["protocol_name"].split(" (")[0]
            self._set_chip(
                self.lbl_conn, f"●  Conectado · {short}", "ok",
                f"{info['version']}\n{info['protocol_name']}\nECUs: {', '.join(self.scanner.supported.keys())}",
            )
            self._show_voltage(info["voltage"])
            if info.get("obd_generic", True):
                self.set_status("Conectado. Ejecuta 'Escaneo completo' en Resumen.")
            else:
                self.set_status("Conectado al bus CAN, pero el vehículo no responde OBD genérico. "
                                "Usa 'Funciones del vehículo' (p. ej. batería del Leaf) o 'Módulos'.")
            self.live_tab.populate(sorted(self.scanner.all_supported))
            self.show_page(self.summary_tab)

        def err(msg):
            try:
                elm.disconnect()
            except (ELMError, TransportError, OSError):
                log.debug("Error al desconectar tras fallo de conexión", exc_info=True)
            self._set_connected_ui(False)
            self.set_status("Error de conexión")
            QMessageBox.critical(
                self,
                "Error de conexión",
                f"{msg}\n\nRevisa:\n• El VP11 está emparejado en Windows (PIN 1234 o 0000).\n"
                "• Usa el puerto COM 'Saliente' del Bluetooth (Configuración > Bluetooth > Más opciones > Puertos COM).\n"
                "• Encendido del vehículo en ON.\n• Ninguna otra app está usando el puerto.",
            )

        self.worker.submit(job, on_done=done, on_error=err)

    def _show_voltage(self, voltage):
        if not voltage:
            self._set_chip(self.lbl_volt, "")
            return
        tone = "ok" if voltage >= 12.2 else ("busy" if voltage >= 11.8 else "bad")
        self._set_chip(self.lbl_volt, f"{voltage:.1f} V", tone, "Voltaje de la batería")

    def disconnect(self):
        self.live_tab.stop()
        self.dashboard_tab.stop()
        elm = self.elm

        def job():
            elm.disconnect()

        self.worker.submit(job, on_done=lambda _: self._set_connected_ui(False), on_error=lambda _: self._set_connected_ui(False))

    def _on_connection_lost(self, msg):
        self.live_tab.stop()
        self.dashboard_tab.stop()
        if self.elm:
            try:
                self.elm.disconnect()
            except (ELMError, TransportError, OSError):
                log.debug("Error al desconectar tras perder la conexión", exc_info=True)
        self._set_connected_ui(False)
        QMessageBox.warning(self, "Conexión perdida", f"Se perdió la comunicación con el adaptador:\n{msg}")

    def _set_connected_ui(self, connected):
        self.btn_connect.setEnabled(True)
        self.btn_connect.setText("Desconectar" if connected else "Conectar")
        theme.set_variant(self.btn_connect, "danger" if connected else "primary")
        self.cmb_port.setEnabled(not connected)
        self.cmb_proto.setEnabled(not connected)
        self.btn_refresh.setEnabled(not connected)
        if not connected:
            self.dashboard_tab.stop()
            self.dashboard_tab._reset_all()
            self._set_chip(self.lbl_conn, "●  Desconectado")
            self._set_chip(self.lbl_volt, "")
            self.set_status("Desconectado")

    # ------------------------------------------------------------------ resultados
    def apply_full_scan(self, res):
        info, misc, dtcs, rd, voltage = res["info"], res["misc"], res["dtcs"], res["readiness"], res["voltage"]
        self.session.update({
            "vin": info.get("vin", ""),
            "info": info,
            "misc": misc,
            "voltage": voltage,
            "dtcs": [d.to_dict() for d in dtcs],
            "readiness": [
                {"ecu": r.ecu, "mil": r.mil, "dtc_count": r.dtc_count, "ignition": r.ignition, "monitors": r.monitors}
                for r in rd
            ],
        })
        self.summary_tab.show_info(info, misc, voltage, rd)
        self.summary_tab.show_dtcs(dtcs)
        self.dtc_tab.show_dtcs(dtcs)
        self.readiness_tab.show_readiness(rd)
        if voltage:
            self._show_voltage(voltage)
        vin = info.get("vin") or ""
        if vin:
            self.setWindowTitle(f"{APP_TITLE} — {vin}")
            self.vehicle_tab.set_vin(vin)
        self.guided_tab.checkout.analyze()      # reparación paso a paso: agrega fallas nuevas y guarda el avance
        self._persist_session()
        self.guided_tab.analyze()
        self.set_status(
            f"Escaneo completo: {len(dtcs)} DTC, MIL {'ENCENDIDA' if any(r.mil for r in rd) else 'apagada'} — guardado en el historial"
        )

    def on_vehicle_changed(self, vid, pkg):
        """Llamado por la página Funciones del vehículo al identificar o elegir el vehículo."""
        guided = getattr(self, "guided_tab", None)
        if guided:
            guided.set_vehicle(vid)
        if getattr(self, "modules_tab", None) and vid.vin:
            self.modules_tab.set_preset(pkg.modules_preset)
        if vid.vin or vid.make:
            self.session["vehicle"] = vid.to_session()
            text = f"{vid.label}  ·  {vid.vin}" if vid.make and vid.vin else (vid.label if vid.make else f"VIN  {vid.vin}")
            self._set_chip(self.lbl_vehicle, text, None, "Vehículo identificado")

    def persist_if_connected(self):
        """Guarda en el historial los resultados de pruebas si hay una sesión activa."""
        if self.session:
            self._persist_session()

    def current_session(self):
        s = dict(self.session)
        s.setdefault("datetime", datetime.now().isoformat(timespec="seconds"))
        live = self.live_tab.snapshot()
        if live:
            s["live"] = live
        return s

    @staticmethod
    def _session_summary(s):
        n_dtc = len(s.get("dtcs") or [])
        mil = any(r["mil"] for r in s.get("readiness") or [])
        n_mod = len(s.get("modules") or [])
        n_mod_dtc = sum(len(m["dtcs"]) for m in s.get("modules") or [])
        summary = f"{n_dtc} DTC OBD, MIL {'ON' if mil else 'OFF'}"
        if n_mod:
            summary += f", {n_mod} módulos ({n_mod_dtc} DTC)"
        if s.get("live"):
            summary += f", {len(s['live'])} sensores en vivo"
        return summary

    def _persist_session(self):
        """Inserta la sesión actual en el historial o actualiza la ya guardada de esta conexión."""
        s = self.current_session()
        summary = self._session_summary(s)
        self.history.upsert_vehicle(s.get("vin"), s.get("protocol"))
        if self.session_id is None:
            self.session_id = self.history.save_session(s.get("vin"), summary, s)
        else:
            self.history.update_session(self.session_id, summary, s)
        self.history_tab.refresh()

    def save_session(self):
        if not self.session:
            QMessageBox.information(self, "Guardar", "No hay datos de sesión todavía.")
            return
        notes, ok = QInputDialog.getMultiLineText(self, "Guardar sesión", "Notas (opcional):", self.session.get("notes", ""))
        if not ok:
            return
        self.session["notes"] = notes
        self._persist_session()
        self.set_status("Sesión guardada en el historial (incluye datos en vivo leídos)")

    def export_pdf(self, data):
        if not data:
            QMessageBox.information(self, "Exportar", "No hay datos para exportar.")
            return
        from PySide6.QtPrintSupport import QPrinter

        vin = data.get("vin") or "vehiculo"
        default = os.path.join(os.path.expanduser("~"), f"reporte_{vin}_{datetime.now():%Y%m%d_%H%M}.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar reporte", default, "PDF (*.pdf)")
        if not path:
            return
        doc = QTextDocument()
        doc.setHtml(build_report_html(data, theme.resource_path("assets", "coyoscan.png")))
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(path)
        doc.print_(printer)
        self.set_status(f"Reporte exportado: {path}")

    # ------------------------------------------------------------------ cierre
    def closeEvent(self, event):
        try:
            self.live_tab.stop()
            self.dashboard_tab.stop()
            if self.live_tab.logger:
                self.live_tab.logger.close()
            if self.elm and self.elm.transport.is_open:
                self.elm.disconnect()
        finally:
            self.worker.stop()
        event.accept()
