"""
Captura una imagen de cada página de CoyoScan conectada al simulador, para revisar la interfaz
sin abrir la app a mano. Usa una carpeta de datos temporal: no toca el historial real.

Uso (desde la carpeta del proyecto):
    .venv\\Scripts\\python tools\\capturas.py [carpeta_salida]      (por defecto: capturas\\)
"""

import os
import shutil
import sys
import tempfile

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(PROJ, "capturas"))
os.makedirs(OUT, exist_ok=True)
_tmp = tempfile.mkdtemp(prefix="coyoscan_")
os.environ["APPDATA"] = _tmp  # historial temporal
sys.path.insert(0, PROJ)
os.chdir(PROJ)

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as m  # noqa: E402

app = QApplication(sys.argv)
m.apply_theme(app)
win = m.MainWindow()
win.resize(1360, 860)
win.show()
win.cmb_port.setCurrentIndex(win.cmb_port.findText("Simulador (sin vehículo)"))

steps = []


def later(ms, fn):
    steps.append((ms, fn))


def shot(name):
    def f():
        app.processEvents()
        path = os.path.join(OUT, name + ".png")
        win.grab().save(path)
        print("captura:", path)
    return f


def page(i):
    return lambda: win.nav.setCurrentRow(i)


# Orden de páginas = main_window.PAGES
later(300, shot("00_desconectado"))
later(100, win.connect)
later(2500, lambda: win.summary_tab.full_scan())
later(5000, shot("01_resumen"))
later(100, page(1))
later(800, shot("02_diagnostico_guiado"))
later(100, lambda: win.guided_tab.seg.select(1))
later(100, lambda: win.guided_tab.checkout.analyze())
later(800, shot("02a_reparacion_paso_a_paso"))
later(100, lambda: win.guided_tab.seg.select(2))
later(500, shot("02b_prueba_motor"))
later(100, lambda: win.guided_tab.seg.select(3))
later(100, lambda: win.guided_tab.measure("rest"))
later(4500, lambda: win.guided_tab.measure("idle"))
later(4500, shot("02c_bateria"))
later(100, page(2))
later(3500, shot("03_tablero"))
later(100, page(3))
later(100, lambda: win.dtc_tab.read())
later(1500, shot("04_codigos"))
later(100, page(4))
later(100, lambda: win.live_tab.btn_start.setChecked(True))
later(4000, shot("05_datos_en_vivo"))
later(100, lambda: win.live_tab.btn_start.setChecked(False))
later(800, page(5))
later(100, lambda: win.readiness_tab.read())
later(1500, shot("06_monitores"))
later(100, page(6))
later(100, lambda: win.freeze_tab.read())
later(1500, shot("07_freeze_frame"))
later(100, page(7))
later(100, lambda: win.mode06_tab.read())
later(3000, shot("08_modo06"))
later(100, page(8))
later(600, shot("09_modulos"))
later(100, page(9))
later(600, shot("10_funciones_generico"))
later(100, lambda: win.vehicle_tab.cmb.setCurrentIndex(1))  # Nissan Leaf a mano
later(100, lambda: win.vehicle_tab.leaf.read())
later(2500, shot("10b_funciones_leaf"))
later(100, page(10))
later(600, shot("11_terminal"))
later(100, page(11))
later(800, shot("12_historial"))
later(100, app.quit)


def run(idx=0):
    if idx >= len(steps):
        return
    ms, fn = steps[idx]

    def go():
        fn()
        run(idx + 1)

    QTimer.singleShot(ms, go)


run()
app.exec()
win.close()
shutil.rmtree(_tmp, ignore_errors=True)
