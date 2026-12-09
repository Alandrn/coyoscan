"""
Diagramas de fusibles del vehículo: lista de fotos/PDF agregados por el usuario y visor con zoom.
Los archivos se copian a la carpeta de datos (core/fuses.py). "Buscar manual" abre el navegador; no se descarga nada.
"""

import logging
import os

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPainter, QPixmap
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core import fuses
from ui import theme
from ui.common import hint_label

log = logging.getLogger(__name__)

PDF_RENDER_WIDTH = 2200


class ZoomView(QGraphicsView):
    """Imagen con zoom (rueda del mouse o botones) y arrastre."""

    def __init__(self):
        super().__init__()
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene_.addItem(self.item)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(Qt.black)

    def set_pixmap(self, pm: QPixmap):
        self.item.setPixmap(pm)
        self.scene_.setSceneRect(self.item.boundingRect())
        self.fit()

    def fit(self):
        if not self.item.pixmap().isNull():
            self.resetTransform()
            self.fitInView(self.item, Qt.KeepAspectRatio)

    def zoom(self, factor):
        cur = self.transform().m11()
        if 0.05 < cur * factor < 20:
            self.scale(factor, factor)

    def wheelEvent(self, event):
        self.zoom(1.25 if event.angleDelta().y() > 0 else 0.8)


class FusesDialog(QDialog):
    def __init__(self, app, vid, parent=None):
        super().__init__(parent)
        self.app = app
        self.vid = vid
        self.key = fuses.vehicle_key(vid.vin, vid.make, vid.model, vid.year)
        self.base = os.path.dirname(app.history.path)
        self.entries = list(app.history.get_vehicle_data(self.key, fuses.KIND) or []) if self.key else []
        self.pdf = None
        self.setWindowTitle(f"Diagramas de fusibles — {vid.label or 'vehículo'}")
        self.resize(1100, 720)

        lay = QVBoxLayout(self)
        lay.addWidget(hint_label(
            "Agrega fotos de la tapa de la caja de fusibles o el PDF del manual del propietario. Se guarda una copia "
            "para este vehículo. Usa la rueda del mouse para acercar y arrastra para moverte."
        ))
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setIconSize(QSize(72, 72))
        self.list.currentRowChanged.connect(self._show)
        self.list.itemDoubleClicked.connect(lambda _it: self._rename())
        ll.addWidget(self.list, 1)
        b_add = QPushButton("Agregar foto o PDF…")
        theme.set_variant(b_add, "primary")
        b_add.clicked.connect(self._add)
        b_ren = QPushButton("Cambiar nombre")
        b_ren.clicked.connect(self._rename)
        b_del = QPushButton("Quitar")
        b_del.clicked.connect(self._remove)
        b_open = QPushButton("Abrir con otro programa")
        b_open.clicked.connect(self._open_external)
        b_web = QPushButton("Buscar manual en internet")
        b_web.setToolTip("Abre el navegador con una búsqueda del diagrama de fusibles de este modelo")
        b_web.clicked.connect(self._search)
        for b in (b_add, b_ren, b_del, b_open, b_web):
            ll.addWidget(b)
        left.setMinimumWidth(260)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        for text, fn in (("Acercar", lambda: self.view.zoom(1.25)), ("Alejar", lambda: self.view.zoom(0.8)),
                         ("Ajustar", lambda: self.view.fit())):
            b = QPushButton(text)
            b.clicked.connect(fn)
            tools.addWidget(b)
        self.lbl_page = QLabel("Página")
        self.sp_page = QSpinBox()
        self.sp_page.setMinimum(1)
        self.sp_page.valueChanged.connect(self._render_pdf_page)
        tools.addSpacing(12)
        tools.addWidget(self.lbl_page)
        tools.addWidget(self.sp_page)
        tools.addStretch(1)
        rl.addLayout(tools)
        self.view = ZoomView()
        rl.addWidget(self.view, 1)
        self.lbl_empty = hint_label("")
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        rl.addWidget(self.lbl_empty)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 820])
        lay.addWidget(split, 1)
        self._reload()

    # ------------------------------------------------------------------ lista
    def _save(self):
        if self.key:
            self.app.history.set_vehicle_data(self.key, fuses.KIND, self.entries)

    def _reload(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for e in self.entries:
            it = QListWidgetItem(e["label"] + ("  (PDF)" if e["kind"] == "pdf" else ""))
            if e["kind"] == "image":
                pm = QPixmap(fuses.path_of(self.base, self.key, e))
                if not pm.isNull():
                    it.setIcon(QIcon(pm.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            self.list.addItem(it)
        self.list.blockSignals(False)
        if self.entries:
            self.list.setCurrentRow(select if select is not None else 0)
            self._show(self.list.currentRow())
        else:
            self._show(-1)

    def _current(self):
        i = self.list.currentRow()
        return self.entries[i] if 0 <= i < len(self.entries) else None

    def _show(self, i):
        self.pdf = None
        self.lbl_page.setVisible(False)
        self.sp_page.setVisible(False)
        e = self.entries[i] if 0 <= i < len(self.entries) else None
        if e is None:
            self.view.set_pixmap(QPixmap())
            self.lbl_empty.setText("Todavía no hay diagramas para este vehículo. Agrega una foto de la tapa de la caja "
                                   "de fusibles o el PDF del manual." if self.key else
                                   "Primero identifica el vehículo (Escaneo completo o 'Capturar / corregir').")
            self.lbl_empty.show()
            return
        path = fuses.path_of(self.base, self.key, e)
        if not os.path.isfile(path):
            self.view.set_pixmap(QPixmap())
            self.lbl_empty.setText("No se encontró la copia del archivo en la carpeta de datos. Quítalo y agrégalo de nuevo.")
            self.lbl_empty.show()
            return
        self.lbl_empty.hide()
        if e["kind"] == "pdf":
            doc = QPdfDocument(self)
            doc.load(path)
            if doc.pageCount() <= 0:
                self.lbl_empty.setText("No se pudo abrir el PDF (puede estar protegido o dañado). Usa 'Abrir con otro "
                                       "programa'.")
                self.lbl_empty.show()
                return
            self.pdf = doc
            self.sp_page.blockSignals(True)
            self.sp_page.setMaximum(doc.pageCount())
            self.sp_page.setValue(1)
            self.sp_page.blockSignals(False)
            self.lbl_page.setText(f"Página (de {doc.pageCount()})")
            self.lbl_page.setVisible(True)
            self.sp_page.setVisible(True)
            self._render_pdf_page(1)
        else:
            pm = QPixmap(path)
            if pm.isNull():
                self.lbl_empty.setText("No se pudo abrir la imagen.")
                self.lbl_empty.show()
            self.view.set_pixmap(pm)

    def _render_pdf_page(self, page):
        if self.pdf is None:
            return
        size = self.pdf.pagePointSize(page - 1)
        if size.width() <= 0:
            return
        w = PDF_RENDER_WIDTH
        h = int(size.height() * w / size.width())
        img = self.pdf.render(page - 1, QSize(w, h))
        if img.isNull():
            return
        bg = QImage(img.size(), QImage.Format_RGB32)
        bg.fill(Qt.white)
        p = QPainter(bg)
        p.drawImage(0, 0, img)
        p.end()
        self.view.set_pixmap(QPixmap.fromImage(bg))

    # ------------------------------------------------------------------ acciones
    def _add(self):
        if not self.key:
            QMessageBox.information(self, "Fusibles", "Primero identifica el vehículo (Escaneo completo o 'Capturar / "
                                    "corregir' en Funciones del vehículo).")
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Agregar diagramas de fusibles", os.path.expanduser("~"),
            "Fotos o PDF (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.pdf)")
        added = 0
        for f in files:
            try:
                self.entries.append(fuses.add_file(self.base, self.key, f, self.entries))
                added += 1
            except fuses.FuseError as e:
                QMessageBox.warning(self, "Fusibles", f"{os.path.basename(f)}: {e}")
        if added:
            self._save()
            self._reload(len(self.entries) - 1)

    def _rename(self):
        e = self._current()
        if not e:
            return
        text, ok = QInputDialog.getText(self, "Cambiar nombre", "Nombre (por ejemplo: 'Caja del motor', 'Bajo el "
                                        "tablero'):", text=e["label"])
        if ok and text.strip():
            e["label"] = text.strip()[:80]
            self._save()
            self._reload(self.list.currentRow())

    def _remove(self):
        e = self._current()
        if not e:
            return
        if QMessageBox.question(self, "Quitar", f"¿Quitar '{e['label']}'? Se borra la copia guardada en CoyoScan (tu "
                                "archivo original no se toca).") != QMessageBox.Yes:
            return
        try:
            fuses.remove_file(self.base, self.key, e)
        except OSError:
            log.exception("No se pudo borrar la copia del diagrama")
        self.entries.remove(e)
        self._save()
        self._reload()

    def _open_external(self):
        e = self._current()
        if e:
            QDesktopServices.openUrl(QUrl.fromLocalFile(fuses.path_of(self.base, self.key, e)))

    def _search(self):
        v = self.vid
        QDesktopServices.openUrl(QUrl(fuses.search_url(v.make, v.model, v.year)))


def open_fuses(app, vid, parent=None):
    dlg = FusesDialog(app, vid, parent)
    dlg.exec()
