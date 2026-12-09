"""
Simulador de ELM327 + vehículo CAN 11 bits (ISO 15765-4, 500 kbaud).

Permite probar toda la app sin coche. Emula:
- Comandos AT principales (ATZ, ATE, ATL, ATS, ATH, ATSP, ATDPN, ATRV, ATSH, ATCRA, ...)
- ECU motor (7E0/7E8) y transmisión (7E1/7E9) por OBD2: modos 01, 02, 03, 04, 06, 07, 09, 0A
- Módulos UDS: ABS (760/768), Airbag (737/73F), BCM (726/72E)
- Controlador de batería del Nissan Leaf (79B/7BB, servicio 0x21 grupos 01/02/04)
- La transmisión responde DTC solo por KWP2000 (servicio 0x18) para probar el respaldo.
- Mensajes multi-trama ISO-TP (VIN, Mode 06, DIDs largos).
- Escenarios de falla (SCENARIOS) para probar el diagnóstico guiado: mezcla pobre, falla de encendido,
  termostato, batería, catalizador, acelerador y sin fallas. "base" es el comportamiento original.
"""

import math
import random  # solo para ruido de datos simulados (no criptografía)
import time

from core.vehicles import with_check_digit

VIN = "1SIMOBD2TEST00001"

# Cada escenario: VIN de ejemplo (con dígito verificador correcto), códigos, códigos "activos" (vuelven como
# pendientes justo después de borrar porque la falla sigue presente), ajustes de combustible largo plazo
# en ralentí y a ~2500 RPM (%), fallas de encendido por cilindro (Modo 06 TID 0B/0C), catalizador, temperatura
# máxima del motor, voltaje de carga, factor del MAF y fallas del acelerador.
_BASE = {
    "title": "Falla de encendido + catalizador (original)",
    "vin": VIN, "stored": ["P0301", "P0420"], "pending": ["P0171"], "permanent": ["P0420"], "active": ["P0301"],
    "mil": True, "trims": (4.7, 4.7), "misfire": None, "cat_ok": False, "coolant_max": 92, "charge_v": 14.0,
    "maf_factor": 1.0, "tps_glitch": False,
}
SCENARIOS = {
    "base": _BASE,
    "mezcla_pobre": {**_BASE, "title": "Mezcla pobre por fuga de vacío (Nissan March 2014)",
                     "vin": with_check_digit("3N1CK3CD0EL200001"), "stored": ["P0171"], "pending": [],
                     "permanent": ["P0171"], "active": ["P0171"], "trims": (19.0, 4.0), "misfire": {},
                     "cat_ok": True, "maf_factor": 0.6},
    "falla_encendido": {**_BASE, "title": "Falla de encendido cilindro 2 (Chevrolet Spark 2015)",
                        "vin": with_check_digit("KL8CB6S90FC700001"), "stored": ["P0302", "P0300"], "pending": [],
                        "permanent": ["P0302"], "active": ["P0302"], "trims": (3.0, 2.0),
                        "misfire": {2: (85, 140), 3: (2, 1)}, "cat_ok": True},
    "termostato": {**_BASE, "title": "Termostato abierto (VW Jetta 2012)",
                   "vin": with_check_digit("3VWDX7AJ0CM300001"), "stored": ["P0128"], "pending": [],
                   "permanent": ["P0128"], "active": [], "trims": (2.0, 1.0), "misfire": {}, "cat_ok": True,
                   "coolant_max": 66},
    "bateria": {**_BASE, "title": "Batería/alternador débil con códigos U (Honda Fit 2010)",
                "vin": with_check_digit("JHMGE8H50AS000001"), "stored": ["U0100", "P0562"], "pending": [],
                "permanent": [], "active": [], "trims": (2.0, 1.0), "misfire": {}, "cat_ok": True, "charge_v": 12.6},
    "catalizador": {**_BASE, "title": "Catalizador gastado (Dodge Attitude 2017)",
                    "vin": with_check_digit("ML3AB56J0HH000001"), "stored": ["P0420"], "pending": [],
                    "permanent": ["P0420"], "active": [], "trims": (1.0, 0.0), "misfire": {}, "cat_ok": False},
    "acelerador": {**_BASE, "title": "Sensor del acelerador con caídas (Hyundai Kona 2021)",
                   "vin": with_check_digit("KM8K12AA0MU600001"), "stored": ["P2135"], "pending": [],
                   "permanent": ["P2135"], "active": ["P2135"], "trims": (1.0, 1.0), "misfire": {},
                   "cat_ok": True, "tps_glitch": True},
    "sin_fallas": {**_BASE, "title": "Sin fallas (Fiat 500 2012)", "vin": with_check_digit("3C3CFFAR0CT000001"),
                   "stored": [], "pending": [], "permanent": [], "active": [], "mil": False, "trims": (1.5, 0.5),
                   "misfire": {}, "cat_ok": True},
}


def dtc_to_bytes(code: str):
    letter = {"P": 0, "C": 1, "B": 2, "U": 3}[code[0]]
    d1 = int(code[1])
    rest = int(code[2:], 16)  # noqa: FURB166 (no es prefijo 0x: son los 3 dígitos del código)
    return [(letter << 6) | (d1 << 4) | (rest >> 8), rest & 0xFF]


def bitmap(pids, base):
    """Genera 4 bytes de bitmap de PIDs soportados para base (0x00, 0x20, ...)."""
    value = 0
    for pid in pids:
        if base < pid <= base + 0x20:
            value |= 1 << (32 - (pid - base))
    if any(p > base + 0x20 for p in pids):
        value |= 1  # siguiente rango soportado
    return [(value >> 24) & 0xFF, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF]


class SimEcu:
    def __init__(self, name, tx, rx):
        self.name = name
        self.tx = tx
        self.rx = rx
        self.obd_pids = set()
        self.stored = []
        self.pending = []
        self.permanent = []
        self.uds = True
        self.kwp_dtc = False
        self.uds_dtcs = []      # (code, ftb, status)
        self.dids = {}
        self.mode09 = {}
        self.mode06 = []
        self.freeze = {}
        self.groups = {}        # servicio 0x21 (lectura por grupo, p. ej. LBC del Leaf)


class SimulatedELM327:
    def __init__(self, scenario: str = "base"):
        self.t0 = time.monotonic()
        self.reset_settings()
        self.clear_count = 0
        self.scenario = scenario if scenario in SCENARIOS else "base"
        self.sc = SCENARIOS[self.scenario]
        self.vin = self.sc["vin"]
        self.mil = self.sc["mil"]
        self.engine_on = True        # las pruebas pueden apagar el "motor" (RPM 0, voltaje de reposo)
        self._build_vehicle()

    def reset_settings(self):
        self.echo = True
        self.linefeeds = False
        self.spaces = True
        self.headers = False
        self.protocol = "0"
        self.protocol_found = False
        self.header = "7DF"
        self.cra = None

    # ------------------------------------------------------------------ vehículo
    def _build_vehicle(self):
        sc = self.sc
        VIN = self.vin  # el VIN del escenario (oculta al global a propósito)
        eng = SimEcu("Motor", "7E0", "7E8")
        eng.obd_pids = {
            0x01, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10,
            0x11, 0x13, 0x14, 0x15, 0x1C, 0x1F, 0x21, 0x24, 0x2F, 0x31, 0x33, 0x3C, 0x42,
            0x43, 0x44, 0x45, 0x46, 0x47, 0x49, 0x4A, 0x4C, 0x51, 0x5C,
        }
        eng.stored = list(sc["stored"])
        eng.pending = list(sc["pending"])
        eng.permanent = list(sc["permanent"])
        eng.uds_dtcs = ([(c, 0x00, 0x2F) for c in sc["stored"]] + [(c, 0x00, 0x24) for c in sc["pending"]])
        self.active = list(sc["active"])
        eng.dids = {
            0xF190: VIN.encode(),
            0xF187: b"SIM-ECM-12345678",
            0xF18C: b"ECM0000123",
            0xF197: b"ENGINE",
            0xF188: b"SW-ECM-01.02.03",
            0xF191: b"HW-ECM-A1",
        }
        eng.mode09 = {
            0x02: [0x01] + list(VIN.encode()),
            0x04: [0x01] + list(b"SIMCAL-ENG-0001\x00"),
            0x06: [0x01, 0x1A, 0x2B, 0x3C, 0x4D],
            0x0A: [0x01] + list(b"ECM\x00-EngineControl\x00\x00"),
        }
        eng.mode06 = [
            # mid, tid, uas, val, min, max
            (0x01, 0x01, 0x0A, 3690, 0, 4000),
            (0x01, 0x05, 0x10, 72, 0, 150),
            (0x01, 0x87, 0x0B, 712, 600, 1100),
            (0x02, 0x07, 0x0A, 410, 0, 3690),
            (0x21, 0x80, 0x01, 312, 0, 256),
            (0x21, 0x82, 0x24, 21, 0, 65535),
            (0x39, 0x80, 0xFE, 0xFFC0, 0xFF00, 0xFFFF),
            (0xA1, 0x0B, 0x24, 14, 0, 65535),
            (0xA1, 0x0C, 0x24, 22, 0, 65535),
            (0xA2, 0x0B, 0x24, 12, 0, 65535),
            (0xA2, 0x0C, 0x24, 20, 0, 65535),
            (0xA3, 0x0B, 0x24, 0, 0, 65535),
            (0xA3, 0x0C, 0x24, 0, 0, 65535),
            (0xA4, 0x0B, 0x24, 1, 0, 65535),
            (0xA4, 0x0C, 0x24, 0, 0, 65535),
        ]
        if sc["misfire"] is not None:
            # Contadores de fallas de encendido por cilindro (4 cilindros): TID 0B = ciclo actual, 0C = promedio
            eng.mode06 = [r for r in eng.mode06 if not 0xA1 <= r[0] <= 0xAD]
            tot_b = sum(v[0] for v in sc["misfire"].values())
            tot_c = sum(v[1] for v in sc["misfire"].values())
            eng.mode06 += [(0xA1, 0x0B, 0x24, tot_b, 0, 65535), (0xA1, 0x0C, 0x24, tot_c, 0, 65535)]
            for cyl in range(1, 5):
                b, c = sc["misfire"].get(cyl, (0, 0))
                eng.mode06 += [(0xA1 + cyl, 0x0B, 0x24, b, 0, 65535), (0xA1 + cyl, 0x0C, 0x24, c, 0, 65535)]
        eng.freeze = {0x04: [0x8C], 0x05: [0x6E], 0x0C: [0x0F, 0xA0], 0x0D: [0x3C], 0x11: [0x40], 0x06: [0x98], 0x07: [0x84]}
        if sc["stored"]:
            eng.freeze[0x02] = dtc_to_bytes(sc["stored"][0])

        tcm = SimEcu("Transmisión", "7E1", "7E9")
        tcm.obd_pids = {0x01, 0x0D, 0x1C}
        tcm.stored = ["P0700"]
        tcm.uds = False
        tcm.kwp_dtc = True
        tcm.uds_dtcs = [("P0700", 0x00, 0xE0), ("P0731", 0x00, 0x60)]
        tcm.dids = {0xF190: VIN.encode(), 0xF187: b"SIM-TCM-0002"}

        abs_ = SimEcu("ABS", "760", "768")
        abs_.uds_dtcs = [("C0035", 0x31, 0x09)]
        abs_.dids = {0xF190: VIN.encode(), 0xF187: b"SIM-ABS-0001", 0xF197: b"ABS/ESP", 0xF188: b"ABS-SW-7.1"}

        srs = SimEcu("Airbag", "737", "73F")
        srs.uds_dtcs = [("B0001", 0x13, 0x08)]
        srs.dids = {0xF187: b"SIM-SRS-0001", 0xF197: b"RESTRAINTS"}

        bcm = SimEcu("BCM", "726", "72E")
        bcm.uds_dtcs = [("U0140", 0x00, 0x08), ("B1318", 0x00, 0x09)]
        bcm.dids = {0xF187: b"SIM-BCM-0001", 0xF197: b"BODY"}

        lbc = SimEcu("LBC Leaf", "79B", "7BB")
        lbc.uds = False
        lbc.groups = self._leaf_groups()

        self.ecus = [eng, tcm, abs_, srs, bcm, lbc]
        self.obd_ecus = [eng, tcm]

    @staticmethod
    def _leaf_groups():
        def be(v, n):
            v &= (1 << (8 * n)) - 1
            return [(v >> (8 * (n - 1 - i))) & 0xFF for i in range(n)]

        g1 = [0] * 39                      # paquete de 24 kWh
        g1[0:4] = be(int(-1.5 * 1024), 4)  # corriente
        g1[8:12] = be(int(-1.5 * 1024), 4)
        g1[20:22] = be(37480, 2)           # 374.80 V
        g1[26:28] = be(6850, 2)            # Hx 68.50 %
        g1[28:30] = be(int(82.5 * 102.4), 2)  # SOH 82.5 %
        g1[30:33] = be(652300, 3)          # SOC 65.23 %
        g1[33:36] = be(546000, 3)          # 54.60 Ah
        cells = [3905 + int(6 * math.sin(i * 0.7)) for i in range(96)]
        cells[41] = 3871                   # una celda algo más baja
        g2 = [b for c in cells for b in be(c, 2)] + [0, 0, 0, 0]
        g4 = []
        for adc, t in ((0x0200, 27), (0x01F8, 28), (0xFFFF, 0xFF), (0x0204, 26)):
            g4 += be(adc, 2) + [t]
        g4 += [0] * (29 - len(g4))
        return {0x01: g1, 0x02: g2, 0x04: g4}

    # ------------------------------------------------------------------ datos en vivo
    def _t(self):
        return time.monotonic() - self.t0

    def _pid_value(self, pid):
        t = self._t()
        sc = self.sc
        on = self.engine_on
        rpm = (800 + 1700 * (0.5 + 0.5 * math.sin(t / 3.0)) + random.uniform(-20, 20)) if on else 0  # nosec B311
        speed = max(0, 60 + 40 * math.sin(t / 7.0)) if on else 0
        coolant = min(sc["coolant_max"], 30 + t * 2)
        load = (20 + 40 * (0.5 + 0.5 * math.sin(t / 3.0))) if on else 0
        tps = 12 + 30 * (0.5 + 0.5 * math.sin(t / 3.0))
        if sc["tps_glitch"] and (t % 5.0) < 0.4:
            tps = 0.0                                  # caída momentánea de la señal del acelerador
        map_kpa = (22 + load * 0.9) if on else 87     # vacío en ralentí ≈ 40 kPa; motor apagado = barométrica
        # MAF físicamente coherente con un motor de 1.6 L (densidad del aire * RPM * presión del múltiple)
        maf = 1.6 * rpm / 120.0 * 0.85 * 1.172 * (map_kpa / 101.3) * sc["maf_factor"]
        # Ajuste largo plazo: interpolado entre ralentí y 2500 RPM (una fuga de vacío pesa más en ralentí)
        frac = max(0.0, min(1.0, (rpm - 800) / 1700)) if on else 0.0
        ltft = sc["trims"][0] + (sc["trims"][1] - sc["trims"][0]) * frac
        charge = sc["charge_v"] + 0.1 * math.sin(t) if on else 12.5
        if pid == 0x01:
            a = (0x80 if self.mil else 0) | len(self.obd_ecus[0].stored)
            return [a, 0x07, 0x65, 0x04 if self.clear_count == 0 else 0x65]
        if pid == 0x03:
            return [0x02, 0x00]
        if pid == 0x04:
            return [int(load * 255 / 100)]
        if pid == 0x05:
            return [int(coolant + 40)]
        if pid == 0x06:
            return [int(128 + 2.5 * math.sin(t))]
        if pid == 0x07:
            return [max(0, min(255, int(128 + ltft * 1.28 + math.sin(t / 5))))]
        if pid == 0x0B:
            return [int(map_kpa)]
        if pid == 0x0C:
            v = int(rpm * 4)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x0D:
            return [int(speed)]
        if pid == 0x0E:
            return [int((10 + 5 * math.sin(t)) * 2 + 128)]
        if pid == 0x0F:
            return [28 + 40]
        if pid == 0x10:
            v = int(maf * 100)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x11:
            return [int(tps * 255 / 100)]
        if pid == 0x13:
            return [0x03]                               # banco 1: sensor 1 (delantero) y 2 (trasero)
        if pid == 0x14:
            v = int((0.45 + 0.4 * math.sin(t * 3)) * 200) if on else 0
            return [max(0, min(255, v)), 0x80]
        if pid == 0x15:
            if sc["cat_ok"]:
                v = int((0.65 + 0.02 * math.sin(t / 4)) * 200)   # catalizador sano: sensor trasero estable
            else:
                v = int((0.45 + 0.4 * math.sin(t * 3)) * 200)   # catalizador gastado: copia al delantero
            return [max(0, min(255, v)), 0xFF]
        if pid == 0x1C:
            return [0x01]
        if pid == 0x1F:
            v = int(t)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x21:
            return [0x00, 0x2A] if self.mil else [0, 0]
        if pid == 0x24:
            lam = int((1.0 + 0.03 * math.sin(t * 2)) * 32768)
            volt = int(3.3 * 8192)
            return [(lam >> 8) & 0xFF, lam & 0xFF, (volt >> 8) & 0xFF, volt & 0xFF]
        if pid == 0x2F:
            return [int(63 * 255 / 100)]
        if pid == 0x31:
            v = 1250 if self.clear_count == 0 else 0
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x33:
            return [87]
        if pid == 0x3C:
            v = int((520 + 40 * math.sin(t / 4) + 40) * 10)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x42:
            v = int(charge * 1000)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x43:
            v = int(load * 255 / 100)
            return [0x00, v & 0xFF]
        if pid == 0x44:
            v = int(1.0 * 32768)
            return [(v >> 8) & 0xFF, v & 0xFF]
        if pid == 0x45:
            return [int(tps * 0.8 * 255 / 100)]
        if pid == 0x46:
            return [31 + 40]
        if pid == 0x47:
            return [int(tps * 255 / 100)]
        if pid in (0x49, 0x4A):
            return [int((15 + tps) * 255 / 100)]
        if pid == 0x4C:
            return [int(tps * 255 / 100)]
        if pid == 0x51:
            return [0x01]
        if pid == 0x5C:
            return [int(min(105, 25 + t * 1.5) + 40)]
        return None

    # ------------------------------------------------------------------ formato
    def _isotp_frames(self, payload):
        if len(payload) <= 7:
            return [[len(payload)] + list(payload)], False
        frames = []
        total = len(payload)
        frames.append([0x10 | ((total >> 8) & 0x0F), total & 0xFF] + list(payload[:6]))
        rest = list(payload[6:])
        seq = 1
        while rest:
            chunk = rest[:7]
            rest = rest[7:]
            frame = [0x20 | (seq & 0x0F)] + chunk
            while len(frame) < 8:
                frame.append(0x00)
            frames.append(frame)
            seq += 1
        return frames, True

    def _fmt_bytes(self, data):
        sep = " " if self.spaces else ""
        return sep.join(f"{b:02X}" for b in data)

    def _format_message(self, rx, payload):
        frames, multi = self._isotp_frames(payload)
        lines = []
        sep = " " if self.spaces else ""
        if self.headers:
            for f in frames:
                lines.append(rx + sep + self._fmt_bytes(f))
        else:
            if not multi:
                lines.append(self._fmt_bytes(frames[0][1:]))
            else:
                lines.append(f"{len(payload):03X}")
                idx = 0
                lines.append(f"{idx}:{sep}" + self._fmt_bytes(frames[0][2:]))
                for f in frames[1:]:
                    idx = (idx + 1) & 0x0F
                    lines.append(f"{idx:X}:{sep}" + self._fmt_bytes(f[1:]))
        return lines

    def _wrap(self, lines):
        eol = "\r\n" if self.linefeeds else "\r"
        return eol.join(lines) + eol + eol + ">"

    # ------------------------------------------------------------------ entrada
    def handle(self, line: str) -> str:
        cmd = line.strip().upper().replace(" ", "")
        prefix = (line.strip() + "\r") if self.echo else ""
        if not cmd:
            return prefix + ">"
        if cmd.startswith("AT"):
            return prefix + self._wrap(self._handle_at(cmd[2:]))
        if not all(c in "0123456789ABCDEF" for c in cmd) or len(cmd) % 2:
            return prefix + self._wrap(["?"])
        data = [int(cmd[i:i + 2], 16) for i in range(0, len(cmd), 2)]
        out = []
        if self.protocol == "0" and not self.protocol_found:
            out.append("SEARCHING...")
            self.protocol_found = True
        if self.protocol not in ("0", "6"):
            return prefix + self._wrap(out + ["UNABLE TO CONNECT"])
        self.protocol_found = True
        responses = self._handle_request(data)
        for rx, payload in responses:
            if self.cra and rx != self.cra:
                continue
            out.extend(self._format_message(rx, payload))
        if not responses or len(out) == (1 if out and out[0] == "SEARCHING..." else 0):
            out.append("NO DATA")
        return prefix + self._wrap(out)

    def _handle_at(self, c):
        ok = ["OK"]
        if c == "Z":
            self.reset_settings()
            return ["", "ELM327 v1.5"]
        if c == "D":
            self.reset_settings()
            return ok
        if c == "I":
            return ["ELM327 v1.5"]
        if c == "@1":
            return ["OBDII to RS232 Interpreter (SIMULADOR)"]
        if c in ("E0", "E1"):
            self.echo = c == "E1"
            return ok
        if c in ("L0", "L1"):
            self.linefeeds = c == "L1"
            return ok
        if c in ("S0", "S1"):
            self.spaces = c == "S1"
            return ok
        if c in ("H0", "H1"):
            self.headers = c == "H1"
            return ok
        if c.startswith(("SP", "TP")):
            p = c[2:].replace("A", "") or "0"
            self.protocol = p
            self.protocol_found = p == "6"
            return ok
        if c == "DPN":
            return ["A6" if self.protocol == "0" else self.protocol]
        if c == "DP":
            return ["AUTO, ISO 15765-4 (CAN 11/500)" if self.protocol == "0" else "ISO 15765-4 (CAN 11/500)"]
        if c == "RV":
            base = self.sc["charge_v"] if self.engine_on else (12.1 if self.scenario == "bateria" else 12.6)
            return [f"{base + random.uniform(-0.1, 0.1):.1f}V"]  # nosec B311
        if c.startswith("SH"):
            self.header = c[2:]
            return ok
        if c.startswith("CRA"):
            self.cra = c[3:] or None
            return ok
        if c == "AR":
            self.cra = None
            return ok
        if c.startswith(("CAF", "AT", "ST", "CP", "CF", "CM", "PC", "M", "CFC", "FC", "BI")):
            return ok
        if c == "WS":
            return ["ELM327 v1.5"]
        return ["?"]

    def _handle_request(self, data):
        header = self.header.upper()
        functional = header in ("7DF", "DB33F1")
        if functional:
            targets = self.obd_ecus
        else:
            targets = [e for e in self.ecus if e.tx == header]
        responses = []
        for ecu in targets:
            payload = self._ecu_request(ecu, data, functional)
            if payload is not None:
                responses.append((ecu.rx, payload))
        return responses

    def _ecu_request(self, ecu, data, functional):
        sid = data[0]
        if sid == 0x01:
            return self._mode01(ecu, data[1:])
        if sid == 0x02:
            return self._mode02(ecu, data[1:])
        if sid in (0x03, 0x07, 0x0A):
            if not ecu.obd_pids:
                return None
            if sid == 0x07 and self.clear_count and ecu.name == "Motor":
                # Una falla que sigue presente vuelve a aparecer como pendiente justo después de borrar
                for code in self.active:
                    if code not in ecu.pending:
                        ecu.pending.append(code)
            lst = {0x03: ecu.stored, 0x07: ecu.pending, 0x0A: ecu.permanent}[sid]
            out = [sid + 0x40, len(lst)]
            for code in lst:
                out += dtc_to_bytes(code)
            return out
        if sid == 0x04:
            if not ecu.obd_pids:
                return None
            ecu.stored = []
            ecu.pending = []
            self.mil = False
            self.clear_count += 1
            return [0x44]
        if sid == 0x06:
            return self._mode06(ecu, data[1:])
        if sid == 0x09:
            return self._mode09(ecu, data[1:])
        if functional:
            return None
        return self._uds(ecu, data)

    def _mode01(self, ecu, pids):
        if not ecu.obd_pids or not pids:
            return None
        out = [0x41]
        for pid in pids[:6]:
            if pid % 0x20 == 0:
                if pid == 0 or any(p > pid for p in ecu.obd_pids):
                    out += [pid] + bitmap(ecu.obd_pids, pid)
                continue
            if pid in ecu.obd_pids:
                val = self._pid_value(pid)
                if ecu.name == "Transmisión" and pid == 0x01:
                    val = [0x00, 0x00, 0x00, 0x00]
                if val is not None:
                    out += [pid] + val
        return out if len(out) > 1 else None

    def _mode02(self, ecu, data):
        if not ecu.freeze or len(data) < 1:
            return None
        pid = data[0]
        frame = data[1] if len(data) > 1 else 0
        if not ecu.stored:
            return None
        if pid % 0x20 == 0:
            return [0x42, pid, frame] + bitmap(set(ecu.freeze.keys()), pid)
        if pid in ecu.freeze:
            return [0x42, pid, frame] + ecu.freeze[pid]
        return None

    def _mode06(self, ecu, data):
        if not ecu.mode06 or not data:
            return None
        mid = data[0]
        mids = sorted({r[0] for r in ecu.mode06})
        if mid % 0x20 == 0:
            return [0x46, mid] + bitmap(set(mids), mid)
        recs = [r for r in ecu.mode06 if r[0] == mid]
        if not recs:
            return None
        out = [0x46]
        for (m, tid, uas, val, mn, mx) in recs:
            out += [m, tid, uas, val >> 8, val & 0xFF, mn >> 8, mn & 0xFF, mx >> 8, mx & 0xFF]
        return out

    def _mode09(self, ecu, data):
        if not ecu.mode09 or not data:
            return None
        info = data[0]
        if info == 0x00:
            return [0x49, 0x00] + bitmap(set(ecu.mode09.keys()), 0)
        if info in ecu.mode09:
            return [0x49, info] + ecu.mode09[info]
        return None

    def _uds(self, ecu, data):
        sid = data[0]
        if sid == 0x3E:
            return [0x7E, 0x00]
        if sid == 0x10:
            sub = data[1] if len(data) > 1 else 1
            return [0x50, sub, 0x00, 0x32, 0x01, 0xF4]
        if sid == 0x22 and len(data) >= 3:
            did = (data[1] << 8) | data[2]
            if did in ecu.dids:
                return [0x62, data[1], data[2]] + list(ecu.dids[did])
            return [0x7F, 0x22, 0x31]
        if sid == 0x21 and ecu.groups:
            grp = data[1] if len(data) > 1 else 0
            if grp in ecu.groups:
                return [0x61, grp] + ecu.groups[grp]
            return [0x7F, 0x21, 0x12]
        if sid == 0x19:
            if not ecu.uds:
                return [0x7F, 0x19, 0x11]
            sub = data[1] if len(data) > 1 else 0
            if sub == 0x01:
                n = len(ecu.uds_dtcs)
                return [0x59, 0x01, 0xFF, 0x01, (n >> 8) & 0xFF, n & 0xFF]
            if sub == 0x02:
                mask = data[2] if len(data) > 2 else 0xFF
                out = [0x59, 0x02, 0xFF]
                for code, ftb, status in ecu.uds_dtcs:
                    if status & mask:
                        out += dtc_to_bytes(code) + [ftb, status]
                return out
            return [0x7F, 0x19, 0x12]
        if sid == 0x18:
            if not ecu.kwp_dtc:
                return [0x7F, 0x18, 0x11]
            out = [0x58, len(ecu.uds_dtcs)]
            for code, _ftb, status in ecu.uds_dtcs:
                out += dtc_to_bytes(code) + [status]
            return out
        if sid == 0x14:
            ecu.uds_dtcs = []
            if ecu.name == "Motor":
                ecu.stored = []
                ecu.pending = []
                self.mil = False
                self.clear_count += 1
            return [0x54]
        return [0x7F, sid, 0x11]
