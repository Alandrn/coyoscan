"""
Diagnóstico guiado: análisis del escaneo en lenguaje simple, prueba de motor (ralentí + 2500 RPM)
y prueba de batería / sistema de carga.
"""

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core import battery_test as bt
from core.battery_test import BatteryTester
from core.elm327 import ELMError
from core.insights import ENGINE_TEST_PIDS, analyze_engine_test, analyze_session
from ui import theme
from ui.common import FindingList, Segmented, StatCard, hint_label
from ui.tab_ai import AiPanel
from ui.tab_checkout import CheckoutPanel

TONE_COLOR = {bt.OK: theme.SUCCESS, bt.WARN: theme.WARNING, bt.BAD: theme.DANGER, None: theme.MUTED}

IDLE_SECONDS = 30
HIGH_SECONDS = 30
HIGH_RPM = (2200, 2900)
WAIT_HIGH_SECONDS = 60


def _counts_text(findings):
    n = {}
    for f in findings:
        n[f.severity] = n.get(f.severity, 0) + 1
    parts = []
    for sev, word in (("alta", "para atender pronto"), ("media", "para revisar"), ("baja", "menores"), ("ok", "bien")):
        if n.get(sev):
            parts.append(f"{n[sev]} {word}")
    return " · ".join(parts)


class GuidedTab(QWidget):
    engine_tick = Signal(str, float, float)     # fase, rpm, fracción completada
    battery_tick = Signal(float, float)          # voltaje, segundos restantes

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.ev = False
        self._engine_stop = False
        self.tester = None
        self.bat_results = {}
        lay = QVBoxLayout(self)

        self.stack = QStackedWidget()
        self.seg = Segmented(
            ["  Análisis del escaneo  ", "  Reparación paso a paso  ", "  Prueba de motor  ", "  Batería y carga  ", "  Explicar con IA  "], self.stack
        )
        lay.addWidget(self.seg)
        self.stack.addWidget(self._build_analysis())
        self.checkout = CheckoutPanel(app)
        self.stack.addWidget(self.checkout)
        self.checkout.ai_explainer = self.explain_step
        self.stack.addWidget(self._build_engine())
        self.stack.addWidget(self._build_battery())
        self.ai = AiPanel(app)
        self.stack.addWidget(self.ai)
        lay.addWidget(self.stack, 1)

        self.engine_tick.connect(self._on_engine_tick)
        self.battery_tick.connect(self._on_battery_tick)

    # ================================================================== análisis
    def _build_analysis(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        self.btn_analyze = QPushButton("Analizar")
        theme.set_variant(self.btn_analyze, "primary")
        self.btn_analyze.setMinimumHeight(36)
        self.btn_analyze.setCursor(Qt.PointingHandCursor)
        self.btn_analyze.clicked.connect(self.analyze)
        row.addWidget(self.btn_analyze)
        btn_ai = QPushButton("Explicar con IA")
        btn_ai.setCursor(Qt.PointingHandCursor)
        btn_ai.setToolTip("Explicación detallada con Claude (requiere internet y clave de IA)")
        btn_ai.clicked.connect(lambda: (self.open_ai(), self.ai.explain_current()))
        row.addWidget(btn_ai)
        self.lbl_analysis = hint_label(
            "Explica en palabras simples lo que encontró el último Escaneo completo (códigos, monitores, voltaje), "
            "más Módulos, Modo 06 y Datos en vivo si los leíste. Se ejecuta solo al terminar un Escaneo completo."
        )
        row.addWidget(self.lbl_analysis, 1)
        lay.addLayout(row)
        self.list_analysis = FindingList("Todavía no hay análisis. Haz un Escaneo completo en Resumen.")
        lay.addWidget(self.list_analysis, 1)
        return w

    def explain_step(self, fid, i):
        """'Explicar este paso con IA' desde Reparación paso a paso."""
        q = self.checkout.checkout.step_question(fid, i)
        if q:
            self.checkout.publish()
            self.open_ai()
            self.ai.explain_step(q)

    def open_ai(self):
        self.app.show_page(self)
        self.seg.select(4)

    def analyze(self):
        s = self.app.current_session()
        if not s.get("readiness") and not s.get("dtcs") and not s.get("live"):
            QMessageBox.information(self, "Análisis", "Primero haz un Escaneo completo en Resumen.")
            return
        findings = analyze_session(s)
        self.list_analysis.set_findings(findings)
        self.lbl_analysis.setText("Resultado: " + _counts_text(findings) + ".  Ordenado de lo más urgente a lo menos.")
        self.app.session["insights"] = [f.to_dict() for f in findings]

    # ================================================================== prueba de motor
    def _build_engine(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        steps = QFrame()
        steps.setObjectName("card")
        sl = QVBoxLayout(steps)
        sl.setContentsMargins(16, 12, 16, 12)
        sl.setSpacing(4)
        cap = QLabel("CÓMO HACER LA PRUEBA")
        cap.setObjectName("statLabel")
        sl.addWidget(cap)
        for txt in (
            "1.  Motor CALIENTE (aguja de temperatura en el centro), en P o neutral, freno de mano puesto, A/C apagado.",
            f"2.  Presiona Iniciar y deja el motor en ralentí {IDLE_SECONDS} s sin tocar el acelerador.",
            f"3.  Cuando se indique, sube a unas 2500 RPM y mantenlas {HIGH_SECONDS} s (la app te muestra las RPM).",
        ):
            sl.addWidget(QLabel(txt))
        sl.addWidget(hint_label(
            "Detecta fugas de vacío, falta de gasolina, mezcla rica, ralentí inestable, termostato, sensores de oxígeno, "
            "catalizador y voltaje de carga. No aplica a autos eléctricos."
        ))
        lay.addWidget(steps)

        row = QHBoxLayout()
        self.btn_engine = QPushButton("Iniciar prueba")
        theme.set_variant(self.btn_engine, "primary")
        self.btn_engine.setMinimumHeight(36)
        self.btn_engine.clicked.connect(self.start_engine_test)
        self.btn_engine_stop = QPushButton("Detener")
        self.btn_engine_stop.setEnabled(False)
        self.btn_engine_stop.clicked.connect(self.stop_engine_test)
        row.addWidget(self.btn_engine)
        row.addWidget(self.btn_engine_stop)
        self.lbl_phase = QLabel("")
        self.lbl_phase.setStyleSheet("font-size: 12pt; font-weight: 700;")
        row.addWidget(self.lbl_phase, 1)
        self.lbl_rpm = QLabel("")
        self.lbl_rpm.setStyleSheet(f"font-size: 20pt; font-weight: 700; color: {theme.ACCENT_HI};")
        row.addWidget(self.lbl_rpm)
        lay.addLayout(row)
        self.engine_progress = QProgressBar()
        self.engine_progress.setRange(0, 1000)
        self.engine_progress.setValue(0)
        lay.addWidget(self.engine_progress)
        self.list_engine = FindingList("Los resultados aparecerán aquí al terminar la prueba.")
        lay.addWidget(self.list_engine, 1)
        return w

    def start_engine_test(self):
        if not self.app.require_connection():
            return
        sc = self.app.scanner
        if 0x0C not in sc.all_supported:
            QMessageBox.information(self, "Prueba de motor", "El vehículo no reporta RPM por OBD; esta prueba no está disponible.")
            return
        pids = [p for p in ENGINE_TEST_PIDS if p in sc.all_supported]
        self.app.live_tab.stop()
        self._engine_stop = False
        self.btn_engine.setEnabled(False)
        self.btn_engine_stop.setEnabled(True)
        self.list_engine.set_findings([])
        tick = self.engine_tick.emit

        def collect(seconds, label, rpm_range=None):
            data = {p: [] for p in pids}
            t0 = time.monotonic()
            while time.monotonic() - t0 < seconds:
                if self._engine_stop:
                    raise ELMError("Prueba detenida por el usuario.")
                vals = sc.read_pids(pids)
                rpm = vals.get(0x0C, (None,))[0]
                if rpm_range and rpm is not None and not (rpm_range[0] - 300 <= rpm <= rpm_range[1] + 300):
                    tick(f"{label} — vuelve a ~2500 RPM", rpm or 0, (time.monotonic() - t0) / seconds)
                    continue
                for p, (v, _txt, _ecu) in vals.items():
                    if isinstance(v, (int, float)):
                        data[p].append(float(v))
                tick(label, rpm or 0, min(1.0, (time.monotonic() - t0) / seconds))
            return data

        def job():
            idle = collect(IDLE_SECONDS, "Fase 1 de 2: ralentí, no toques el acelerador")
            t0 = time.monotonic()
            while True:
                if self._engine_stop:
                    raise ELMError("Prueba detenida por el usuario.")
                if time.monotonic() - t0 > WAIT_HIGH_SECONDS:
                    raise ELMError("No se alcanzaron las 2500 RPM. Repite la prueba.")
                rpm = sc.read_pids([0x0C]).get(0x0C, (0,))[0] or 0
                tick("Sube a unas 2500 RPM y mantenlas…", rpm, 0)
                if HIGH_RPM[0] <= rpm <= HIGH_RPM[1]:
                    break
            high = collect(HIGH_SECONDS, "Fase 2 de 2: mantén ~2500 RPM", HIGH_RPM)
            return idle, high

        def done(res):
            idle, high = res
            self._engine_done()
            n_high = len(high.get(0x0C, []))
            if n_high < 5:
                # Las RPM estuvieron fuera de rango casi toda la fase 2: no hay datos para un resultado confiable
                self.lbl_phase.setText("No se mantuvieron las ~2500 RPM el tiempo suficiente. Repite la prueba.")
                QMessageBox.warning(self, "Prueba de motor",
                                    f"Solo se obtuvieron {n_high} lecturas a ~2500 RPM. Mantén las RPM estables "
                                    "entre 2200 y 2900 durante toda la fase 2 y repite la prueba.")
                return
            self.lbl_phase.setText("Prueba terminada. Ya puedes soltar el acelerador.")
            findings = analyze_engine_test(idle, high)
            self.list_engine.set_findings(findings)
            self.app.session["engine_test"] = {
                "datetime": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "findings": [f.to_dict() for f in findings],
            }
            self.app.persist_if_connected()

        def err(msg):
            self._engine_done()
            self.lbl_phase.setText(msg)

        self.app.worker.submit(job, on_done=done, on_error=err)

    def stop_engine_test(self):
        self._engine_stop = True

    def _engine_done(self):
        self.btn_engine.setEnabled(True)
        self.btn_engine_stop.setEnabled(False)
        self.lbl_rpm.setText("")
        self.engine_progress.setValue(0)

    def _on_engine_tick(self, phase, rpm, frac):
        self.lbl_phase.setText(phase)
        self.lbl_rpm.setText(f"{rpm:.0f} RPM")
        self.engine_progress.setValue(int(frac * 1000))

    # ================================================================== batería y carga
    def _build_battery(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)

        top = QHBoxLayout()
        self.card_overall = StatCard("RESULTADO GENERAL", "bolt")
        self.card_overall.set("—", "Haz las mediciones en orden")
        top.addWidget(self.card_overall, 2)
        self.lbl_live_v = StatCard("VOLTAJE EN EL ARRANQUE", "pulse")
        self.lbl_live_v.set("—", "Se muestra durante el paso 2")
        top.addWidget(self.lbl_live_v, 1)
        lay.addLayout(top)

        opts = QHBoxLayout()
        self.chk_ev = QCheckBox("Vehículo eléctrico o híbrido (sin motor de arranque)")
        self.chk_ev.toggled.connect(self._set_ev)
        opts.addWidget(self.chk_ev)
        opts.addSpacing(20)
        note = hint_label("El adaptador mide en el conector OBD: puede marcar 0.1-0.3 V menos que en la batería.")
        note.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        opts.addWidget(note, 1)
        lay.addLayout(opts)

        self.steps = {}
        specs = [
            ("rest", "1", "En reposo",
             "Motor APAGADO (idealmente más de 1 hora), encendido en ON sin arrancar, luces y radio apagados."),
            ("crank", "2", "Arranque",
             "Presiona Medir y arranca el motor en los siguientes 10 segundos. Se registra la caída mínima de voltaje."),
            ("idle", "3", "Motor en ralentí", "Motor encendido en ralentí, sin consumos. Mide la carga del alternador."),
            ("load", "4", "Ralentí con consumo",
             "Enciende luces altas, A/C o ventilador al máximo y desempañador trasero. Sube a ~1500 RPM y mide."),
        ]
        for key, num, title, text in specs:
            card = QFrame()
            card.setObjectName("card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(14)
            n = QLabel(num)
            n.setFixedSize(30, 30)
            n.setAlignment(Qt.AlignCenter)
            n.setStyleSheet(f"background: {theme.ACCENT_SOFT}; color: {theme.ACCENT_HI}; border-radius: 15px; font-weight: 700;")
            row.addWidget(n)
            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel(title)
            t.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
            col.addWidget(t)
            d = hint_label(text)
            col.addWidget(d)
            row.addLayout(col, 3)
            val = QLabel("—")
            val.setMinimumWidth(90)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val.setStyleSheet("font-size: 17pt; font-weight: 700;")
            row.addWidget(val)
            verdict = QLabel("")
            verdict.setWordWrap(True)
            verdict.setMinimumWidth(260)
            row.addWidget(verdict, 3)
            btn = QPushButton("Medir")
            btn.setMinimumWidth(90)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.measure(k))
            row.addWidget(btn)
            lay.addWidget(card)
            self.steps[key] = {"card": card, "value": val, "verdict": verdict, "button": btn, "desc": d}
        lay.addStretch(1)
        return w

    def set_vehicle(self, vid):
        """Llamado al identificar el vehículo: marca la casilla de eléctrico si aplica y carga el avance de reparación."""
        if vid is not None and (vid.vin or not self.checkout.vin):
            self.checkout.set_vin(vid.vin)
        if vid and vid.ev and not self.chk_ev.isChecked():
            self.chk_ev.setChecked(True)

    def _set_ev(self, ev):
        self.ev = ev
        self.steps["crank"]["card"].setVisible(not ev)
        self.steps["idle"]["desc"].setText(
            "Vehículo en READY (listo para avanzar). Mide la carga del convertidor DC-DC a la batería de 12 V."
            if ev else "Motor encendido en ralentí, sin consumos. Mide la carga del alternador."
        )
        self.steps["load"]["desc"].setText(
            "En READY, enciende luces altas, ventilador al máximo y desempañador; mide."
            if ev else "Enciende luces altas, A/C o ventilador al máximo y desempañador trasero. Sube a ~1500 RPM y mide."
        )

    def _rpm(self):
        sc = self.app.scanner
        if sc and 0x0C in sc.all_supported:
            r = sc.read_pids([0x0C])
            if 0x0C in r and isinstance(r[0x0C][0], (int, float)):
                return r[0x0C][0]
        return None

    def measure(self, key):
        if not self.app.require_connection():
            return
        self.app.live_tab.stop()
        self.tester = BatteryTester(self.app.elm)
        tester = self.tester
        for s in self.steps.values():
            s["button"].setEnabled(False)
        step = self.steps[key]
        step["verdict"].setText("Midiendo…" if key != "crank" else "¡ARRANCA EL MOTOR AHORA!")
        step["verdict"].setStyleSheet(f"color: {theme.WARNING}; font-weight: 700;")
        ev = self.ev
        rest_v = (self.bat_results.get("rest") or {}).get("value")
        idle_v = (self.bat_results.get("idle") or {}).get("value")

        def job():
            warn = ""
            if key == "crank":
                vmin, samples = tester.crank(12.0, tick=self.battery_tick.emit)
                tone, text = bt.rate_crank(vmin, rest_v)
                return {"value": vmin, "tone": tone, "text": text, "samples": len(samples)}
            rpm = self._rpm()
            if key == "rest" and rpm and rpm > 300:
                warn = "El motor está encendido: apágalo para medir en reposo. "
            if key in ("idle", "load") and not ev and rpm is not None and rpm < 300:
                warn = "El motor parece apagado: enciéndelo para esta medición. "
            v = tester.average(3.0)
            if key == "rest":
                tone, text = bt.rate_rest(v)
            elif key == "idle":
                tone, text = bt.rate_charging(v, ev)
            else:
                tone, text = bt.rate_load(v, idle_v, ev)
            if key == "rest" and (warn or (v and v > 13.2)):
                # Con el motor encendido se mide el alternador, no la batería: no calificar
                return {"value": v, "tone": bt.WARN,
                        "text": "Esto es voltaje de carga, no de reposo. Apaga el motor, espera unos minutos y repite."}
            if warn:
                tone = bt.WARN if tone == bt.OK else tone
            return {"value": v, "tone": tone, "text": warn + text}

        def done(res):
            self._battery_done()
            self.bat_results[key] = res
            self._show_step(key, res)
            self._update_overall()

        def err(msg):
            self._battery_done()
            step["verdict"].setText(msg)
            step["verdict"].setStyleSheet(f"color: {theme.DANGER};")

        self.app.worker.submit(job, on_done=done, on_error=err)

    def _battery_done(self):
        for s in self.steps.values():
            s["button"].setEnabled(True)

    def _show_step(self, key, res):
        step = self.steps[key]
        color = TONE_COLOR.get(res.get("tone"), theme.MUTED)
        v = res.get("value")
        step["value"].setText(f"{v:.2f} V" if v else "—")
        step["value"].setStyleSheet(f"font-size: 17pt; font-weight: 700; color: {color};")
        step["verdict"].setText(res.get("text", ""))
        step["verdict"].setStyleSheet(f"color: {color};")

    def _update_overall(self):
        keys = [k for k in ("rest", "crank", "idle", "load") if not (self.ev and k == "crank")]
        res = {k: (self.bat_results[k]["tone"], self.bat_results[k]["text"]) for k in keys if k in self.bat_results}
        tone, text = bt.overall(res)
        label = {bt.OK: "Bien", bt.WARN: "Atención", bt.BAD: "Problema"}.get(tone, "—")
        missing = len(keys) - len(res)
        sub = text + (f"  (faltan {missing} medición(es))" if missing else "")
        self.card_overall.set(label, sub, TONE_COLOR.get(tone))
        self.app.session["battery_test"] = {
            "ev": self.ev,
            "steps": {k: {kk: vv for kk, vv in self.bat_results[k].items() if kk != "samples"} for k in res},
            "overall": {"tone": tone, "text": text},
        }
        self.app.persist_if_connected()

    def _on_battery_tick(self, v, remaining):
        self.lbl_live_v.set(f"{v:.2f} V", f"Arranca ahora · {max(0, remaining):.0f} s restantes")

