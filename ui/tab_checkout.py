"""
Reparación paso a paso (checkout): sección de Diagnóstico guiado.

"Analizar fallas" junta los códigos OBD (03/07/0A), los de módulos (UDS/KWP) y fallas sin código del escaneo
(voltaje, temperatura) y arma una lista ordenada por prioridad. Cada falla tiene su guía (core/guides.py) con pasos
Fácil → Intermedio → Difícil; el siguiente paso se desbloquea con "No lo solucionó". El avance se guarda por VIN.
"""

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import checkout as co
from core.checks import CHECKS
from core.guides import DIFICIL, FACIL, INTERMEDIO
from ui import theme
from ui.check_runner import run_check
from ui.common import hint_label
from ui.fuses_dialog import open_fuses

log = logging.getLogger(__name__)

LEVEL_COLOR = {FACIL: theme.SUCCESS, INTERMEDIO: theme.WARNING, DIFICIL: theme.DANGER}
SEV_COLOR = {"alta": theme.DANGER, "media": theme.WARNING, "baja": theme.INFO}
SEV_TEXT = {"alta": "Urgente", "media": "Revisar pronto", "baja": "Menor"}
STATUS_COLOR = {co.OPEN: theme.TEXT, co.SOLVED: theme.SUCCESS, co.UNRESOLVED: theme.DANGER}


def _label(text, style="", wrap=True, selectable=False):
    lbl = QLabel(text)
    lbl.setWordWrap(wrap)
    if style:
        lbl.setStyleSheet(style)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def _card():
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(6)
    return f, lay


def _chip(text, color):
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 9px; padding: 1px 8px; "
                      "font-size: 8.5pt; font-weight: 700;")
    return lbl


class CheckoutPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.vin = ""
        self.checkout = co.Checkout()
        self.sel = None
        self.check_runner = self.run_check   # verificaciones automáticas (core/checks.py)
        self._dlg = None
        self.ai_explainer = None      # fn(fid, step_index): lo conecta GuidedTab ("Explicar este paso con IA")
        self._notes = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)

        row = QHBoxLayout()
        self.btn_analyze = QPushButton("Analizar fallas")
        theme.set_variant(self.btn_analyze, "primary")
        self.btn_analyze.setMinimumHeight(36)
        self.btn_analyze.setCursor(Qt.PointingHandCursor)
        self.btn_analyze.clicked.connect(self.analyze)
        row.addWidget(self.btn_analyze)
        self.btn_checks = QToolButton()
        self.btn_checks.setText("Verificaciones  ▾")
        self.btn_checks.setMinimumHeight(36)
        self.btn_checks.setPopupMode(QToolButton.InstantPopup)
        self.btn_checks.setToolTip("Mediciones automáticas con el ELM327 (batería, mezcla, sensores, borrar y verificar)")
        menu = QMenu(self.btn_checks)
        for key, chk in CHECKS.items():
            menu.addAction(chk.title, lambda k=key: self.run_check(k))
        self.btn_checks.setMenu(menu)
        row.addWidget(self.btn_checks)
        self.lbl_top = hint_label(
            "Junta los códigos del Escaneo completo, los de Módulos y fallas sin código (voltaje, temperatura) y te guía "
            "paso a paso, de lo más fácil a lo más difícil. El avance se guarda para este vehículo."
        )
        row.addWidget(self.lbl_top, 1)
        lay.addLayout(row)

        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setMinimumWidth(290)
        self.list.setSpacing(2)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._on_select)
        split.addWidget(self.list)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.detail = QWidget()
        self.detail.setObjectName("checkoutDetail")
        self.detail.setStyleSheet("#checkoutDetail { background: transparent; }")   # sin heredar a los botones
        self.dlay = QVBoxLayout(self.detail)
        self.dlay.setContentsMargins(4, 0, 8, 0)
        self.dlay.setSpacing(8)
        self.scroll.setWidget(self.detail)
        split.addWidget(self.scroll)
        split.setStretchFactor(1, 1)
        split.setSizes([320, 900])
        lay.addWidget(split, 1)
        self.refresh()

    # ------------------------------------------------------------------ datos
    def set_vin(self, vin):
        """Carga el avance guardado del vehículo (se llama al identificarlo)."""
        vin = vin or ""
        if vin == self.vin:
            return
        self.vin = vin
        data = self.app.history.get_vehicle_data(vin, "checkout") if vin else None
        self.checkout = co.Checkout(data)
        self.sel = None
        self.publish()
        self.refresh()

    def publish(self):
        """Pone el resumen del checkout en la sesión (PDF, IA, historial)."""
        if self.checkout.faults:
            self.app.session["checkout"] = self.checkout.summary()
        else:
            self.app.session.pop("checkout", None)

    def _save(self):
        if self.vin:
            self.app.history.set_vehicle_data(self.vin, "checkout", self.checkout.to_dict())
        self.publish()

    def analyze(self):
        s = self.app.current_session()
        if not any(s.get(k) for k in ("dtcs", "readiness", "modules", "live", "voltage")):
            QMessageBox.information(self, "Analizar fallas", "Primero haz un Escaneo completo en Resumen (y, si quieres, "
                                    "lee los Módulos).")
            return
        if s.get("vin") and s["vin"] != self.vin:
            self.set_vin(s["vin"])
        faults = co.collect_faults(s)
        returned = self.checkout.sync(faults)
        self._save()
        self.refresh()
        n_open = sum(1 for it in self.checkout.faults.values() if it["status"] == co.OPEN and it.get("present"))
        if not faults:
            self.lbl_top.setText("No se encontraron fallas en este escaneo. Si el auto se siente raro, haz la Prueba de "
                                 "motor y la de Batería y carga.")
        else:
            self.lbl_top.setText(f"{len(faults)} falla(s) en el escaneo · {n_open} en proceso. Atiéndelas en el orden "
                                 "de la lista (lo más importante arriba).")
        if returned:
            names = ", ".join(self.checkout.label(f) for f in returned)
            QMessageBox.information(self, "Falla que regresó", f"Estas fallas estaban marcadas como solucionadas y "
                                    f"volvieron a aparecer:\n\n{names}\n\nÁbrelas y usa 'Reabrir (la falla regresó)'.")

    # ------------------------------------------------------------------ lista
    def refresh(self):
        keep = self.sel
        self.list.blockSignals(True)
        self.list.clear()
        for fid in self.checkout.ordered():
            it = self.checkout.faults[fid]
            g = self.checkout.guide(fid)
            if it["status"] == co.OPEN:
                state = f"Paso {it['step'] + 1} de {len(g.steps)}"
            else:
                state = co.STATUS_TEXT[it["status"]]
            extra = []
            if not it.get("present", True) and it["status"] != co.SOLVED:
                extra.append("no apareció en el último escaneo")
            if it.get("returned_hint"):
                extra.append("¡regresó!")
            if self.checkout.blocked_by(fid):
                extra.append("primero resuelve otra")
            text = f"{self.checkout.label(fid)}\n{SEV_TEXT[g.severity]} · {state}"
            if extra:
                text += " · " + ", ".join(extra)
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, fid)
            color = STATUS_COLOR.get(it["status"], theme.TEXT)
            if it["status"] == co.OPEN:
                color = SEV_COLOR[g.severity]
            item.setForeground(QColor(color))
            self.list.addItem(item)
        self.list.blockSignals(False)
        target = keep if keep in self.checkout.faults else (self.checkout.ordered() or [None])[0]
        self.sel = target
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == target:
                self.list.setCurrentRow(i)
                break
        self._render()

    def _on_select(self, cur, _prev):
        self.sel = cur.data(Qt.UserRole) if cur else None
        self._render()

    def select(self, fid):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == fid:
                self.list.setCurrentRow(i)
                return

    # ------------------------------------------------------------------ detalle
    def _clear(self):
        self._notes = None
        while self.dlay.count():
            it = self.dlay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _render(self):
        self._clear()
        fid = self.sel
        if not fid or fid not in self.checkout.faults:
            self.dlay.addStretch(1)
            self.dlay.addWidget(hint_label(
                "Haz un Escaneo completo y presiona 'Analizar fallas'.\nLas fallas aparecerán a la izquierda en el orden "
                "en que conviene atenderlas.") if not self.checkout.faults else hint_label("Elige una falla de la lista."))
            self.dlay.addStretch(2)
            return
        it = self.checkout.faults[fid]
        g = self.checkout.guide(fid)

        # ---- encabezado
        card, cl = _card()
        top = QHBoxLayout()
        top.addWidget(_label(self.checkout.label(fid), "font-size: 14pt; font-weight: 700;"), 1)
        top.addWidget(_chip(SEV_TEXT[g.severity], SEV_COLOR[g.severity]), 0, Qt.AlignTop)
        top.addWidget(_chip(co.STATUS_TEXT[it["status"]], STATUS_COLOR[it["status"]]), 0, Qt.AlignTop)
        cl.addLayout(top)
        cl.addWidget(_label(f"Guía: {g.title} · Sistema: {g.system}", f"color: {theme.MUTED};"))
        cl.addWidget(_label(f"<b>¿Puedo manejar?</b> {g.can_drive}",
                            f"color: {SEV_COLOR[g.severity] if g.severity == 'alta' else theme.TEXT};"))
        cl.addWidget(_label(g.explanation))
        cl.addWidget(_label("<b>Causas comunes:</b> " + " · ".join(g.causes), f"color: {theme.MUTED};"))
        src = it.get("sources") or []
        ev = it.get("evidence") or []
        if src or ev:
            lines = []
            if src:
                lines.append("<b>Detectada en:</b> " + ", ".join(src))
            lines += [f"• {e}" for e in ev]
            cl.addWidget(_label("<br>".join(lines), f"color: {theme.MUTED};", selectable=True))
        self.dlay.addWidget(card)

        # ---- dependencias
        blockers = self.checkout.blocked_by(fid)
        if blockers:
            bc, bl = _card()
            bl.addWidget(_label("<b>Primero resuelve:</b> " + ", ".join(self.checkout.label(b) for b in blockers)
                                + ". Esa falla puede estar causando esta; al resolverla, esta puede desaparecer sola.",
                                f"color: {theme.WARNING};"))
            row = QHBoxLayout()
            b = QPushButton(f"Ir a {self.checkout.label(blockers[0])[:40]}")
            b.clicked.connect(lambda _=False, x=blockers[0]: self.select(x))
            row.addWidget(b)
            row.addStretch(1)
            bl.addLayout(row)
            self.dlay.addWidget(bc)

        # ---- estado
        if it.get("returned_hint") or it["status"] == co.SOLVED:
            sc, sl = _card()
            if it.get("returned_hint"):
                sl.addWidget(_label("Esta falla estaba solucionada y volvió a aparecer en el último escaneo.",
                                    f"color: {theme.WARNING}; font-weight: 600;"))
            else:
                n = (it.get("solved_step") or 0) + 1
                sl.addWidget(_label(f"Solucionada en el paso {n}. Si la falla regresa, reábrela para seguir con el "
                                    "siguiente paso.", f"color: {theme.SUCCESS}; font-weight: 600;"))
            row = QHBoxLayout()
            b = QPushButton("Reabrir (la falla regresó)")
            b.clicked.connect(lambda: self._reopen(fid))
            row.addWidget(b)
            row.addStretch(1)
            sl.addLayout(row)
            self.dlay.addWidget(sc)
        elif it["status"] == co.UNRESOLVED:
            uc, ul = _card()
            ul.addWidget(_label("<b>Sin resolver.</b> " + co.workshop_text(it["guide"]), f"color: {theme.DANGER};"))
            row = QHBoxLayout()
            b = QPushButton("Empezar los pasos de nuevo")
            b.clicked.connect(lambda: self._restart(fid))
            row.addWidget(b)
            row.addStretch(1)
            ul.addLayout(row)
            self.dlay.addWidget(uc)

        # ---- pasos
        cap = QLabel("PASOS (DE LO MÁS FÁCIL A LO MÁS DIFÍCIL)")
        cap.setObjectName("statLabel")
        self.dlay.addWidget(cap)
        for i, step in enumerate(g.steps):
            self.dlay.addWidget(self._step_card(fid, i, step))
        self.dlay.addStretch(1)

    def _step_card(self, fid, i, step):
        state = self.checkout.step_state(fid, i)
        rec = self.checkout.faults[fid]["steps"].get(step.key, {})
        card, cl = _card()
        if state == "actual":
            card.setProperty("current", True)      # borde de acento (theme.py)
        head = QHBoxLayout()
        color = theme.TEXT if state != "bloqueado" else theme.FAINT
        head.addWidget(_label(f"<b>Paso {i + 1}</b> · {step.title}", f"color: {color}; font-size: 10.5pt;"), 1)
        head.addWidget(_chip(step.level, LEVEL_COLOR[step.level] if state != "bloqueado" else theme.FAINT), 0, Qt.AlignTop)
        if state == "hecho":
            res = rec.get("result")
            head.addWidget(_chip(co.RESULT_TEXT.get(res, ""), theme.SUCCESS if res == co.R_SOLVED else theme.MUTED),
                           0, Qt.AlignTop)
        elif state == "bloqueado":
            head.addWidget(_chip("Bloqueado", theme.FAINT), 0, Qt.AlignTop)
        cl.addLayout(head)

        if state == "hecho":
            if rec.get("notes"):
                cl.addWidget(_label(f"Notas: {rec['notes']}", f"color: {theme.MUTED};", selectable=True))
            return card
        if state == "bloqueado":
            if self.checkout.faults[fid]["status"] == co.OPEN:
                cl.addWidget(_label("Se desbloquea al marcar 'No lo solucionó' en el paso anterior.",
                                    f"color: {theme.FAINT}; font-size: 9pt;"))
            return card

        # paso actual
        cl.addWidget(_label(step.instructions, selectable=True))
        meta = []
        if step.tools:
            meta.append("<b>Herramientas:</b> " + ", ".join(step.tools))
        meta.append(f"<b>Tiempo:</b> ~{step.minutes} min")
        meta.append(f"<b>Costo:</b> {step.cost}")
        cl.addWidget(_label(" · ".join(meta), f"color: {theme.MUTED};"))
        if step.safety:
            cl.addWidget(_label(f"<b>Seguridad:</b> {step.safety}", f"color: {theme.WARNING};"))
        if step.fuses:
            cl.addWidget(_label(f"<b>Fusibles / relés:</b> {step.fuses}", f"color: {theme.INFO};"))

        extra = QHBoxLayout()
        if step.fuses:
            b = QPushButton("Ver mis diagramas de fusibles")
            b.clicked.connect(lambda: open_fuses(self.app, self.app.vehicle_tab.vid, self))
            extra.addWidget(b)
        if step.check and self.check_runner:
            b = QPushButton("Ejecutar verificación automática")
            b.setToolTip("CoyoScan hace la medición y agrega el resultado como evidencia")
            b.clicked.connect(lambda _=False, k=step.check: self.check_runner(k, fid))
            extra.addWidget(b)
        if self.ai_explainer:
            b = QPushButton("Explicar este paso con IA")
            b.clicked.connect(lambda _=False, n=i: self.ai_explainer(fid, n))
            extra.addWidget(b)
        if extra.count():
            extra.addStretch(1)
            cl.addLayout(extra)

        notes = QPlainTextEdit()
        notes.setPlaceholderText("Notas de este paso (qué encontraste, qué mediste, qué cambiaste)…")
        notes.setPlainText(rec.get("notes", ""))
        notes.setMaximumHeight(70)
        self._notes = notes
        cl.addWidget(notes)
        row = QHBoxLayout()
        b_ok = QPushButton("Esto lo solucionó")
        theme.set_variant(b_ok, "primary")
        b_ok.clicked.connect(lambda: self._solved(fid))
        b_no = QPushButton("No lo solucionó → siguiente paso")
        b_no.clicked.connect(lambda: self._failed(fid))
        row.addWidget(b_ok)
        row.addWidget(b_no)
        row.addStretch(1)
        cl.addLayout(row)
        return card

    # ------------------------------------------------------------------ acciones
    def _note_text(self):
        return self._notes.toPlainText().strip() if self._notes is not None else ""

    def _repair(self, fid, step_title, result, notes):
        if not self.vin:
            return
        try:
            self.app.history.add_repair(self.vin, self.checkout.label(fid), step_title, result, notes)
        except Exception:
            log.exception("No se pudo guardar la reparación en el historial")

    def _solved(self, fid):
        step = self.checkout.current_step(fid)
        notes = self._note_text()
        self.checkout.mark_solved(fid, notes)
        self._repair(fid, step.title if step else "", "solucionado", notes)
        self._save()
        self.refresh()
        self.app.set_status(f"Marcada como solucionada: {self.checkout.label(fid)}")

    def _failed(self, fid):
        step = self.checkout.current_step(fid)
        notes = self._note_text()
        self.checkout.mark_failed(fid, notes)
        self._repair(fid, step.title if step else "", "no solucionó", notes)
        self._save()
        self.refresh()

    def _reopen(self, fid):
        self.checkout.reopen(fid)
        self._repair(fid, "", "regresó", "")
        self._save()
        self.refresh()

    def _restart(self, fid):
        if QMessageBox.question(self, "Empezar de nuevo", "¿Volver al paso 1 de esta falla? Los resultados anteriores "
                                "quedan en el historial de reparaciones.") != QMessageBox.Yes:
            return
        self.checkout.restart(fid)
        self._save()
        self.refresh()

    def run_check(self, key, fid=None):
        """Abre la verificación `key`; su resultado se agrega como evidencia a las fallas abiertas cuya guía la usa."""
        self._dlg = run_check(self.app, key, on_result=lambda r: self._check_result(r, fid), parent=self)

    def _check_result(self, result, fid=None):
        text = result.evidence()
        targets = {fid} if fid in self.checkout.faults else set()
        for f, it in self.checkout.faults.items():
            if it["status"] != co.SOLVED and any(s.check == result.key for s in self.checkout.guide(f).steps):
                targets.add(f)
        for code in result.data.get("returned") or []:
            if code in self.checkout.faults:
                targets.add(code)
        for f in targets:
            self.checkout.add_evidence(f, text)
        self._save()
        self.refresh()
        self.app.set_status(f"{result.title}: {result.conclusion}")

    def add_evidence(self, fid, text):
        if fid in self.checkout.faults:
            self.checkout.add_evidence(fid, text)
            self._save()
            self._render()
