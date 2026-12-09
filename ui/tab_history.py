"""
Pestaña de historial: autos escaneados, escaneos guardados y comparativa entre lecturas.
"""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.compare import compare_sessions, comparison_html
from core.report import build_report_html
from ui import theme
from ui.common import StatCard, fill_table, hint_label, item, make_table

NO_VIN = "SIN-VIN"


def _fmt_date(s):
    try:
        return datetime.fromisoformat(s).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return s or ""


class HistoryTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.mode = "compare"
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        b_ref = QPushButton("Actualizar")
        b_ref.clicked.connect(self.refresh)
        b_alias = QPushButton("Poner nombre al vehículo")
        b_alias.clicked.connect(self.set_alias)
        b_ai = QPushButton("Explicar con IA")
        b_ai.setToolTip("Explica el escaneo seleccionado con Claude (compara con el anterior)")
        b_ai.clicked.connect(self.explain_ai)
        b_pdf = QPushButton("Exportar escaneo a PDF")
        b_pdf.clicked.connect(self.export_pdf)
        b_del = QPushButton("Eliminar escaneo")
        b_del.setProperty("variant", "danger")
        b_del.clicked.connect(self.delete_session)
        for b in (b_ref, b_alias):
            top.addWidget(b)
        top.addWidget(hint_label("Cada Escaneo completo se guarda solo. Selecciona dos escaneos (Ctrl + clic) para compararlos entre sí."), 1)
        for b in (b_ai, b_pdf, b_del):
            top.addWidget(b)
        lay.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        # ---- columna izquierda: autos y escaneos
        left = QSplitter(Qt.Vertical)
        left.setChildrenCollapsible(False)
        g1 = QGroupBox("AUTOS ESCANEADOS")
        l1 = QVBoxLayout(g1)
        self.tbl_veh = make_table(["Vehículo", "Escaneos", "Último escaneo"], stretch_col=0)
        self.tbl_veh.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_veh.itemSelectionChanged.connect(self.load_sessions)
        l1.addWidget(self.tbl_veh)
        left.addWidget(g1)
        g2 = QGroupBox("ESCANEOS DEL VEHÍCULO")
        l2 = QVBoxLayout(g2)
        self.tbl_ses = make_table(["#", "Fecha", "Resumen"], stretch_col=2)
        self.tbl_ses.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tbl_ses.itemSelectionChanged.connect(self.show_selection)
        l2.addWidget(self.tbl_ses)
        left.addWidget(g2)
        left.setSizes([260, 420])
        split.addWidget(left)

        # ---- columna derecha: tarjetas + detalle
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(12)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_scans = StatCard("ESCANEOS", "history")
        self.card_last = StatCard("ÚLTIMA LECTURA", "warning")
        self.card_trend = StatCard("DESDE LA ANTERIOR", "pulse")
        for c in (self.card_scans, self.card_last, self.card_trend):
            cards.addWidget(c, 1)
        rl.addLayout(cards)

        g3 = QGroupBox("DETALLE")
        l3 = QVBoxLayout(g3)
        seg = QHBoxLayout()
        seg.setSpacing(4)
        self.btn_cmp = QPushButton("Comparativa")
        self.btn_rep = QPushButton("Reporte completo")
        self.mode_group = QButtonGroup(self)
        for b, m in ((self.btn_cmp, "compare"), (self.btn_rep, "report")):
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.mode_group.addButton(b)
            b.clicked.connect(lambda _=False, mode=m: self.set_mode(mode))
            seg.addWidget(b)
        self.btn_cmp.setChecked(True)
        seg.addStretch(1)
        self.lbl_detail = hint_label("")
        self.lbl_detail.setWordWrap(False)
        seg.addWidget(self.lbl_detail)
        l3.addLayout(seg)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        l3.addWidget(self.view, 1)
        rl.addWidget(g3, 1)
        split.addWidget(right)
        split.setSizes([560, 760])
        lay.addWidget(split, 1)
        self.refresh()

    # ------------------------------------------------------------------ datos
    def refresh(self):
        current = self._vin()
        rows = []
        select = 0
        for i, (vin, alias, proto, first, last, n, _summary) in enumerate(self.app.history.vehicle_stats()):
            vin_txt = "Vehículo sin VIN" if vin == NO_VIN else vin
            name_item = item(alias or vin_txt, bold=True, data=vin)
            tip = [alias] if alias else []
            tip += [f"VIN: {vin_txt}", f"Protocolo: {proto or '—'}", f"Primera vez: {_fmt_date(first)}"]
            name_item.setToolTip("\n".join(tip))
            rows.append([name_item, item(n, align=Qt.AlignCenter), _fmt_date(last)])
            if vin == current:
                select = i
        self.tbl_veh.blockSignals(True)
        fill_table(self.tbl_veh, rows)
        if rows:
            self.tbl_veh.selectRow(select)
        self.tbl_veh.blockSignals(False)
        self.load_sessions()

    def _vin(self):
        r = self.tbl_veh.currentRow()
        if r < 0 or not self.tbl_veh.item(r, 0):
            return None
        return self.tbl_veh.item(r, 0).data(Qt.UserRole)

    def load_sessions(self):
        vin = self._vin()
        rows = []
        if vin:
            for sid, _v, created, summary in self.app.history.sessions(vin):
                rows.append([item(sid, data=sid), _fmt_date(created), summary])
        fill_table(self.tbl_ses, rows)
        self.card_scans.set(str(len(rows)) if vin else "—", "guardados de este vehículo" if vin else " ")
        if rows:
            self.tbl_ses.clearSelection()
            self.tbl_ses.selectRow(0)
        else:
            self.view.clear()
            self.card_last.set("—", " ")
            self.card_trend.set("—", " ")
            self.lbl_detail.setText("")

    def _selected_sids(self):
        rows = sorted({i.row() for i in self.tbl_ses.selectedIndexes()})
        return [self.tbl_ses.item(r, 0).data(Qt.UserRole) for r in rows if self.tbl_ses.item(r, 0)]

    def _sid(self):
        sids = self._selected_sids()
        return sids[0] if sids else None

    def explain_ai(self):
        old, new, (_a, b) = self._pair()
        if not new:
            QMessageBox.information(self, "Explicar con IA", "Selecciona un escaneo.")
            return
        self.app.guided_tab.open_ai()
        self.app.guided_tab.ai.explain_session(b, new, old)

    def set_mode(self, mode):
        self.mode = mode
        self.show_selection()

    # ------------------------------------------------------------------ vista
    def _pair(self):
        """(sesión_anterior, sesión_actual, ids) según la selección."""
        sids = self._selected_sids()
        if not sids:
            return None, None, (None, None)
        h = self.app.history
        if len(sids) >= 2:
            a, b = min(sids[:2]), max(sids[:2])
        else:
            b = sids[0]
            a = h.previous_session(h.session_vin(b), b)
        old = h.session_data(a) if a else None
        new = h.session_data(b)
        return old, new, (a, b)

    def show_selection(self):
        old, new, (a, b) = self._pair()
        if not new:
            return
        self._update_cards(old, new)
        if self.mode == "compare" and old:
            self._dark_view()
            self.view.setHtml(comparison_html(compare_sessions(old, new)))
            self.lbl_detail.setText(f"Escaneo #{a} → #{b}")
        else:
            if self.mode == "compare":
                self.lbl_detail.setText("Es el primer escaneo de este vehículo: aún no hay con qué comparar")
            else:
                self.lbl_detail.setText(f"Escaneo #{b}")
            self._paper_view()
            self.view.setHtml(build_report_html(new, theme.resource_path("assets", "coyoscan.png")))

    def _dark_view(self):
        self.view.setStyleSheet("")

    def _paper_view(self):
        # El reporte está pensado para PDF (texto oscuro): se muestra como una hoja clara
        self.view.setStyleSheet("QTextBrowser { background: #f5f5f4; color: #111; border-radius: 8px; padding: 12px; }")

    def _update_cards(self, old, new):
        dtcs = new.get("dtcs")
        mil = any(r.get("mil") for r in new.get("readiness") or [])
        if dtcs is None:
            self.card_last.set("—", _fmt_date(new.get("datetime")))
        else:
            color = theme.DANGER if mil else (theme.WARNING if dtcs else theme.SUCCESS)
            sub = f"{'MIL encendida' if mil else 'MIL apagada'} · {_fmt_date(new.get('datetime'))}"
            self.card_last.set(f"{len(dtcs)} código{'s' if len(dtcs) != 1 else ''}", sub, color)
        if not old:
            self.card_trend.set("—", "primer escaneo")
            return
        cmp = compare_sessions(old, new)
        n_new, n_res = len(cmp["dtc_new"]), len(cmp["dtc_resolved"])
        if n_new:
            self.card_trend.set(f"+{n_new} nuevo{'s' if n_new > 1 else ''}", f"{n_res} resuelto(s)", theme.DANGER)
        elif n_res:
            self.card_trend.set(f"{n_res} resuelto{'s' if n_res > 1 else ''}", "sin códigos nuevos", theme.SUCCESS)
        else:
            self.card_trend.set("Sin cambios", "en códigos de falla", theme.TEXT)

    # ------------------------------------------------------------------ acciones
    def set_alias(self):
        vin = self._vin()
        if not vin:
            return
        text, ok = QInputDialog.getText(self, "Nombre del vehículo", f"Nombre para {vin} (ej. Jetta 2015 de Ana):")
        if ok:
            self.app.history.set_alias(vin, text.strip())
            self.refresh()

    def delete_session(self):
        sid = self._sid()
        if sid is None:
            return
        if QMessageBox.question(self, "Eliminar", f"¿Eliminar el escaneo #{sid}?") == QMessageBox.Yes:
            self.app.history.delete_session(sid)
            if self.app.session_id == sid:
                self.app.session_id = None
            self.refresh()

    def export_pdf(self):
        sid = self._sid()
        if sid is None:
            QMessageBox.information(self, "Exportar", "Selecciona un escaneo.")
            return
        data = self.app.history.session_data(sid)
        if data:
            self.app.export_pdf(data)
