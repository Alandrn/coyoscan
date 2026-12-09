"""
Modo 06 - Resultados de pruebas de monitores a bordo (CAN, SAE J1979 / ISO 15031-5).

Cada registro: MID, TID, UASID, Valor(2), Mínimo(2), Máximo(2)
"""

from dataclasses import dataclass

# UASID -> (con_signo, escala, unidad, offset)
UAS = {
    0x01: (False, 1, "", 0), 0x02: (False, 0.1, "", 0), 0x03: (False, 0.01, "", 0),
    0x04: (False, 0.001, "", 0), 0x05: (False, 0.0000305, "", 0), 0x06: (False, 0.000305, "", 0),
    0x07: (False, 0.25, "rpm", 0), 0x08: (False, 0.01, "km/h", 0), 0x09: (False, 1, "km/h", 0),
    0x0A: (False, 0.122, "mV", 0), 0x0B: (False, 0.001, "V", 0), 0x0C: (False, 0.01, "V", 0),
    0x0D: (False, 0.00390625, "mA", 0), 0x0E: (False, 0.001, "A", 0), 0x0F: (False, 0.01, "A", 0),
    0x10: (False, 1, "ms", 0), 0x11: (False, 100, "ms", 0), 0x12: (False, 1, "s", 0),
    0x13: (False, 1, "mΩ", 0), 0x14: (False, 1, "Ω", 0), 0x15: (False, 1, "kΩ", 0),
    0x16: (False, 0.1, "°C", -40), 0x17: (False, 0.01, "kPa", 0), 0x18: (False, 0.0117, "kPa", 0),
    0x19: (False, 0.079, "kPa", 0), 0x1A: (False, 1, "kPa", 0), 0x1B: (False, 10, "kPa", 0),
    0x1C: (False, 0.01, "°", 0), 0x1D: (False, 0.5, "°", 0), 0x1E: (False, 0.0000305, "λ", 0),
    0x1F: (False, 0.05, "A/F", 0), 0x20: (False, 0.0039062, "", 0), 0x21: (False, 1, "mHz", 0),
    0x22: (False, 1, "Hz", 0), 0x23: (False, 1, "kHz", 0), 0x24: (False, 1, "cuentas", 0),
    0x25: (False, 1, "km", 0), 0x26: (False, 0.1, "mV/ms", 0), 0x27: (False, 0.01, "g/s", 0),
    0x28: (False, 1, "g/s", 0), 0x29: (False, 0.25, "Pa/s", 0), 0x2A: (False, 0.001, "kg/h", 0),
    0x2B: (False, 1, "cambios", 0), 0x2C: (False, 0.01, "g/cil", 0), 0x2D: (False, 0.01, "mg/carrera", 0),
    0x2E: (False, 1, "bool", 0), 0x2F: (False, 0.01, "%", 0), 0x30: (False, 0.001526, "%", 0),
    0x31: (False, 0.001, "L", 0), 0x32: (False, 0.0000305, "pulg", 0), 0x33: (False, 0.00024414, "", 0),
    0x34: (False, 1, "min", 0), 0x35: (False, 10, "ms", 0), 0x36: (False, 0.01, "g", 0),
    0x37: (False, 0.01, "g", 0), 0x38: (False, 0.01, "g", 0), 0x39: (False, 0.01, "%", -327.68),
    0x3A: (False, 0.001, "g", 0), 0x3B: (False, 0.0001, "g", 0), 0x3C: (False, 0.1, "µs", 0),
    0x3D: (False, 0.01, "mA", 0), 0x3E: (False, 0.00006103516, "mm²", 0), 0x3F: (False, 0.01, "L", 0),
    0x40: (False, 1, "ppm", 0), 0x41: (False, 0.01, "µA", 0),
    0x81: (True, 1, "", 0), 0x82: (True, 0.1, "", 0), 0x83: (True, 0.01, "", 0),
    0x84: (True, 0.001, "", 0), 0x85: (True, 0.0000305, "", 0), 0x86: (True, 0.000305, "", 0),
    0x87: (True, 1, "ppm", 0), 0x8A: (True, 0.122, "mV", 0), 0x8B: (True, 0.001, "V", 0),
    0x8C: (True, 0.01, "V", 0), 0x8D: (True, 0.00390625, "mA", 0), 0x8E: (True, 0.001, "A", 0),
    0x90: (True, 1, "ms", 0), 0x96: (True, 0.1, "°C", 0), 0x99: (True, 0.1, "kPa", 0),
    0x9C: (True, 0.01, "°", 0), 0x9D: (True, 0.5, "°", 0), 0xA8: (True, 1, "g/s", 0),
    0xA9: (True, 0.25, "Pa/s", 0), 0xAD: (True, 0.01, "mg/carrera", 0), 0xAE: (True, 0.1, "mg/carrera", 0),
    0xAF: (True, 0.01, "%", 0), 0xB0: (True, 0.003052, "%", 0), 0xB1: (True, 2, "mV/s", 0),
    0xFC: (True, 0.01, "kPa", 0), 0xFD: (True, 0.001, "kPa", 0), 0xFE: (True, 0.25, "Pa", 0),
}


def _mid_names():
    names = {}
    for i in range(16):
        names[0x01 + i] = f"Monitor sensor O2 B{i // 4 + 1}S{i % 4 + 1}"
    for i in range(4):
        names[0x21 + i] = f"Monitor catalizador Banco {i + 1}"
        names[0x31 + i] = f"Monitor EGR/VVT Banco {i + 1}"
        names[0x61 + i] = f"Monitor catalizador calentado Banco {i + 1}"
        names[0x71 + i] = f"Monitor aire secundario {i + 1}"
        names[0x81 + i] = f"Monitor sistema de combustible Banco {i + 1}"
    names[0x35] = "Monitor VVT Banco 1"
    names[0x36] = "Monitor VVT Banco 2"
    names[0x39] = "EVAP - fuga (tapón quitado)"
    names[0x3A] = "EVAP - fuga 0.090\""
    names[0x3B] = "EVAP - fuga 0.040\""
    names[0x3C] = "EVAP - fuga 0.020\""
    names[0x3D] = "Monitor de flujo de purga"
    for i in range(16):
        names[0x41 + i] = f"Monitor calentador sensor O2 B{i // 4 + 1}S{i % 4 + 1}"
    names[0x85] = "Monitor presión de sobrealimentación Banco 1"
    names[0x86] = "Monitor presión de sobrealimentación Banco 2"
    names[0x90] = "Monitor adsorbedor NOx Banco 1"
    names[0x91] = "Monitor adsorbedor NOx Banco 2"
    names[0x98] = "Monitor catalizador NOx Banco 1"
    names[0x99] = "Monitor catalizador NOx Banco 2"
    names[0xA1] = "Monitor de fallas de encendido - general"
    for i in range(12):
        names[0xA2 + i] = f"Fallas de encendido - cilindro {i + 1}"
    names[0xB0] = "Monitor filtro de partículas Banco 1"
    names[0xB1] = "Monitor filtro de partículas Banco 2"
    return names


MID_NAMES = _mid_names()

TID_NAMES = {
    0x01: "Umbral de voltaje rico a pobre",
    0x02: "Umbral de voltaje pobre a rico",
    0x03: "Voltaje bajo para cálculo de tiempo de conmutación",
    0x04: "Voltaje alto para cálculo de tiempo de conmutación",
    0x05: "Tiempo de conmutación rico a pobre",
    0x06: "Tiempo de conmutación pobre a rico",
    0x07: "Voltaje mínimo del sensor en la prueba",
    0x08: "Voltaje máximo del sensor en la prueba",
    0x09: "Tiempo entre transiciones",
    0x0A: "Período del sensor",
    0x0B: "Promedio EWMA de fallas de encendido (últimos 10 ciclos)",
    0x0C: "Fallas de encendido en el último/actual ciclo",
}


@dataclass
class Mode06Result:
    ecu: str
    mid: int
    tid: int
    uas: int
    raw_value: int
    raw_min: int
    raw_max: int

    def _scale(self, raw):
        signed, scale, _unit, offset = UAS.get(self.uas, (False, 1, "", 0))
        if signed and raw & 0x8000:
            raw -= 0x10000
        return raw * scale + offset

    @property
    def unit(self):
        return UAS.get(self.uas, (False, 1, "?", 0))[2]

    @property
    def value(self):
        return self._scale(self.raw_value)

    @property
    def min(self):
        return self._scale(self.raw_min)

    @property
    def max(self):
        return self._scale(self.raw_max)

    @property
    def passed(self):
        return self.min <= self.value <= self.max

    @property
    def mid_name(self):
        return MID_NAMES.get(self.mid, f"MID ${self.mid:02X}")

    @property
    def tid_name(self):
        if self.tid in TID_NAMES:
            return TID_NAMES[self.tid]
        if self.tid >= 0x80:
            return f"TID ${self.tid:02X} (definido por fabricante)"
        return f"TID ${self.tid:02X}"

    @staticmethod
    def fmt(v):
        if abs(v) >= 100 or float(v).is_integer():
            return f"{v:.0f}" if float(v).is_integer() else f"{v:.1f}"
        return f"{v:.4g}"


def parse_mode06(ecu: str, payload: bytes):
    """payload: 46 MID TID UAS VH VL NH NL XH XL [MID TID ...]"""
    out = []
    data = payload[1:]
    for i in range(0, len(data) - 8, 9):
        rec = data[i:i + 9]
        if len(rec) < 9:
            break
        out.append(
            Mode06Result(
                ecu=ecu,
                mid=rec[0],
                tid=rec[1],
                uas=rec[2],
                raw_value=(rec[3] << 8) | rec[4],
                raw_min=(rec[5] << 8) | rec[6],
                raw_max=(rec[7] << 8) | rec[8],
            )
        )
    return out
