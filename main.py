"""
CoyoScan — escáner OBD-II para ELM327 (Veepeak VP11 Bluetooth y compatibles).

Ejecutar:  python main.py
           python main.py --sim [escenario]   (escenarios: ver core/simulator.py SCENARIOS)
"""

import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.logs import setup_logging
from core.storage import app_data_dir
from ui.main_window import MainWindow
from ui.splash import make_splash, show_message
from ui.theme import apply_theme, resource_path

log = logging.getLogger("coyoscan")


def main():
    setup_logging(app_data_dir())
    log.info("CoyoScan iniciado")
    if sys.platform == "win32":
        # Para que la barra de tareas use el icono de CoyoScan y no el de Python
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CoyoScan.App")
        except (AttributeError, OSError):
            log.debug("No se pudo asignar el AppUserModelID", exc_info=True)
    app = QApplication(sys.argv)
    app.setApplicationName("CoyoScan")
    app.setWindowIcon(QIcon(resource_path("assets", "coyoscan.png")))
    apply_theme(app)
    splash = make_splash()
    splash.show()
    show_message(splash, "Cargando…")
    app.processEvents()
    win = MainWindow()
    win.show()
    QTimer.singleShot(600, lambda: splash.finish(win))
    if "--sim" in sys.argv:
        i = sys.argv.index("--sim")
        scenario = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("-") else "base"
        for idx in range(win.cmb_port.count()):
            data = win.cmb_port.itemData(idx)
            if data and data[0] == "sim" and data[1] == scenario:
                win.cmb_port.setCurrentIndex(idx)
                break
        win.connect()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
