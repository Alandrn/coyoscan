"""
Operaciones de diagnóstico OBD-II de alto nivel.
"""

import logging
from dataclasses import dataclass, field

from core.dtc import Dtc, parse_obd_dtcs
from core.elm327 import ELMError
from core.mode06 import parse_mode06
from core.parser import ecu_sort_key
from core.pids import PIDS, SUPPORT_PIDS, decode_supported, get_pid

log = logging.getLogger(__name__)

ECU_NAMES = {
    "7E8": "Motor (ECM)", "7E9": "Transmisión (TCM)", "7EA": "ECU 3 (7EA)", "7EB": "ECU 4 (7EB)",
    "7EC": "ECU 5 (7EC)", "7ED": "ECU 6 (7ED)", "7EE": "ECU 7 (7EE)", "7EF": "ECU 8 (7EF)",
    "18DAF110": "Motor (ECM)", "18DAF118": "Transmisión (TCM)",
    "10": "Motor (ECM)", "18": "Transmisión (TCM)", "11": "Motor (ECM)",
}


def ecu_name(ecu: str) -> str:
    return ECU_NAMES.get(ecu.upper(), f"ECU {ecu}")


COMMON_MONITORS = ["Fallas de encendido", "Sistema de combustible", "Componentes integrales"]
SPARK_MONITORS = [
    "Catalizador", "Catalizador calentado", "Sistema evaporativo (EVAP)", "Aire secundario",
    "Refrigerante A/C", "Sensor de oxígeno", "Calentador del sensor de oxígeno", "EGR / VVT",
]
DIESEL_MONITORS = [
    "Catalizador NMHC", "NOx / SCR", "(reservado)", "Presión de sobrealimentación",
    "(reservado)", "Sensor de gases de escape", "Filtro de partículas (DPF)", "EGR / VVT",
]


@dataclass
class Readiness:
    ecu: str
    mil: bool
    dtc_count: int
    ignition: str
    monitors: list = field(default_factory=list)   # (nombre, estado)

    @property
    def summary(self):
        incomplete = sum(1 for _, s in self.monitors if s == "Incompleto")
        complete = sum(1 for _, s in self.monitors if s == "Completo")
        return complete, incomplete


def decode_readiness(ecu: str, data: bytes) -> Readiness:
    a, b, c, d = data[0], data[1], data[2], data[3]
    diesel = bool(b & 0x08)
    r = Readiness(
        ecu=ecu,
        mil=bool(a & 0x80),
        dtc_count=a & 0x7F,
        ignition="Compresión (diésel)" if diesel else "Chispa (gasolina)",
    )
    for i, name in enumerate(COMMON_MONITORS):
        if b & (1 << i):
            r.monitors.append((name, "Incompleto" if b & (1 << (i + 4)) else "Completo"))
        else:
            r.monitors.append((name, "No soportado"))
    names = DIESEL_MONITORS if diesel else SPARK_MONITORS
    for i, name in enumerate(names):
        if name.startswith("("):
            continue
        if c & (1 << i):
            r.monitors.append((name, "Incompleto" if d & (1 << i) else "Completo"))
        else:
            r.monitors.append((name, "No soportado"))
    return r


class OBDScanner:
    def __init__(self, elm):
        self.elm = elm
        self.supported = {}          # ecu -> set(pids)
        self.all_supported = set()
        self.pid_owner = {}          # pid -> ecu preferida
        self.batch_enabled = True

    # ------------------------------------------------------------------ utilidades
    def _query(self, cmd, timeout=None):
        return self.elm.query(cmd, timeout)

    def _positive_messages(self, res, sid):
        return [m for m in sorted(res.messages, key=lambda m: ecu_sort_key(m.ecu)) if m.data and m.data[0] == sid + 0x40]

    # ------------------------------------------------------------------ PIDs soportados
    def discover_pids(self):
        self.supported = {}
        base_ok = {0x00}
        for base in SUPPORT_PIDS:
            if base not in base_ok:
                break
            res = self._query(f"01{base:02X}")
            got_next = False
            for m in self._positive_messages(res, 0x01):
                if len(m.data) >= 6 and m.data[1] == base:
                    pids = decode_supported(m.data[2:6], base)
                    self.supported.setdefault(m.ecu, set()).update(pids)
                    if (base + 0x20) in pids:
                        got_next = True
            if got_next:
                base_ok.add(base + 0x20)
        self.all_supported = set()
        self.pid_owner = {}
        for ecu in sorted(self.supported, key=ecu_sort_key):
            for pid in self.supported[ecu]:
                if pid in SUPPORT_PIDS:
                    continue
                self.all_supported.add(pid)
                self.pid_owner.setdefault(pid, ecu)
        return self.supported

    # ------------------------------------------------------------------ datos en vivo
    def read_pids(self, pids):
        """Lee una lista de PIDs. Devuelve dict pid -> (valor, texto, ecu)."""
        results = {}
        if not pids:
            return results
        batchable = [p for p in pids if PIDS.get(p) and PIDS[p].length]
        singles = [p for p in pids if p not in batchable]
        if self.elm.is_can and self.batch_enabled and len(batchable) > 1:
            for i in range(0, len(batchable), 6):
                group = batchable[i:i + 6]
                cmd = "01" + "".join(f"{p:02X}" for p in group)
                res = self._query(cmd)
                parsed = self._parse_multi(res)
                if not parsed and len(group) > 1:
                    # Algunas ECUs no aceptan peticiones múltiples
                    self.batch_enabled = False
                    singles.extend(group)
                    continue
                results.update(parsed)
                for p in group:
                    if p not in parsed:
                        singles.append(p)
        else:
            singles = list(pids)
        for pid in singles:
            if pid in results:
                continue
            res = self._query(f"01{pid:02X}")
            for m in self._positive_messages(res, 0x01):
                if len(m.data) >= 2 and m.data[1] == pid:
                    owner = self.pid_owner.get(pid)
                    if owner and owner != m.ecu and any(x.ecu == owner for x in res.messages):
                        continue
                    results[pid] = self._decode(pid, m.data[2:], m.ecu)
                    break
        return results

    def _decode(self, pid, data, ecu):
        pdef = get_pid(pid)
        try:
            if pdef.length and len(data) < pdef.length:
                return (None, " ".join(f"{b:02X}" for b in data), ecu)
            value, text = pdef.decode(bytes(data[: pdef.length] if pdef.length else data))
            return (value, text, ecu)
        except Exception:
            # Un dato raro de un auto no debe tumbar la lectura: se muestra en hexadecimal y queda en el registro.
            log.warning("No se pudo decodificar PID %02X de %s: %s", pid, ecu, bytes(data).hex(" "), exc_info=True)
            return (None, " ".join(f"{b:02X}" for b in data), ecu)

    def _parse_multi(self, res):
        out = {}
        for m in self._positive_messages(res, 0x01):
            data = m.data[1:]
            i = 0
            while i < len(data):
                pid = data[i]
                pdef = PIDS.get(pid)
                if not pdef or not pdef.length:
                    break
                chunk = data[i + 1:i + 1 + pdef.length]
                if len(chunk) < pdef.length:
                    break
                owner = self.pid_owner.get(pid)
                if pid not in out or owner == m.ecu:
                    out[pid] = self._decode(pid, chunk, m.ecu)
                i += 1 + pdef.length
        return out

    # ------------------------------------------------------------------ DTC
    def read_dtcs(self):
        dtcs = []
        can = self.elm.is_can
        for sid, kind in ((0x03, "Almacenado"), (0x07, "Pendiente"), (0x0A, "Permanente")):
            try:
                res = self._query(f"{sid:02X}", timeout=8.0)
            except ELMError:
                continue
            for m in self._positive_messages(res, sid):
                for code in parse_obd_dtcs(m.data, can):
                    dtcs.append(Dtc(code=code, kind=kind, ecu=ecu_name(m.ecu)))
        return dtcs

    def clear_dtcs(self):
        res = self._query("04", timeout=10.0)
        ok = bool(self._positive_messages(res, 0x04))
        return ok, ", ".join(res.errors)

    # ------------------------------------------------------------------ readiness
    def readiness(self):
        res = self._query("0101")
        out = []
        for m in self._positive_messages(res, 0x01):
            if len(m.data) >= 6 and m.data[1] == 0x01:
                out.append(decode_readiness(ecu_name(m.ecu), m.data[2:6]))
        return out

    # ------------------------------------------------------------------ freeze frame
    def freeze_frame(self, frame=0):
        rows = []
        res = self._query(f"0202{frame:02X}")
        trigger = None
        for m in self._positive_messages(res, 0x02):
            if len(m.data) >= 5 and m.data[1] == 0x02:
                from core.dtc import decode_dtc
                trigger = decode_dtc(m.data[3], m.data[4]) or None
                break
        if not trigger:
            return None, rows
        supported = set()
        base = 0x00
        while base <= 0xE0:
            res = self._query(f"02{base:02X}{frame:02X}")
            got = False
            for m in self._positive_messages(res, 0x02):
                if len(m.data) >= 7 and m.data[1] == base:
                    pids = decode_supported(m.data[3:7], base)
                    supported.update(pids)
                    got = (base + 0x20) in pids
            if not got:
                break
            base += 0x20
        if not supported:
            supported = {p for p in self.all_supported if p not in (0x01, 0x02, 0x13, 0x1C, 0x1D, 0x51)}
        for pid in sorted(supported):
            if pid in SUPPORT_PIDS or pid == 0x02:
                continue
            try:
                res = self._query(f"02{pid:02X}{frame:02X}")
            except ELMError:
                continue
            for m in self._positive_messages(res, 0x02):
                if len(m.data) >= 4 and m.data[1] == pid:
                    pdef = get_pid(pid)
                    _value, text, ecu = self._decode(pid, m.data[3:], m.ecu)
                    rows.append((pid, pdef.name, text, pdef.unit, ecu_name(ecu)))
                    break
        return trigger, rows

    # ------------------------------------------------------------------ Modo 06
    def mode06(self, progress=None):
        progress = progress or (lambda txt: None)
        if not self.elm.is_can:
            raise ELMError("El Modo 06 con identificadores MID/TID estandarizados solo está disponible en CAN.")
        mids = {}
        base = 0x00
        while base <= 0xE0:
            res = self._query(f"06{base:02X}")
            got = False
            for m in self._positive_messages(res, 0x06):
                if len(m.data) >= 6 and m.data[1] == base:
                    lst = decode_supported(m.data[2:6], base)
                    mids.setdefault(m.ecu, set()).update(lst)
                    if (base + 0x20) in lst:
                        got = True
            if not got:
                break
            base += 0x20
        results = []
        all_mids = sorted({mid for s in mids.values() for mid in s if mid % 0x20})
        for mid in all_mids:
            progress(f"Leyendo MID ${mid:02X}...")
            try:
                res = self._query(f"06{mid:02X}")
            except ELMError:
                continue
            for m in self._positive_messages(res, 0x06):
                results.extend(parse_mode06(ecu_name(m.ecu), m.data))
        return results

    # ------------------------------------------------------------------ Modo 09
    def vehicle_info(self):
        info = {"vin": "", "calid": [], "cvn": [], "ecu_names": [], "ecus": []}
        res = self._query("0900")
        supported = {}
        for m in self._positive_messages(res, 0x09):
            if len(m.data) >= 6 and m.data[1] == 0x00:
                supported[m.ecu] = set(decode_supported(m.data[2:6], 0))
        any_sup = set().union(*supported.values()) if supported else {0x02}

        if 0x02 in any_sup:
            info["vin"] = self.read_vin()
        if 0x04 in any_sup:
            res = self._query("0904", timeout=6.0)
            for m in self._positive_messages(res, 0x09):
                payload = self._mode09_payload(m.data)
                for i in range(0, len(payload), 16):
                    txt = bytes(payload[i:i + 16]).replace(b"\x00", b"").decode("ascii", "ignore").strip()
                    if txt:
                        info["calid"].append((ecu_name(m.ecu), txt))
        if 0x06 in any_sup:
            res = self._query("0906", timeout=6.0)
            for m in self._positive_messages(res, 0x09):
                payload = self._mode09_payload(m.data)
                for i in range(0, len(payload) - 3, 4):
                    info["cvn"].append((ecu_name(m.ecu), "".join(f"{b:02X}" for b in payload[i:i + 4])))
        if 0x0A in any_sup:
            res = self._query("090A", timeout=6.0)
            for m in self._positive_messages(res, 0x09):
                payload = self._mode09_payload(m.data)
                txt = bytes(payload).replace(b"\x00", b" ").decode("ascii", "ignore").strip()
                info["ecu_names"].append((ecu_name(m.ecu), " ".join(txt.split())))
        info["ecus"] = [ecu_name(e) for e in sorted(self.supported or supported, key=ecu_sort_key)]
        return info

    def _mode09_payload(self, data):
        # CAN: 49 PID count datos...   Legacy: 49 PID seq datos (ya concatenados por mensaje)
        if self.elm.is_can:
            return list(data[3:])
        return list(data[3:])

    def read_vin(self):
        res = self._query("0902", timeout=6.0)
        msgs = self._positive_messages(res, 0x09)
        if not msgs:
            return ""
        if self.elm.is_can:
            raw = bytes(msgs[0].data[3:])
        else:
            # Legacy: varios mensajes 49 02 seq A B C D del mismo ECU
            first = msgs[0].ecu
            parts = sorted([m.data for m in msgs if m.ecu == first and len(m.data) >= 7], key=lambda d: d[2])
            raw = b"".join(bytes(p[3:7]) for p in parts)
        vin = "".join(chr(b) for b in raw if 32 < b < 127)
        return vin[-17:] if len(vin) >= 17 else vin

    def misc_info(self):
        out = {}
        if 0x1C in self.all_supported:
            r = self.read_pids([0x1C])
            if 0x1C in r:
                out["Norma OBD"] = r[0x1C][1]
        if 0x51 in self.all_supported:
            r = self.read_pids([0x51])
            if 0x51 in r:
                out["Combustible"] = r[0x51][1]
        if 0xA6 in self.all_supported:
            r = self.read_pids([0xA6])
            if 0xA6 in r:
                out["Odómetro"] = r[0xA6][1] + " km"
        if 0x31 in self.all_supported:
            r = self.read_pids([0x31])
            if 0x31 in r:
                out["Distancia desde borrado DTC"] = r[0x31][1] + " km"
        if 0x21 in self.all_supported:
            r = self.read_pids([0x21])
            if 0x21 in r:
                out["Distancia con MIL encendida"] = r[0x21][1] + " km"
        return out
