"""
Diagramas de fusibles por vehículo: fotos o PDF que el usuario agrega (de la tapa de la caja de fusibles o del
manual). Se COPIAN a la carpeta de datos (%APPDATA%\\CoyoScan\\fusibles\\<vehículo>) para que no dependan del archivo
original; la lista se guarda en vehicle_data (kind 'fuses'). No se descarga nada de internet: "Buscar manual" solo
abre el navegador con una búsqueda. Sin Qt.
"""

import os
import re
import shutil
from datetime import datetime
from urllib.parse import quote_plus

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}
PDF_EXT = {".pdf"}
ALLOWED_EXT = IMAGE_EXT | PDF_EXT
MAX_BYTES = 60 * 1024 * 1024
FUSES_DIR = "fusibles"
KIND = "fuses"


class FuseError(Exception):
    pass


def vehicle_key(vin: str = "", make: str = "", model: str = "", year=None) -> str:
    """Clave del vehículo: el VIN, o marca-modelo-año si el auto no reporta VIN."""
    if vin:
        return vin.upper()
    parts = [p for p in (make, model, str(year) if year else "") if p]
    return ("SIN-VIN-" + "-".join(parts)).upper() if parts else ""


def _safe(name: str) -> str:
    name = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return name[:80] or "archivo"


def folder(base_dir: str, key: str) -> str:
    return os.path.join(base_dir, FUSES_DIR, _safe(key))


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return "pdf" if ext in PDF_EXT else "image"


def add_file(base_dir: str, key: str, src: str, entries: list) -> dict:
    """Copia `src` a la carpeta del vehículo y devuelve la entrada {file, label, kind, added}."""
    if not key:
        raise FuseError("Primero identifica el vehículo (VIN o marca/modelo/año).")
    ext = os.path.splitext(src)[1].lower()
    if ext not in ALLOWED_EXT:
        raise FuseError("Solo se aceptan fotos (PNG, JPG, BMP, WEBP, GIF) o PDF.")
    try:
        size = os.path.getsize(src)
    except OSError as e:
        raise FuseError(f"No se pudo leer el archivo: {e}") from e
    if size > MAX_BYTES:
        raise FuseError("El archivo es demasiado grande (máximo 60 MB).")
    dest_dir = folder(base_dir, key)
    os.makedirs(dest_dir, exist_ok=True)
    stem = _safe(os.path.splitext(os.path.basename(src))[0])
    name = f"{stem}{ext}"
    used = {e["file"] for e in entries} | set(os.listdir(dest_dir))
    n = 2
    while name in used:
        name = f"{stem}_{n}{ext}"
        n += 1
    try:
        shutil.copy2(src, os.path.join(dest_dir, name))
    except OSError as e:
        raise FuseError(f"No se pudo copiar el archivo: {e}") from e
    return {"file": name, "label": stem.replace("_", " "), "kind": kind_of(name),
            "added": datetime.now().isoformat(timespec="seconds")}


def path_of(base_dir: str, key: str, entry: dict) -> str:
    return os.path.join(folder(base_dir, key), entry["file"])


def remove_file(base_dir: str, key: str, entry: dict):
    """Borra la copia (el archivo original del usuario no se toca)."""
    p = path_of(base_dir, key, entry)
    if os.path.isfile(p):
        os.remove(p)


def search_url(make="", model="", year=None, what="diagrama de fusibles") -> str:
    """Búsqueda en el navegador del manual / diagrama del modelo (no descarga nada)."""
    q = " ".join(str(p) for p in (what, make, model, year or "") if p)
    return "https://www.google.com/search?q=" + quote_plus(q.strip())
