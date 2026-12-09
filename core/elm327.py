"""
Controlador del adaptador ELM327 (Veepeak VP11 y compatibles).
"""

import logging
import threading
import time

from core.parser import (
    PROTOCOL_NAMES,
    ParseResult,
    clean_lines,
    parse_response,
    protocol_kind,
)
from core.transport import TransportError

log = logging.getLogger(__name__)


class ELMError(Exception):
    pass


class ELM327:
    PROMPT = b">"

    def __init__(self, transport, log=None):
        self.transport = transport
        self.log = log or (lambda direction, text: None)
        self.lock = threading.RLock()
        self.version = ""
        self.device_desc = ""
        self.protocol_number = ""
        self.protocol_name = ""
        self.kind = "unknown"
        self.connected = False
        self.obd_generic = True   # False si el bus CAN responde pero la ECU no contesta OBD genérico
        self.default_timeout = 5.0
        self._current_header = None
        self._current_cra = None
        self._current_priority = None

    # ------------------------------------------------------------------ bajo nivel
    def send_raw(self, cmd: str, timeout: float | None = None) -> str:
        """Envía un comando y devuelve el texto crudo hasta el prompt '>'."""
        timeout = self.default_timeout if timeout is None else timeout
        with self.lock:
            if not self.transport.is_open:
                raise ELMError("El adaptador no está conectado")
            self.transport.flush_input()
            self.log(">>", cmd)
            try:
                self.transport.write((cmd + "\r").encode("ascii"))
            except TransportError as exc:
                self.connected = False
                raise ELMError(str(exc)) from exc
            buf = bytearray()
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    chunk = self.transport.read(512)
                except TransportError as exc:
                    self.connected = False
                    raise ELMError(str(exc)) from exc
                if chunk:
                    buf.extend(chunk)
                    if self.PROMPT in buf:
                        break
            text = buf.decode("ascii", errors="ignore").replace("\x00", "")
            if self.PROMPT not in buf:
                self.log("<<", text + " [TIMEOUT]")
                if not text.strip():
                    raise ELMError(f"Sin respuesta del adaptador a '{cmd}'")
            else:
                self.log("<<", text.replace("\r", " | ").replace(">", "").strip())
            # Quitar eco si ATE0 no se ha aplicado aún
            lines = text.replace(">", "").split("\r")
            if lines and lines[0].strip().upper().replace(" ", "") == cmd.upper().replace(" ", ""):
                lines = lines[1:]
            return "\r".join(lines)

    def at(self, cmd: str, timeout: float | None = None) -> str:
        raw = self.send_raw(cmd, timeout)
        lines = clean_lines(raw)
        return " ".join(lines).strip()

    def at_ok(self, cmd: str, timeout: float | None = None) -> bool:
        resp = self.at(cmd, timeout)
        return "OK" in resp.upper()

    def query(self, cmd: str, timeout: float | None = None) -> ParseResult:
        raw = self.send_raw(cmd.replace(" ", ""), timeout)
        return parse_response(raw, self.kind)

    # ------------------------------------------------------------------ conexión
    def connect(self, protocol: str = "0", progress=None) -> dict:
        progress = progress or (lambda msg: None)
        with self.lock:
            progress("Abriendo puerto...")
            self.transport.open()
            time.sleep(0.2)
            try:
                self.transport.write(b"\r")
                time.sleep(0.3)
                self.transport.flush_input()
            except TransportError as exc:
                raise ELMError(str(exc)) from exc

            progress("Reiniciando ELM327 (ATZ)...")
            resp = self.at("ATZ", timeout=4.0)
            time.sleep(0.5)
            self.transport.flush_input()
            self.version = resp.replace("ATZ", "").strip()
            self.at("ATE0")
            self.at("ATL0")
            self.at("ATS1")
            self.at("ATH1")
            self.at("ATAT1")
            self.at("ATCAF1")
            ati = self.at("ATI")
            if ati and "?" not in ati:
                self.version = ati
            desc = self.at("AT@1")
            self.device_desc = "" if "?" in desc else desc

            protocols_to_try = [protocol]
            if protocol == "0":
                protocols_to_try += ["6", "8", "7", "9", "5", "4", "3", "2", "1"]

            last_error = ""
            can_alive = False
            self.obd_generic = True
            for proto in protocols_to_try:
                name = PROTOCOL_NAMES.get(proto, proto)
                progress(f"Probando protocolo: {name}...")
                self.at(f"ATSP{proto}")
                self.kind = "unknown"
                try:
                    res = self.query("0100", timeout=20.0 if proto == "0" else 8.0)
                except ELMError as exc:
                    last_error = str(exc)
                    continue
                if res.ok and any(m.data[:1] == b"\x41" for m in res.messages):
                    dpn = self.at("ATDPN")
                    self.protocol_number = dpn.strip().upper()
                    num = self.protocol_number[1:] if len(self.protocol_number) == 2 and self.protocol_number[0] == "A" else self.protocol_number
                    self.protocol_name = PROTOCOL_NAMES.get(num, self.protocol_number)
                    self.kind = protocol_kind(self.protocol_number)
                    self.connected = True
                    break
                last_error = ", ".join(res.errors) or "sin respuesta OBD"
                if proto == "6" and res.errors and all(e.upper() == "NO DATA" for e in res.errors):
                    # En CAN, "NO DATA" (y no "CAN ERROR") indica que hay bus activo que confirma las tramas
                    can_alive = True
            else:
                if can_alive:
                    # Autos que no responden OBD genérico (algunos eléctricos): conectar a CAN 11/500 de todos modos
                    self.at("ATSP6")
                    self.protocol_number = "6"
                    self.protocol_name = PROTOCOL_NAMES["6"]
                    self.kind = "can11"
                    self.connected = True
                    self.obd_generic = False
                    self._current_header = None
                    self._current_cra = None
                    return {
                        "version": self.version,
                        "device": self.device_desc,
                        "protocol_number": self.protocol_number,
                        "protocol_name": self.protocol_name + " — sin OBD genérico",
                        "kind": self.kind,
                        "voltage": self.read_voltage(),
                        "obd_generic": False,
                    }
                raise ELMError(
                    "El adaptador responde pero no se pudo comunicar con la ECU "
                    f"({last_error}). Verifica que el encendido esté en ON o el motor en marcha."
                )

            self._current_header = None
            self._current_cra = None
            return {
                "version": self.version,
                "device": self.device_desc,
                "protocol_number": self.protocol_number,
                "protocol_name": self.protocol_name,
                "kind": self.kind,
                "voltage": self.read_voltage(),
                "obd_generic": True,
            }

    def disconnect(self):
        with self.lock:
            try:
                if self.transport.is_open:
                    try:
                        self.transport.write(b"ATPC\r")
                    except (TransportError, OSError):
                        log.debug("No se pudo enviar ATPC al desconectar", exc_info=True)
                    self.transport.close()
            finally:
                self.connected = False

    def read_voltage(self):
        try:
            resp = self.at("ATRV")
            txt = resp.upper().replace("V", "").strip()
            return float(txt)
        except (ValueError, ELMError):
            return None

    # ------------------------------------------------------------------ direccionamiento
    @property
    def is_can(self):
        return self.kind in ("can11", "can29")

    def set_timeout_ms(self, ms: int):
        val = max(1, min(255, int(ms / 4)))
        self.at(f"ATST{val:02X}")

    def set_adaptive_timing(self, mode: int = 1):
        self.at(f"ATAT{mode}")

    def set_can_target(self, tx: str, rx: str | None = None):
        """Configura encabezado de petición física y filtro de respuesta.

        11 bits: tx='7E0', rx='7E8'
        29 bits: tx='18DA10F1', rx='18DAF110'
        """
        tx = tx.upper()
        if len(tx) == 8:
            prio = tx[:2]
            if prio != self._current_priority:
                self.at(f"ATCP{prio}")
                self._current_priority = prio
            hdr = tx[2:]
        else:
            hdr = tx
        if hdr != self._current_header:
            self.at(f"ATSH{hdr}")
            self._current_header = hdr
        if rx:
            rx = rx.upper()
            if rx != self._current_cra:
                self.at(f"ATCRA{rx}")
                self._current_cra = rx

    def reset_addressing(self):
        """Regresa a direccionamiento funcional OBD (7DF / 18DB33F1) y recepción automática."""
        self.at("ATCRA")
        self.at("ATAR")
        if self.kind == "can29":
            self.at("ATCP18")
            self.at("ATSHDB33F1")
        elif self.kind == "can11":
            self.at("ATSH7DF")
        self._current_header = None
        self._current_cra = None
        self._current_priority = None
        self.set_adaptive_timing(1)
        self.at("ATST32")
