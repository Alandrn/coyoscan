"""
Escaneo de módulos (ECUs) por diagnóstico UDS (ISO 14229) / KWP2000 sobre CAN.

Solo se usan servicios de LECTURA más el borrado de DTC (con confirmación en la UI):
  0x3E TesterPresent, 0x22 ReadDataByIdentifier, 0x19 ReadDTCInformation,
  0x18 ReadDTCByStatus (KWP2000), 0x14 ClearDiagnosticInformation.
Nunca se envían servicios de escritura, seguridad, rutinas ni programación.
"""

from dataclasses import dataclass, field

from core.dtc import Dtc, parse_kwp_dtcs, parse_uds_dtcs
from core.elm327 import ELMError

NRC = {
    0x10: "Rechazo general",
    0x11: "Servicio no soportado",
    0x12: "Subfunción no soportada",
    0x13: "Longitud o formato incorrecto",
    0x14: "Respuesta demasiado larga",
    0x21: "Ocupado, repetir petición",
    0x22: "Condiciones no correctas",
    0x24: "Secuencia de petición incorrecta",
    0x31: "Fuera de rango",
    0x33: "Acceso de seguridad denegado",
    0x35: "Clave inválida",
    0x36: "Excedido número de intentos",
    0x37: "Tiempo de espera requerido no expirado",
    0x72: "Error general de programación",
    0x78: "Petición recibida, respuesta pendiente",
    0x7E: "Subfunción no soportada en la sesión activa",
    0x7F: "Servicio no soportado en la sesión activa",
}

IDENT_DIDS = [
    (0xF190, "VIN"),
    (0xF187, "Número de parte"),
    (0xF18A, "Proveedor"),
    (0xF18C, "Número de serie ECU"),
    (0xF191, "Hardware"),
    (0xF188, "Software"),
    (0xF197, "Nombre del sistema"),
]


def _rng(start, end, offset, label):
    return [(f"{i:03X}", f"{i + offset:03X}", label) for i in range(start, end + 1)]


PRESETS = {
    "Genérico (OBD 7E0-7E7)": [
        ("7E0", "7E8", "Motor (ECM/PCM)"),
        ("7E1", "7E9", "Transmisión (TCM)"),
        ("7E2", "7EA", "ECU 7E2 (híbrido/TCM GM)"),
        ("7E3", "7EB", "ECU 7E3"),
        ("7E4", "7EC", "ECU 7E4 (batería/híbrido)"),
        ("7E5", "7ED", "ECU 7E5"),
        ("7E6", "7EE", "ECU 7E6"),
        ("7E7", "7EF", "ECU 7E7"),
    ],
    "Ford / Mazda / Lincoln": [
        ("7E0", "7E8", "PCM Motor"),
        ("7E1", "7E9", "TCM Transmisión"),
        ("760", "768", "ABS / Frenos"),
        ("737", "73F", "RCM Airbag"),
        ("726", "72E", "BCM Carrocería"),
        ("720", "728", "IPC Tablero"),
        ("730", "738", "PSCM Dirección"),
        ("733", "73B", "HVAC Clima"),
        ("7D0", "7D8", "APIM / SYNC"),
        ("727", "72F", "ACM Audio"),
        ("731", "739", "TCCM Tracción"),
        ("706", "70E", "IPMA Cámara"),
        ("716", "71E", "GWM Gateway"),
        ("740", "748", "DDM Puerta conductor"),
        ("741", "749", "PDM Puerta pasajero"),
        ("7C4", "7CC", "PAM Estacionamiento"),
    ],
    "Toyota / Lexus": [
        ("7E0", "7E8", "Motor"),
        ("7E1", "7E9", "Transmisión"),
        ("7E2", "7EA", "Híbrido"),
        ("7B0", "7B8", "ABS / VSC"),
        ("780", "788", "Airbag"),
        ("7C0", "7C8", "Tablero"),
        ("7C4", "7CC", "A/C"),
        ("7A1", "7A9", "Dirección EPS"),
        ("750", "758", "Gateway / Carrocería"),
    ],
    "GM (Chevrolet / GMC / Buick)": [
        ("7E0", "7E8", "ECM Motor"),
        ("7E2", "7EA", "TCM Transmisión"),
        ("241", "641", "BCM Carrocería"),
        ("243", "643", "EBCM ABS"),
        ("247", "647", "SDM Airbag"),
        ("24C", "64C", "IPC Tablero"),
        ("251", "651", "HVAC Clima"),
        ("242", "642", "EPS Dirección"),
        ("24A", "64A", "Radio"),
    ],
    "VW / Audi / Seat / Skoda (UDS)": [
        ("7E0", "7E8", "01 Motor"),
        ("7E1", "7E9", "02 Transmisión"),
        ("713", "77D", "03 Frenos ABS"),
        ("715", "77F", "15 Airbag"),
        ("714", "77E", "17 Tablero"),
        ("70E", "778", "09 Electrónica central"),
        ("712", "77C", "44 Dirección asistida"),
        ("710", "77A", "19 Gateway"),
        ("746", "7B0", "08 Clima"),
    ],
    "Hyundai / Kia": [
        ("7E0", "7E8", "Motor"),
        ("7E1", "7E9", "Transmisión"),
        ("7D1", "7D9", "ABS / ESC"),
        ("7D2", "7DA", "Airbag"),
        ("7D4", "7DC", "Dirección MDPS"),
        ("7A0", "7A8", "BCM / IPS"),
        ("7C6", "7CE", "Tablero"),
        ("7B3", "7BB", "Clima"),
    ],
    "Barrido completo 11 bits (700-7F7, resp +8)": _rng(0x700, 0x7F7, 8, "ECU"),
    "Barrido completo 11 bits (700-7FF, resp +0x6A VAG)": _rng(0x700, 0x795, 0x6A, "ECU"),
    "Barrido completo 29 bits (18DAxxF1)": [
        (f"18DA{i:02X}F1", f"18DAF1{i:02X}", "ECU") for i in range(0x00, 0x100) if i != 0xF1
    ],
}


@dataclass
class ModuleInfo:
    tx: str
    rx: str
    name: str
    protocol: str = "UDS"
    identification: dict = field(default_factory=dict)
    dtcs: list = field(default_factory=list)
    dtc_error: str = ""

    def to_dict(self):
        return {
            "tx": self.tx,
            "rx": self.rx,
            "name": self.name,
            "protocol": self.protocol,
            "identification": self.identification,
            "dtcs": [d.to_dict() for d in self.dtcs],
            "dtc_error": self.dtc_error,
        }


def _ascii(data: bytes) -> str:
    txt = "".join(chr(b) if 32 <= b < 127 else " " for b in data).strip()
    if txt and sum(c.isalnum() for c in txt) >= max(1, len(txt) // 2):
        return txt
    return " ".join(f"{b:02X}" for b in data)


class ModuleScanner:
    def __init__(self, elm):
        self.elm = elm
        self.stop_requested = False

    def _request(self, tx, rx, cmd, timeout_ms=None):
        self.elm.set_can_target(tx, rx)
        if timeout_ms is not None:
            self.elm.set_timeout_ms(timeout_ms)
        res = self.elm.query(cmd)
        msgs = [m for m in res.messages if m.ecu.upper() == rx.upper() or len(res.messages) == 1]
        return msgs, res.errors

    @staticmethod
    def _positive(msgs, sid):
        for m in msgs:
            if m.data and m.data[0] == sid + 0x40:
                return m.data
        return None

    @staticmethod
    def _negative(msgs, sid):
        for m in msgs:
            if len(m.data) >= 3 and m.data[0] == 0x7F and m.data[1] == sid and m.data[2] != 0x78:
                return m.data[2]
        return None

    def _configure_flow_control(self, tx, rx):
        if self.elm.kind != "can11":
            self.elm.at("ATFCSM0")
            return
        if int(rx, 16) - int(tx, 16) == 8:
            self.elm.at("ATFCSM0")
        else:
            self.elm.at(f"ATFCSH{tx}")
            self.elm.at("ATFCSD300000")
            self.elm.at("ATFCSM1")

    def probe(self, tx, rx, timeout_ms=100):
        try:
            msgs, _ = self._request(tx, rx, "3E00", timeout_ms)
        except ELMError:
            return False
        for m in msgs:
            if m.data and m.data[0] in (0x7E, 0x7F):
                return True
        return False

    def scan(self, candidates, timeout_ms=100, progress=None, found_cb=None):
        """Recorre candidatos [(tx, rx, nombre)] y devuelve los que respondieron."""
        progress = progress or (lambda i, n, txt: None)
        if not self.elm.is_can:
            raise ELMError("El escaneo de módulos UDS requiere un vehículo con protocolo CAN (2008+ en general).")
        self.stop_requested = False
        found = []
        is29 = self.elm.kind == "can29"
        try:
            self.elm.set_adaptive_timing(0)
            total = len(candidates)
            for idx, (tx, rx, name) in enumerate(candidates):
                if self.stop_requested:
                    break
                if (len(tx) == 8) != is29:
                    continue
                progress(idx + 1, total, f"Probando {tx} → {rx} ({name})")
                self._configure_flow_control(tx, rx)
                if self.probe(tx, rx, timeout_ms):
                    mod = ModuleInfo(tx=tx, rx=rx, name=name if name != "ECU" else f"ECU {tx}")
                    found.append(mod)
                    if found_cb:
                        found_cb(mod)
        finally:
            self.elm.at("ATFCSM0")
            self.elm.reset_addressing()
        return found

    def read_module(self, mod: ModuleInfo, progress=None):
        progress = progress or (lambda txt: None)
        try:
            self.elm.set_adaptive_timing(0)
            self._configure_flow_control(mod.tx, mod.rx)
            progress(f"{mod.name}: leyendo identificación...")
            ident = {}
            for did, label in IDENT_DIDS:
                if self.stop_requested:
                    break
                try:
                    msgs, _ = self._request(mod.tx, mod.rx, f"22{did:04X}", 300)
                except ELMError:
                    continue
                pos = self._positive(msgs, 0x22)
                if pos and len(pos) > 3:
                    ident[label] = _ascii(pos[3:])
            mod.identification = ident
            if ident.get("Nombre del sistema") and mod.name.startswith("ECU "):
                mod.name = f"{ident['Nombre del sistema']} ({mod.tx})"
            progress(f"{mod.name}: leyendo códigos de falla...")
            self._read_dtcs(mod)
        finally:
            self.elm.at("ATFCSM0")
            self.elm.reset_addressing()
        return mod

    def _read_dtcs(self, mod: ModuleInfo):
        mod.dtcs = []
        mod.dtc_error = ""
        msgs, errors = self._request(mod.tx, mod.rx, "1902FF", 1000)
        pos = self._positive(msgs, 0x19)
        if pos:
            mod.protocol = "UDS"
            for code, ftb, status in parse_uds_dtcs(pos):
                mod.dtcs.append(Dtc(code=code, kind="UDS", ecu=mod.name, ftb=ftb, status=status))
            return
        neg19 = self._negative(msgs, 0x19)
        msgs, errors = self._request(mod.tx, mod.rx, "1800FF00", 1000)
        pos = self._positive(msgs, 0x18)
        if pos:
            mod.protocol = "KWP2000"
            for code, status in parse_kwp_dtcs(pos):
                mod.dtcs.append(Dtc(code=code, kind="KWP", ecu=mod.name, status=None))
            return
        neg18 = self._negative(msgs, 0x18)
        parts = []
        if neg19 is not None:
            parts.append(f"UDS 0x19: {NRC.get(neg19, hex(neg19))}")
        if neg18 is not None:
            parts.append(f"KWP 0x18: {NRC.get(neg18, hex(neg18))}")
        if errors:
            parts.append(", ".join(errors))
        mod.dtc_error = " | ".join(parts) or "Sin respuesta a lectura de DTC"

    def clear_module(self, mod: ModuleInfo):
        try:
            self.elm.set_adaptive_timing(0)
            self._configure_flow_control(mod.tx, mod.rx)
            cmd = "14FFFFFF" if mod.protocol == "UDS" else "14FF00"
            msgs, errors = self._request(mod.tx, mod.rx, cmd, 2000)
            if self._positive(msgs, 0x14) is not None:
                return True, "Códigos borrados"
            neg = self._negative(msgs, 0x14)
            if neg is not None:
                return False, NRC.get(neg, hex(neg))
            return False, ", ".join(errors) or "Sin respuesta"
        finally:
            self.elm.at("ATFCSM0")
            self.elm.reset_addressing()
