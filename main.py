"""
CoyoScan — escáner OBD-II para ELM327 (Veepeak VP11 Bluetooth y compatibles).

Ejecutar:  python main.py
"""

import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.logs import setup_logging
from core.storage import app_data_dir
from ui.main_window import MainWindow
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
    win = MainWindow()
    win.show()
    if "--sim" in sys.argv:
        idx = win.cmb_port.findText("Simulador (sin vehículo)")
        win.cmb_port.setCurrentIndex(idx)
        win.connect()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
