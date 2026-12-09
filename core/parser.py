"""
Parser de respuestas ELM327 con encabezados activos (ATH1) y espacios (ATS1).

Soporta:
- CAN 11 bits (protocolos 6 y 8):  "7E8 06 41 00 BE 3F A8 13"
- CAN 29 bits (protocolos 7 y 9):  "18 DA F1 10 06 41 00 BE 3F A8 13"
- ISO-TP multi-trama (First Frame 1x / Consecutive Frame 2x) reensamblado por ECU.
- Protocolos anteriores (J1850 PWM/VPW, ISO 9141-2, ISO 14230 KWP):
  "48 6B 10 41 00 BE 3F A8 13 C4"  -> encabezado de 3 bytes + datos + checksum.
"""

import re
from dataclasses import dataclass, field

ELM_ERRORS = (
    "NO DATA",
    "UNABLE TO CONNECT",
    "CAN ERROR",
    "BUS ERROR",
    "BUS BUSY",
    "BUS INIT: ...ERROR",
    "BUS INIT:...ERROR",
    "FB ERROR",
    "DATA ERROR",
    "<DATA ERROR",
    "<RX ERROR",
    "RX ERROR",
    "STOPPED",
    "BUFFER FULL",
    "ACT ALERT",
    "LV RESET",
    "ERR",
    "?",
)

_HEX_TOKEN = re.compile(r"^[0-9A-Fa-f]+$")

PROTOCOL_NAMES = {
    "0": "Automático",
    "1": "SAE J1850 PWM (41.6 kbaud)",
    "2": "SAE J1850 VPW (10.4 kbaud)",
    "3": "ISO 9141-2 (5 baud init)",
    "4": "ISO 14230-4 KWP (5 baud init)",
    "5": "ISO 14230-4 KWP (fast init)",
    "6": "ISO 15765-4 CAN (11 bit, 500 kbaud)",
    "7": "ISO 15765-4 CAN (29 bit, 500 kbaud)",
    "8": "ISO 15765-4 CAN (11 bit, 250 kbaud)",
    "9": "ISO 15765-4 CAN (29 bit, 250 kbaud)",
    "A": "SAE J1939 CAN (29 bit, 250 kbaud)",
    "B": "USER1 CAN (11 bit, 125 kbaud)",
    "C": "USER2 CAN (11 bit, 50 kbaud)",
}


def protocol_kind(protocol_number: str) -> str:
    """Devuelve 'can11', 'can29' o 'legacy'."""
    p = (protocol_number or "").upper().strip()
    if len(p) == 2 and p[0] == "A":
        p = p[1]
    if p in ("6", "8", "B", "C"):
        return "can11"
    if p in ("7", "9", "A"):
        return "can29"
    if p in ("1", "2", "3", "4", "5"):
        return "legacy"
    return "unknown"


@dataclass
class EcuMessage:
    ecu: str                  # Identificador de ECU (p. ej. "7E8", "18DAF110", "10")
    data: bytes               # Payload completo (servicio + datos)
    frames: list = field(default_factory=list)


class ParseResult:
    def __init__(self):
        self.messages = []    # lista de EcuMessage
        self.errors = []      # textos de error ELM
        self.raw_lines = []

    def by_ecu(self):
        out = {}
        for m in self.messages:
            out.setdefault(m.ecu, []).append(m.data)
        return out

    def ecus(self):
        seen = []
        for m in self.messages:
            if m.ecu not in seen:
                seen.append(m.ecu)
        return seen

    def first_payload(self, service_response: int | None = None):
        """Primer payload (opcionalmente filtrado por byte de respuesta de servicio)."""
        for m in sorted(self.messages, key=lambda x: ecu_sort_key(x.ecu)):
            if service_response is None or (m.data and m.data[0] == service_response):
                return m
        return None

    @property
    def ok(self):
        return bool(self.messages)

    def __repr__(self):
        return f"ParseResult(messages={self.messages}, errors={self.errors})"


def ecu_sort_key(ecu: str):
    try:
        return int(ecu, 16)
    except ValueError:
        return 1 << 40


def clean_lines(raw: str):
    """Separa la respuesta cruda en líneas útiles."""
    raw = raw.replace(">", "")
    lines = []
    for line in re.split(r"[\r\n]+", raw):
        line = line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("SEARCHING"):
            continue
        if upper.startswith("BUS INIT") and "ERROR" not in upper:
            # "BUS INIT: ...OK" puede venir pegado a datos
            rest = re.sub(r"^BUS INIT:?\s*\.*\s*OK", "", line, flags=re.IGNORECASE).strip()
            if rest:
                lines.append(rest)
            continue
        lines.append(line)
    return lines


def is_error_line(line: str) -> bool:
    upper = line.upper().strip()
    for err in ELM_ERRORS:
        if upper == err or (len(err) > 2 and err in upper):
            return True
    return False


def _tokens(line: str):
    toks = line.split()
    if not toks:
        return None
    if not all(_HEX_TOKEN.match(t) for t in toks):
        return None
    # Si viene sin espacios (ATS0) lo separamos en pares
    if len(toks) == 1 and len(toks[0]) > 3:
        s = toks[0]
        return None if len(s) % 2 else [s[i:i + 2] for i in range(0, len(s), 2)]
    return toks


def parse_response(raw: str, kind: str) -> ParseResult:
    result = ParseResult()
    lines = clean_lines(raw)
    result.raw_lines = lines

    can_frames = {}     # ecu -> lista de listas de bytes
    order = []

    for line in lines:
        if is_error_line(line):
            result.errors.append(line.strip())
            continue
        toks = _tokens(line)
        if toks is None:
            continue

        if kind in ("can11", "can29", "unknown"):
            header = None
            body = None
            if len(toks[0]) == 3:
                header = toks[0].upper()
                body = toks[1:]
            elif kind == "can29" or (kind == "unknown" and len(toks) >= 6 and toks[0].upper() == "18"):
                if len(toks) >= 5:
                    header = "".join(toks[:4]).upper()
                    body = toks[4:]
            if header is not None and kind != "legacy":
                try:
                    data = [int(t, 16) for t in body]
                except ValueError:
                    continue
                if not data:
                    continue
                if header not in can_frames:
                    can_frames[header] = []
                    order.append(header)
                can_frames[header].append(data)
                continue
            if kind != "unknown":
                continue

        # legacy (o unknown que no parece CAN)
        try:
            data = [int(t, 16) for t in toks]
        except ValueError:
            continue
        if len(data) >= 5:
            ecu = f"{data[2]:02X}"
            payload = bytes(data[3:-1])
            result.messages.append(EcuMessage(ecu=ecu, data=payload, frames=[data]))
        elif data:
            result.messages.append(EcuMessage(ecu="??", data=bytes(data), frames=[data]))

    for ecu in order:
        for msg in reassemble_isotp(can_frames[ecu]):
            result.messages.append(EcuMessage(ecu=ecu, data=msg, frames=can_frames[ecu]))

    return result


def reassemble_isotp(frames):
    """Reensambla tramas ISO 15765-2 (con PCI visible) en mensajes completos."""
    messages = []
    current = None
    expected = 0
    next_seq = 1
    for f in frames:
        if not f:
            continue
        pci = f[0]
        ftype = pci >> 4
        if ftype == 0x0:
            length = pci & 0x0F
            if length == 0 and len(f) > 1:
                # CAN-FD escape (no usado en OBD), tomar resto
                length = f[1]
                messages.append(bytes(f[2:2 + length]))
            else:
                messages.append(bytes(f[1:1 + length]))
            current = None
        elif ftype == 0x1:
            expected = ((pci & 0x0F) << 8) | (f[1] if len(f) > 1 else 0)
            current = bytearray(f[2:])
            next_seq = 1
            if len(current) >= expected:
                messages.append(bytes(current[:expected]))
                current = None
        elif ftype == 0x2:
            if current is None:
                continue
            seq = pci & 0x0F
            if seq != (next_seq & 0x0F):
                # Trama fuera de orden: igual concatenamos para no perder datos
                pass
            next_seq += 1
            current.extend(f[1:])
            if len(current) >= expected:
                messages.append(bytes(current[:expected]))
                current = None
        elif ftype == 0x3:
            continue  # Flow control
        else:
            messages.append(bytes(f))
    if current is not None and len(current) > 0:
        messages.append(bytes(current))
    return messages


def hexstr(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)
