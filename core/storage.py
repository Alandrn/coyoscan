"""
Persistencia: historial de vehículos / sesiones (SQLite) y registro CSV de datos en vivo.
"""

import csv
import json
import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime

log = logging.getLogger(__name__)


DATA_DIR_NAME = "CoyoScan"
OLD_DATA_DIR_NAME = "OBDScanner"      # nombre anterior a la v2: se copia una vez y se deja como respaldo
MIGRATION_NOTE = "migrado_desde_OBDScanner.txt"


def _base_dir():
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")


def migrate_data_dir(base: str) -> str:
    """Copia %APPDATA%/OBDScanner a %APPDATA%/CoyoScan la primera vez. Devuelve la carpeta a usar.

    Se COPIA (no se mueve): la carpeta vieja queda intacta como respaldo. La copia se hace en una carpeta
    temporal y solo se renombra al terminar, para no dejar una carpeta a medias si algo falla. Si la copia
    falla se sigue usando la carpeta vieja (no se pierde nada) y se reintenta en el siguiente arranque.
    """
    new = os.path.join(base, DATA_DIR_NAME)
    old = os.path.join(base, OLD_DATA_DIR_NAME)
    if os.path.isdir(new) or not os.path.isdir(old):
        return new
    tmp = new + ".migrando"
    try:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp)
        shutil.copytree(old, tmp)
        with open(os.path.join(tmp, MIGRATION_NOTE), "w", encoding="utf-8") as fh:
            fh.write(f"Datos copiados desde {old} el {datetime.now():%Y-%m-%d %H:%M}.\n"
                     "La carpeta anterior se dejó como respaldo; puedes borrarla cuando verifiques que todo está bien.\n")
        os.replace(tmp, new)
        log.info("Datos migrados de %s a %s", old, new)
        return new
    except OSError:
        log.exception("No se pudo copiar %s a %s; se sigue usando la carpeta anterior", old, new)
        return old


def app_data_dir():
    path = migrate_data_dir(_base_dir())
    os.makedirs(path, exist_ok=True)
    return path


class History:
    def __init__(self, path=None):
        self.path = path or os.path.join(app_data_dir(), "historial.db")
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS vehicles (
                vin TEXT PRIMARY KEY,
                alias TEXT,
                protocol TEXT,
                first_seen TEXT,
                last_seen TEXT
            )"""
        )
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vin TEXT,
                created TEXT,
                summary TEXT,
                data TEXT
            )"""
        )
        # v2: datos por VIN en JSON. kind = 'nhtsa' (caché de la decodificación), 'manual' (correcciones del
        # usuario), 'checkout' (progreso del diagnóstico guiado), 'fuses' (diagramas de fusibles).
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS vehicle_data (
                vin TEXT,
                kind TEXT,
                data TEXT,
                updated TEXT,
                PRIMARY KEY (vin, kind)
            )"""
        )
        # v2: historial de reparaciones (cada vez que un paso del checkout soluciona o no una falla)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS repairs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vin TEXT,
                created TEXT,
                fault TEXT,
                step TEXT,
                result TEXT,
                notes TEXT
            )"""
        )
        self.conn.execute("PRAGMA user_version = 2")
        self.conn.commit()

    # ------------------------------------------------------------------ datos por VIN (v2)
    def get_vehicle_data(self, vin, kind):
        """Diccionario guardado para (vin, kind), o None."""
        cur = self.conn.execute("SELECT data FROM vehicle_data WHERE vin=? AND kind=?", (vin or "SIN-VIN", kind))
        row = cur.fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except ValueError:
            log.warning("Dato corrupto en vehicle_data (%s, %s): se ignora", vin, kind)
            return None

    def set_vehicle_data(self, vin, kind, data):
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT OR REPLACE INTO vehicle_data (vin, kind, data, updated) VALUES (?,?,?,?)",
            (vin or "SIN-VIN", kind, json.dumps(data, ensure_ascii=False, default=str), now),
        )
        self.conn.commit()

    def delete_vehicle_data(self, vin, kind):
        self.conn.execute("DELETE FROM vehicle_data WHERE vin=? AND kind=?", (vin or "SIN-VIN", kind))
        self.conn.commit()

    def add_repair(self, vin, fault, step, result, notes=""):
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO repairs (vin, created, fault, step, result, notes) VALUES (?,?,?,?,?,?)",
            (vin or "SIN-VIN", now, fault, step, result, notes),
        )
        self.conn.commit()

    def repairs(self, vin):
        """[(created, fault, step, result, notes)] del más reciente al más antiguo."""
        cur = self.conn.execute(
            "SELECT created, fault, step, result, notes FROM repairs WHERE vin=? ORDER BY id DESC", (vin or "SIN-VIN",)
        )
        return cur.fetchall()

    def upsert_vehicle(self, vin, protocol):
        now = datetime.now().isoformat(timespec="seconds")
        vin = vin or "SIN-VIN"
        cur = self.conn.execute("SELECT vin FROM vehicles WHERE vin=?", (vin,))
        if cur.fetchone():
            self.conn.execute("UPDATE vehicles SET last_seen=?, protocol=? WHERE vin=?", (now, protocol, vin))
        else:
            self.conn.execute(
                "INSERT INTO vehicles (vin, alias, protocol, first_seen, last_seen) VALUES (?,?,?,?,?)",
                (vin, "", protocol, now, now),
            )
        self.conn.commit()

    def set_alias(self, vin, alias):
        self.conn.execute("UPDATE vehicles SET alias=? WHERE vin=?", (alias, vin))
        self.conn.commit()

    def save_session(self, vin, summary, data: dict):
        """Guarda una sesión nueva y devuelve su id."""
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO sessions (vin, created, summary, data) VALUES (?,?,?,?)",
            (vin or "SIN-VIN", now, summary, json.dumps(data, ensure_ascii=False, default=str)),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_session(self, session_id, summary, data: dict):
        self.conn.execute(
            "UPDATE sessions SET summary=?, data=? WHERE id=?",
            (summary, json.dumps(data, ensure_ascii=False, default=str), session_id),
        )
        self.conn.commit()

    def vehicle_stats(self):
        """[(vin, alias, protocol, first_seen, last_seen, n_sesiones, último_resumen)] ordenado por última vez."""
        cur = self.conn.execute(
            """SELECT v.vin, v.alias, v.protocol, v.first_seen, v.last_seen,
                      (SELECT COUNT(*) FROM sessions s WHERE s.vin = v.vin),
                      (SELECT s.summary FROM sessions s WHERE s.vin = v.vin ORDER BY s.id DESC LIMIT 1)
               FROM vehicles v ORDER BY v.last_seen DESC"""
        )
        return cur.fetchall()

    def previous_session(self, vin, before_id):
        """Id de la sesión anterior del mismo vehículo, o None."""
        cur = self.conn.execute(
            "SELECT id FROM sessions WHERE vin=? AND id<? ORDER BY id DESC LIMIT 1", (vin or "SIN-VIN", before_id)
        )
        row = cur.fetchone()
        return row[0] if row else None

    def session_vin(self, session_id):
        cur = self.conn.execute("SELECT vin FROM sessions WHERE id=?", (session_id,))
        row = cur.fetchone()
        return row[0] if row else None

    def vehicles(self):
        cur = self.conn.execute("SELECT vin, alias, protocol, first_seen, last_seen FROM vehicles ORDER BY last_seen DESC")
        return cur.fetchall()

    def sessions(self, vin=None):
        if vin:
            cur = self.conn.execute("SELECT id, vin, created, summary FROM sessions WHERE vin=? ORDER BY id DESC", (vin,))
        else:
            cur = self.conn.execute("SELECT id, vin, created, summary FROM sessions ORDER BY id DESC")
        return cur.fetchall()

    def session_data(self, session_id):
        cur = self.conn.execute("SELECT data FROM sessions WHERE id=?", (session_id,))
        row = cur.fetchone()
        return json.loads(row[0]) if row else None

    def delete_session(self, session_id):
        self.conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        self.conn.commit()


class CsvLogger:
    def __init__(self, path, pids):
        from core.pids import get_pid

        self.path = path
        self.pids = list(pids)
        # El archivo queda abierto mientras dura la grabación; lo cierra close().
        self.fh = open(path, "w", newline="", encoding="utf-8")  # noqa: SIM115
        self.writer = csv.writer(self.fh)
        header = ["timestamp", "t_seg"]
        for p in self.pids:
            d = get_pid(p)
            header.append(f"{d.name} [{d.unit}]" if d.unit else d.name)
        self.writer.writerow(header)
        self.t0 = time.monotonic()
        self.rows = 0

    def write(self, values: dict):
        row = [datetime.now().isoformat(timespec="milliseconds"), f"{time.monotonic() - self.t0:.3f}"]
        for p in self.pids:
            v = values.get(p)
            if v is None:
                row.append("")
            elif v[0] is not None:
                row.append(f"{v[0]:.4f}" if isinstance(v[0], float) else str(v[0]))
            else:
                row.append(v[1])
        self.writer.writerow(row)
        self.rows += 1
        if self.rows % 20 == 0:
            self.fh.flush()

    def close(self):
        try:
            self.fh.flush()
            self.fh.close()
        except OSError:
            log.warning("No se pudo cerrar el CSV %s", self.path, exc_info=True)
