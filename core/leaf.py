"""
Nissan Leaf 2011-2017 (ZE0 / AZE0): salud de la batería de alto voltaje.

Se consulta el controlador de la batería (LBC) en CAN 11 bits, petición 79B / respuesta 7BB, con el
servicio 0x21 (lectura por grupo, solo lectura). Formatos según la documentación pública de la comunidad
(LeafSpy / OVMS):

  21 01 -> grupo 1: corriente, voltaje del paquete, Hx, SOH, SOC, capacidad en Ah
  21 02 -> grupo 2: voltaje de las 96 celdas (2 bytes c/u, mV)
  21 04 -> grupo 4: temperaturas del paquete (3 bytes por sensor: ADC alto, ADC bajo, °C)

Nunca se envían comandos de escritura.
"""

from core.elm327 import ELMError
from core.uds import ModuleScanner

LBC_TX = "79B"
LBC_RX = "7BB"
NOMINAL_AH = {24: 66.2, 30: 79.0}


def _u16(d, i):
    return (d[i] << 8) | d[i + 1]


def _u24(d, i):
    return (d[i] << 16) | (d[i + 1] << 8) | d[i + 2]


def _s32(d, i):
    v = (d[i] << 24) | (d[i + 1] << 16) | (d[i + 2] << 8) | d[i + 3]
    return v - (1 << 32) if v & 0x80000000 else v


def parse_group1(payload: bytes, pack_kwh: int | None = None) -> dict:
    """payload = respuesta completa (61 01 ...)."""
    if len(payload) < 38 or payload[0] != 0x61 or payload[1] != 0x01:
        raise ValueError("Respuesta del grupo 1 incompleta")
    d = payload[2:]
    if pack_kwh is None:
        pack_kwh = 30 if len(d) >= 41 else 24
    out = {
        "pack_kwh": pack_kwh,
        "current_a": round(_s32(d, 0) / 1024.0, 2),
        "pack_v": _u16(d, 20) / 100.0,
        "hx": _u16(d, 26) / 100.0,
        "soc": _u24(d, 30) / 10000.0,
        "ah": _u24(d, 33) / 10000.0,
    }
    raw_soh = _u16(d, 28)
    soh = raw_soh / 102.4
    nominal = NOMINAL_AH[pack_kwh]
    if raw_soh in (0, 0xFFFF) or soh > 110:
        out["soh"] = round(out["ah"] / nominal * 100, 1) if out["ah"] else None
        out["soh_source"] = "estimado por capacidad"
    else:
        out["soh"] = round(soh, 1)
        out["soh_source"] = "reportado por la batería"
    return out


def parse_cells(payload: bytes) -> list:
    if len(payload) < 2 + 192 or payload[0] != 0x61 or payload[1] != 0x02:
        raise ValueError("Respuesta del grupo 2 (celdas) incompleta")
    d = payload[2:]
    return [_u16(d, 2 * i) / 1000.0 for i in range(96)]


def parse_temps(payload: bytes) -> list:
    if len(payload) < 2 + 12 or payload[0] != 0x61 or payload[1] != 0x04:
        raise ValueError("Respuesta del grupo 4 (temperaturas) incompleta")
    d = payload[2:]
    temps = []
    for i in range(4):
        adc = _u16(d, i * 3)
        t = d[i * 3 + 2]
        if adc in (0, 0xFFFF):
            continue
        temps.append(t - 256 if t > 127 else t)
    return temps


def capacity_bars(soh):
    """Barras de capacidad aproximadas del tablero (12 nuevas; la 1.ª se pierde ~85 %, luego cada ~6.25 %)."""
    if soh is None:
        return None
    if soh >= 85:
        return 12
    return max(0, 11 - int((85 - soh) // 6.25))


def interpret(res: dict) -> list:
    """Frases en lenguaje simple: [(tono, texto)] con tono ok|warn|bad|info."""
    out = []
    soh = res.get("soh")
    if soh is not None:
        if soh >= 85:
            out.append(("ok", f"Salud de la batería {soh:.0f} %: buen estado, conserva casi toda su capacidad."))
        elif soh >= 70:
            out.append(("warn", f"Salud de la batería {soh:.0f} %: desgaste normal por edad; la autonomía es menor que de nueva."))
        else:
            out.append(("bad", f"Salud de la batería {soh:.0f} %: desgaste alto; la autonomía está muy reducida."))
    cells = res.get("cells") or []
    if cells:
        lo, hi = min(cells), max(cells)
        spread = (hi - lo) * 1000
        weak = cells.index(lo) + 1
        if spread <= 20:
            out.append(("ok", f"Celdas muy parejas (diferencia {spread:.0f} mV)."))
        elif spread <= 50:
            out.append(("ok", f"Celdas balanceadas (diferencia {spread:.0f} mV)."))
        elif spread <= 100:
            out.append(("warn", (f"Desbalance moderado entre celdas ({spread:.0f} mV). La más baja es la n.º {weak}. "
                                 "Cargar al 100 % de vez en cuando ayuda a balancear.")))
        else:
            out.append(("bad", (f"Desbalance alto ({spread:.0f} mV): la celda n.º {weak} está débil. "
                                "Conviene revisarlo en un taller especializado en baterías.")))
    temps = res.get("temps") or []
    if temps:
        t = max(temps)
        if t >= 45:
            out.append(("bad", f"Batería caliente ({t} °C). Evita cargas rápidas seguidas hasta que se enfríe."))
        elif t >= 35:
            out.append(("warn", f"Batería tibia ({t} °C). Normal tras manejar o cargar rápido."))
        else:
            out.append(("ok", f"Temperatura de la batería normal ({t} °C)."))
    if res.get("hx") is not None:
        out.append(("info", f"Hx {res['hx']:.1f} %: conductancia interna; cuanto más alto, menor resistencia (mejor)."))
    return out


class LeafBattery:
    def __init__(self, elm):
        self.elm = elm
        self.ms = ModuleScanner(elm)

    def _group(self, grp):
        msgs, errors = self.ms._request(LBC_TX, LBC_RX, f"21{grp:02X}", 1000)
        pos = self.ms._positive(msgs, 0x21)
        if pos is None:
            neg = self.ms._negative(msgs, 0x21)
            why = f"código 0x{neg:02X}" if neg is not None else (", ".join(errors) or "sin respuesta")
            raise ELMError(f"La batería no respondió al grupo {grp:02X} ({why}).")
        return pos

    def read(self, pack_kwh=None, progress=None):
        progress = progress or (lambda txt: None)
        if not self.elm.is_can:
            raise ELMError("La lectura de la batería del Leaf requiere conexión CAN (ISO 15765-4 11 bits 500 k).")
        try:
            self.elm.set_adaptive_timing(0)
            self.ms._configure_flow_control(LBC_TX, LBC_RX)
            progress("Batería: leyendo estado general...")
            res = parse_group1(self._group(0x01), pack_kwh)
            progress("Batería: leyendo voltaje de las 96 celdas...")
            try:
                res["cells"] = parse_cells(self._group(0x02))
            except (ELMError, ValueError) as exc:
                res["cells"] = []
                res["cells_error"] = str(exc)
            progress("Batería: leyendo temperaturas...")
            try:
                res["temps"] = parse_temps(self._group(0x04))
            except (ELMError, ValueError):
                res["temps"] = []
        finally:
            self.elm.at("ATFCSM0")
            self.elm.reset_addressing()
        res["bars"] = capacity_bars(res.get("soh"))
        if res["cells"]:
            res["cell_min"], res["cell_max"] = min(res["cells"]), max(res["cells"])
            res["cell_spread_mv"] = round((res["cell_max"] - res["cell_min"]) * 1000)
        res["findings"] = interpret(res)
        return res
