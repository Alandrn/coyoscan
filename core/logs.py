"""
Registro de errores de CoyoScan en %APPDATA%\\OBDScanner\\coyoscan.log.

El ejecutable no tiene consola: sin este archivo, los errores internos se perderían.
Se rota a 1 MB (3 copias) para no crecer sin límite.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_NAME = "coyoscan.log"


def setup_logging(data_dir: str, level: int = logging.INFO) -> str:
    """Configura el registro en `data_dir`; devuelve la ruta del archivo. Llamar una sola vez, desde main()."""
    path = os.path.join(data_dir, LOG_NAME)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    return path
