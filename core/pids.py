"""
Definiciones de PIDs del Modo 01/02 (SAE J1979 / ISO 15031-5).

Cada PID tiene:
- length: bytes de datos (None = variable / desconocido -> no se agrupa en peticiones múltiples)
- decode(data) -> (valor_numérico | None, texto)
"""

from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class PidDef:
    pid: int
    name: str
    unit: str
    length: Optional[int]
    decode: Callable
    min: float = 0
    max: float = 100
    graphable: bool = True


def u16(d, i=0):
    return (d[i] << 8) | d[i + 1]


def s16(d, i=0):
    v = u16(d, i)
    return v - 0x10000 if v & 0x8000 else v


def _num(fmt="{:.1f}"):
    def wrap(fn):
        def dec(d):
            v = fn(d)
            return v, fmt.format(v)
        return dec
    return wrap


def pct(d):
    v = d[0] * 100.0 / 255.0
    return v, f"{v:.1f}"


def temp(d):
    v = d[0] - 40
    return v, f"{v}"


def trim(d):
    v = (d[0] - 128) * 100.0 / 128.0
    return v, f"{v:.1f}"


def trim2(d):
    a = (d[0] - 128) * 100.0 / 128.0
    b = (d[1] - 128) * 100.0 / 128.0
    return a, f"{a:.1f} / {b:.1f}"


def o2_narrow(d):
    v = d[0] / 200.0
    if d[1] == 0xFF:
        return v, f"{v:.3f} V (sin ajuste)"
    t = (d[1] - 128) * 100.0 / 128.0
    return v, f"{v:.3f} V | ajuste {t:.1f} %"


def o2_wide_v(d):
    lam = u16(d, 0) * 2.0 / 65536.0
    volt = u16(d, 2) * 8.0 / 65536.0
    return lam, f"λ {lam:.3f} | {volt:.3f} V"


def o2_wide_ma(d):
    lam = u16(d, 0) * 2.0 / 65536.0
    ma = u16(d, 2) / 256.0 - 128.0
    return lam, f"λ {lam:.3f} | {ma:.2f} mA"


def cat_temp(d):
    v = u16(d) / 10.0 - 40.0
    return v, f"{v:.1f}"


def bits_text(d):
    return None, " ".join(f"{b:02X}" for b in d)


def supported(d):
    v = (d[0] << 24) | (d[1] << 16) | (d[2] << 8) | d[3]
    return None, f"0x{v:08X}"


FUEL_SYSTEM = {
    0x00: "Motor apagado",
    0x01: "Lazo abierto (temperatura insuficiente)",
    0x02: "Lazo cerrado (usando sensor O2)",
    0x04: "Lazo abierto (carga / corte de combustible)",
    0x08: "Lazo abierto (falla del sistema)",
    0x10: "Lazo cerrado (falla en sensor de retroalimentación)",
}


def fuel_system(d):
    a = FUEL_SYSTEM.get(d[0], f"0x{d[0]:02X}")
    if len(d) > 1 and d[1]:
        b = FUEL_SYSTEM.get(d[1], f"0x{d[1]:02X}")
        return None, f"B1: {a} | B2: {b}"
    return None, a


SECONDARY_AIR = {0x01: "Aguas arriba", 0x02: "Aguas abajo del catalizador", 0x04: "Desde atmósfera / apagado", 0x08: "Bomba encendida para diagnóstico"}


def secondary_air(d):
    return None, SECONDARY_AIR.get(d[0], f"0x{d[0]:02X}")


OBD_STANDARDS = {
    1: "OBD-II (CARB)", 2: "OBD (EPA)", 3: "OBD y OBD-II", 4: "OBD-I", 5: "No cumple OBD",
    6: "EOBD (Europa)", 7: "EOBD y OBD-II", 8: "EOBD y OBD", 9: "EOBD, OBD y OBD-II",
    10: "JOBD (Japón)", 11: "JOBD y OBD-II", 12: "JOBD y EOBD", 13: "JOBD, EOBD y OBD-II",
    17: "EMD", 18: "EMD+", 19: "HD OBD-C", 20: "HD OBD", 21: "WWH OBD", 23: "HD EOBD-I",
    24: "HD EOBD-I N", 25: "HD EOBD-II", 26: "HD EOBD-II N", 28: "OBDBr-1", 29: "OBDBr-2",
    30: "KOBD (Corea)", 31: "IOBD I (India)", 32: "IOBD II (India)", 33: "HD EOBD-IV",
}


def obd_standard(d):
    return None, OBD_STANDARDS.get(d[0], f"Desconocido ({d[0]})")


FUEL_TYPES = {
    0: "No disponible", 1: "Gasolina", 2: "Metanol", 3: "Etanol", 4: "Diésel", 5: "GLP",
    6: "GNC", 7: "Propano", 8: "Eléctrico", 9: "Bi-combustible gasolina", 10: "Bi-combustible metanol",
    11: "Bi-combustible etanol", 12: "Bi-combustible GLP", 13: "Bi-combustible GNC",
    14: "Bi-combustible propano", 15: "Bi-combustible eléctrico", 16: "Bi-combustible eléctrico/combustión",
    17: "Híbrido gasolina", 18: "Híbrido etanol", 19: "Híbrido diésel", 20: "Híbrido eléctrico",
    21: "Híbrido eléctrico/combustión", 22: "Híbrido regenerativo", 23: "Bi-combustible diésel",
}


def fuel_type(d):
    return None, FUEL_TYPES.get(d[0], f"Desconocido ({d[0]})")


def o2_present_13(d):
    names = []
    for i in range(8):
        if d[0] & (1 << i):
            names.append(f"B{i // 4 + 1}S{i % 4 + 1}")
    return None, ", ".join(names) or "Ninguno"


def o2_present_1d(d):
    names = []
    for i in range(8):
        if d[0] & (1 << i):
            names.append(f"B{i // 2 + 1}S{i % 2 + 1}")
    return None, ", ".join(names) or "Ninguno"


def monitor_status(d):
    a = d[0]
    mil = "ENCENDIDA" if a & 0x80 else "apagada"
    return None, f"MIL {mil}, {a & 0x7F} DTC"


def freeze_dtc(d):
    from core.dtc import decode_dtc
    code = decode_dtc(d[0], d[1])
    return None, code if code else "Ninguno"


def max_values(d):
    return None, f"λ máx {d[0]} | O2 V máx {d[1]} | O2 mA máx {d[2]} | MAP máx {d[3] * 10} kPa"


def gear(d):
    g = d[0] >> 4 if d else 0
    return g, f"{g}"


def odometer(d):
    v = ((d[0] << 24) | (d[1] << 16) | (d[2] << 8) | d[3]) / 10.0
    return v, f"{v:.1f}"


def egt4(d):
    vals = []
    for i in range(4):
        if d[0] & (1 << i):
            vals.append(f"S{i + 1}: {u16(d, 1 + i * 2) / 10.0 - 40:.1f}")
    first = u16(d, 1) / 10.0 - 40 if d[0] & 1 else None
    return first, " | ".join(vals) or "N/D"


def maf_ab(d):
    a = u16(d, 1) / 32.0
    b = u16(d, 3) / 32.0
    return a, f"A {a:.2f} | B {b:.2f}"


def coolant2(d):
    return d[1] - 40, f"S1 {d[1] - 40} | S2 {d[2] - 40}"


def iat_multi(d):
    return d[1] - 40, " | ".join(f"S{i}: {d[i] - 40}" for i in range(1, min(len(d), 7)))


def torque_pct(d):
    return d[0] - 125, f"{d[0] - 125}"


def engine_runtime(d):
    v = (d[1] << 24) | (d[2] << 16) | (d[3] << 8) | d[4]
    return v, f"{v}"


P = PidDef

PIDS = {}


def _add(*defs):
    for d in defs:
        PIDS[d.pid] = d


_add(
    P(0x00, "PIDs soportados 01-20", "", 4, supported, graphable=False),
    P(0x01, "Estado de monitores desde borrado de DTC", "", 4, monitor_status, graphable=False),
    P(0x02, "DTC que causó el freeze frame", "", 2, freeze_dtc, graphable=False),
    P(0x03, "Estado del sistema de combustible", "", 2, fuel_system, graphable=False),
    P(0x04, "Carga calculada del motor", "%", 1, pct),
    P(0x05, "Temperatura del refrigerante", "°C", 1, temp, -40, 130),
    P(0x06, "Ajuste corto combustible - Banco 1", "%", 1, trim, -30, 30),
    P(0x07, "Ajuste largo combustible - Banco 1", "%", 1, trim, -30, 30),
    P(0x08, "Ajuste corto combustible - Banco 2", "%", 1, trim, -30, 30),
    P(0x09, "Ajuste largo combustible - Banco 2", "%", 1, trim, -30, 30),
    P(0x0A, "Presión de combustible (manométrica)", "kPa", 1, lambda d: (d[0] * 3, f"{d[0] * 3}"), 0, 765),
    P(0x0B, "Presión absoluta múltiple admisión (MAP)", "kPa", 1, lambda d: (d[0], f"{d[0]}"), 0, 255),
    P(0x0C, "RPM del motor", "rpm", 2, lambda d: (u16(d) / 4.0, f"{u16(d) / 4.0:.0f}"), 0, 8000),
    P(0x0D, "Velocidad del vehículo", "km/h", 1, lambda d: (d[0], f"{d[0]}"), 0, 255),
    P(0x0E, "Avance de encendido", "°", 1, lambda d: (d[0] / 2.0 - 64, f"{d[0] / 2.0 - 64:.1f}"), -64, 64),
    P(0x0F, "Temperatura aire de admisión (IAT)", "°C", 1, temp, -40, 100),
    P(0x10, "Flujo de aire MAF", "g/s", 2, lambda d: (u16(d) / 100.0, f"{u16(d) / 100.0:.2f}"), 0, 300),
    P(0x11, "Posición del acelerador (TPS)", "%", 1, pct),
    P(0x12, "Estado aire secundario comandado", "", 1, secondary_air, graphable=False),
    P(0x13, "Sensores O2 presentes (2 bancos)", "", 1, o2_present_13, graphable=False),
)

for i in range(8):
    _add(P(0x14 + i, f"Sensor O2 B{i // 4 + 1}S{i % 4 + 1} (voltaje)", "V", 2, o2_narrow, 0, 1.275))

_add(
    P(0x1C, "Norma OBD del vehículo", "", 1, obd_standard, graphable=False),
    P(0x1D, "Sensores O2 presentes (4 bancos)", "", 1, o2_present_1d, graphable=False),
    P(0x1E, "Estado de entrada auxiliar (PTO)", "", 1, lambda d: (None, "Activa" if d[0] & 1 else "Inactiva"), graphable=False),
    P(0x1F, "Tiempo desde arranque", "s", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 65535),
    P(0x20, "PIDs soportados 21-40", "", 4, supported, graphable=False),
    P(0x21, "Distancia recorrida con MIL encendida", "km", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 65535),
    P(0x22, "Presión riel combustible (rel. vacío)", "kPa", 2, lambda d: (u16(d) * 0.079, f"{u16(d) * 0.079:.1f}"), 0, 5177),
    P(0x23, "Presión riel combustible (diésel/GDI)", "kPa", 2, lambda d: (u16(d) * 10, f"{u16(d) * 10}"), 0, 655350),
)

for i in range(8):
    _add(P(0x24 + i, f"Sensor O2 banda ancha S{i + 1} (λ / V)", "λ", 4, o2_wide_v, 0, 2))

_add(
    P(0x2C, "EGR comandado", "%", 1, pct),
    P(0x2D, "Error EGR", "%", 1, trim, -100, 100),
    P(0x2E, "Purga evaporativa comandada", "%", 1, pct),
    P(0x2F, "Nivel de combustible", "%", 1, pct),
    P(0x30, "Calentamientos desde borrado de DTC", "", 1, lambda d: (d[0], f"{d[0]}"), 0, 255),
    P(0x31, "Distancia desde borrado de DTC", "km", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 65535),
    P(0x32, "Presión vapor sistema EVAP", "Pa", 2, lambda d: (s16(d) / 4.0, f"{s16(d) / 4.0:.2f}"), -8192, 8192),
    P(0x33, "Presión barométrica absoluta", "kPa", 1, lambda d: (d[0], f"{d[0]}"), 0, 255),
)

for i in range(8):
    _add(P(0x34 + i, f"Sensor O2 banda ancha S{i + 1} (λ / mA)", "λ", 4, o2_wide_ma, 0, 2))

_add(
    P(0x3C, "Temperatura catalizador B1S1", "°C", 2, cat_temp, -40, 1000),
    P(0x3D, "Temperatura catalizador B2S1", "°C", 2, cat_temp, -40, 1000),
    P(0x3E, "Temperatura catalizador B1S2", "°C", 2, cat_temp, -40, 1000),
    P(0x3F, "Temperatura catalizador B2S2", "°C", 2, cat_temp, -40, 1000),
    P(0x40, "PIDs soportados 41-60", "", 4, supported, graphable=False),
    P(0x41, "Estado de monitores en este ciclo", "", 4, bits_text, graphable=False),
    P(0x42, "Voltaje del módulo de control", "V", 2, lambda d: (u16(d) / 1000.0, f"{u16(d) / 1000.0:.2f}"), 0, 16),
    P(0x43, "Carga absoluta", "%", 2, lambda d: (u16(d) * 100.0 / 255.0, f"{u16(d) * 100.0 / 255.0:.1f}"), 0, 200),
    P(0x44, "Relación equivalencia comandada (λ)", "λ", 2, lambda d: (u16(d) * 2.0 / 65536.0, f"{u16(d) * 2.0 / 65536.0:.3f}"), 0, 2),
    P(0x45, "Posición relativa del acelerador", "%", 1, pct),
    P(0x46, "Temperatura ambiente", "°C", 1, temp, -40, 60),
    P(0x47, "Posición absoluta acelerador B", "%", 1, pct),
    P(0x48, "Posición absoluta acelerador C", "%", 1, pct),
    P(0x49, "Posición pedal acelerador D", "%", 1, pct),
    P(0x4A, "Posición pedal acelerador E", "%", 1, pct),
    P(0x4B, "Posición pedal acelerador F", "%", 1, pct),
    P(0x4C, "Actuador del acelerador comandado", "%", 1, pct),
    P(0x4D, "Tiempo con MIL encendida", "min", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 65535),
    P(0x4E, "Tiempo desde borrado de DTC", "min", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 65535),
    P(0x4F, "Valores máximos (λ, V O2, mA O2, MAP)", "", 4, max_values, graphable=False),
    P(0x50, "Flujo máximo MAF", "g/s", 4, lambda d: (d[0] * 10, f"{d[0] * 10}"), 0, 2550),
    P(0x51, "Tipo de combustible", "", 1, fuel_type, graphable=False),
    P(0x52, "Porcentaje de etanol", "%", 1, pct),
    P(0x53, "Presión vapor EVAP absoluta", "kPa", 2, lambda d: (u16(d) / 200.0, f"{u16(d) / 200.0:.2f}"), 0, 328),
    P(0x54, "Presión vapor EVAP", "Pa", 2, lambda d: (s16(d), f"{s16(d)}"), -32768, 32767),
    P(0x55, "Ajuste corto O2 secundario B1/B3", "%", 2, trim2, -100, 100),
    P(0x56, "Ajuste largo O2 secundario B1/B3", "%", 2, trim2, -100, 100),
    P(0x57, "Ajuste corto O2 secundario B2/B4", "%", 2, trim2, -100, 100),
    P(0x58, "Ajuste largo O2 secundario B2/B4", "%", 2, trim2, -100, 100),
    P(0x59, "Presión absoluta riel de combustible", "kPa", 2, lambda d: (u16(d) * 10, f"{u16(d) * 10}"), 0, 655350),
    P(0x5A, "Posición relativa pedal acelerador", "%", 1, pct),
    P(0x5B, "Vida restante batería híbrida", "%", 1, pct),
    P(0x5C, "Temperatura del aceite del motor", "°C", 1, temp, -40, 160),
    P(0x5D, "Tiempo de inyección de combustible", "°", 2, lambda d: (u16(d) / 128.0 - 210, f"{u16(d) / 128.0 - 210:.2f}"), -210, 302),
    P(0x5E, "Consumo de combustible del motor", "L/h", 2, lambda d: (u16(d) / 20.0, f"{u16(d) / 20.0:.2f}"), 0, 100),
    P(0x5F, "Requisitos de emisiones", "", 1, bits_text, graphable=False),
    P(0x60, "PIDs soportados 61-80", "", 4, supported, graphable=False),
    P(0x61, "Par motor demandado por conductor", "%", 1, torque_pct, -125, 130),
    P(0x62, "Par motor real", "%", 1, torque_pct, -125, 130),
    P(0x63, "Par motor de referencia", "Nm", 2, lambda d: (u16(d), f"{u16(d)}"), 0, 2000),
    P(0x64, "Datos de par motor (puntos)", "%", 5, lambda d: (d[0] - 125, " | ".join(f"{x - 125}" for x in d)), -125, 130),
    P(0x66, "Sensor MAF A/B", "g/s", 5, maf_ab, 0, 300),
    P(0x67, "Temperatura refrigerante S1/S2", "°C", 3, coolant2, -40, 130),
    P(0x68, "Temperatura aire admisión (multi)", "°C", 7, iat_multi, -40, 100),
    P(0x78, "Temperatura gases escape B1", "°C", 9, egt4, -40, 1200),
    P(0x79, "Temperatura gases escape B2", "°C", 9, egt4, -40, 1200),
    P(0x7F, "Tiempo de funcionamiento del motor", "s", 13, engine_runtime, 0, 1e9),
    P(0x80, "PIDs soportados 81-A0", "", 4, supported, graphable=False),
    P(0xA0, "PIDs soportados A1-C0", "", 4, supported, graphable=False),
    P(0xA4, "Marcha actual de la transmisión", "", 4, gear, 0, 10),
    P(0xA6, "Odómetro", "km", 4, odometer, 0, 1e7),
    P(0xC0, "PIDs soportados C1-E0", "", 4, supported, graphable=False),
)

SUPPORT_PIDS = [0x00, 0x20, 0x40, 0x60, 0x80, 0xA0, 0xC0, 0xE0]


def get_pid(pid: int) -> PidDef:
    if pid in PIDS:
        return PIDS[pid]
    return PidDef(pid, f"PID 0x{pid:02X} (no definido)", "", None, bits_text, graphable=False)


def decode_supported(data: bytes, base: int):
    """Bitmap de 4 bytes -> lista de PIDs soportados."""
    value = (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]
    out = []
    for i in range(32):
        if value & (1 << (31 - i)):
            out.append(base + i + 1)
    return out
