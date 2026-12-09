"""
Decodificación de códigos de falla (DTC) OBD-II y UDS.
"""

import csv
import os
from dataclasses import dataclass, field

from core.dtc_db import DTC_DB, FTB_NAMES

LETTERS = "PCBU"
SYSTEM_NAMES = {"P": "Tren motriz", "C": "Chasis", "B": "Carrocería", "U": "Red / comunicación"}

UDS_STATUS_BITS = [
    (0x01, "Falla en la prueba (testFailed)"),
    (0x02, "Falla en este ciclo de operación"),
    (0x04, "Pendiente"),
    (0x08, "Confirmado"),
    (0x10, "Prueba no completada desde borrado"),
    (0x20, "Falla desde el último borrado"),
    (0x40, "Prueba no completada en este ciclo"),
    (0x80, "Testigo de advertencia solicitado"),
]

_extra_loaded = False


def load_extra_db(path: str = None):
    """Carga descripciones adicionales desde dtc_extra.csv (CODIGO;Descripción)."""
    global _extra_loaded
    if path is None:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base, "dtc_extra.csv")
    if not os.path.exists(path):
        _extra_loaded = True
        return 0
    count = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        sample = fh.read(2048)
        fh.seek(0)
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        for row in csv.reader(fh, delimiter=delim):
            if len(row) < 2:
                continue
            code = row[0].strip().upper()
            if len(code) == 5 and code[0] in LETTERS:
                DTC_DB[code] = row[1].strip()
                count += 1
    _extra_loaded = True
    return count


def decode_dtc(b1: int, b2: int) -> str:
    """Dos bytes -> 'P0301'. Devuelve '' para 0000 (relleno)."""
    if b1 == 0 and b2 == 0:
        return ""
    letter = LETTERS[(b1 >> 6) & 0x03]
    d1 = (b1 >> 4) & 0x03
    d2 = b1 & 0x0F
    return f"{letter}{d1}{d2:X}{b2:02X}"


def describe(code: str) -> str:
    if not _extra_loaded:
        load_extra_db()
    code = code.upper().split("-")[0]
    if code in DTC_DB:
        return DTC_DB[code]
    if len(code) == 5:
        letter, d1 = code[0], code[1]
        if d1 in ("1",) or (letter == "P" and d1 == "3" and code[2] in "0123456789" and int(code[2]) < 4):
            return f"Código específico del fabricante ({SYSTEM_NAMES.get(letter, '')})"
        if d1 in ("2", "3") and letter in "BCU":
            return f"Código específico del fabricante ({SYSTEM_NAMES.get(letter, '')})"
        return f"Código genérico {SYSTEM_NAMES.get(letter, '')} - descripción no disponible en la base local"
    return "Descripción no disponible"


@dataclass
class Dtc:
    code: str
    kind: str = "Almacenado"     # Almacenado / Pendiente / Permanente / UDS / KWP
    ecu: str = ""
    ftb: int = None               # Failure Type Byte (UDS, 3er byte)
    status: int = None
    description: str = field(default="")

    def __post_init__(self):
        if not self.description:
            self.description = describe(self.code)

    @property
    def full_code(self):
        if self.ftb is not None:
            return f"{self.code}-{self.ftb:02X}"
        return self.code

    @property
    def ftb_text(self):
        if self.ftb is None:
            return ""
        return FTB_NAMES.get(self.ftb, f"Subtipo 0x{self.ftb:02X}")

    @property
    def status_text(self):
        if self.status is None:
            return ""
        flags = [txt for bit, txt in UDS_STATUS_BITS if self.status & bit]
        return ", ".join(flags) if flags else "Sin banderas activas"

    def to_dict(self):
        return {
            "code": self.full_code,
            "kind": self.kind,
            "ecu": self.ecu,
            "description": self.description,
            "ftb": self.ftb_text,
            "status": self.status_text,
        }


def parse_obd_dtcs(payload: bytes, can: bool):
    """Payload de respuesta 43/47/4A (incluye byte de servicio).

    En CAN el segundo byte es la cantidad de DTCs. En protocolos anteriores no hay contador.
    """
    data = payload[1:]
    if can and data:
        count = data[0]
        data = data[1:]
        pairs = [data[i:i + 2] for i in range(0, min(len(data), count * 2), 2)]
    else:
        pairs = [data[i:i + 2] for i in range(0, len(data) - len(data) % 2, 2)]
    codes = []
    for p in pairs:
        if len(p) < 2:
            continue
        code = decode_dtc(p[0], p[1])
        if code and code not in codes:
            codes.append(code)
    return codes


def parse_uds_dtcs(payload: bytes):
    """Respuesta 59 02 <mask> [DTC_H DTC_M FTB STATUS]..."""
    out = []
    if len(payload) < 3 or payload[0] != 0x59:
        return out
    data = payload[3:]
    for i in range(0, len(data) - 3, 4):
        b1, b2, ftb, status = data[i], data[i + 1], data[i + 2], data[i + 3]
        code = decode_dtc(b1, b2)
        if not code and ftb == 0:
            continue
        if not code:
            code = "P0000"
        out.append((code, ftb, status))
    return out


def parse_kwp_dtcs(payload: bytes):
    """Respuesta KWP2000 58 <n> [DTC_H DTC_L STATUS]..."""
    out = []
    if len(payload) < 2 or payload[0] != 0x58:
        return out
    data = payload[2:]
    for i in range(0, len(data) - 2, 3):
        code = decode_dtc(data[i], data[i + 1])
        if code:
            out.append((code, data[i + 2]))
    return out
