"""
Transportes de comunicación con el adaptador ELM327.

- SerialTransport: puerto COM (Bluetooth SPP en Windows crea un COM virtual, p. ej. VEEPEAK VP11).
- TcpTransport: adaptadores WiFi o emuladores (ELM327-emulator) por host:puerto.
- SimTransport: simulador interno para probar la app sin vehículo.
"""

import logging
import socket
import threading
import time

log = logging.getLogger(__name__)


class TransportError(Exception):
    pass


class BaseTransport:
    name = "base"

    def open(self):
        raise NotImplementedError

    def close(self):
        raise NotImplementedError

    def write(self, data: bytes):
        raise NotImplementedError

    def read(self, size: int = 256) -> bytes:
        """Lee lo disponible (puede devolver b'' si no hay datos en el timeout corto)."""
        raise NotImplementedError

    def flush_input(self):
        pass

    @property
    def is_open(self) -> bool:
        raise NotImplementedError


class SerialTransport(BaseTransport):
    name = "serial"

    def __init__(self, port: str, baudrate: int = 38400):
        self.port = port
        self.baudrate = baudrate
        self._ser = None

    def open(self):
        try:
            import serial
        except ImportError as exc:
            raise TransportError("Falta pyserial: pip install pyserial") from exc
        try:
            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=0.05,
                write_timeout=2.0,
            )
        except Exception as exc:
            raise TransportError(f"No se pudo abrir {self.port}: {exc}") from exc

    def close(self):
        if self._ser is not None:
            try:
                self._ser.close()
            except OSError:  # serial.SerialException hereda de OSError
                log.debug("Error al cerrar el puerto %s", self.port, exc_info=True)
            self._ser = None

    def write(self, data: bytes):
        if self._ser is None:
            raise TransportError("Puerto cerrado")
        try:
            self._ser.write(data)
            self._ser.flush()
        except Exception as exc:
            raise TransportError(f"Error escribiendo: {exc}") from exc

    def read(self, size: int = 256) -> bytes:
        if self._ser is None:
            raise TransportError("Puerto cerrado")
        try:
            waiting = self._ser.in_waiting
            return self._ser.read(max(1, min(size, waiting or 1)))
        except Exception as exc:
            raise TransportError(f"Error leyendo: {exc}") from exc

    def flush_input(self):
        if self._ser is not None:
            try:
                self._ser.reset_input_buffer()
            except OSError:
                log.debug("No se pudo vaciar el búfer de %s", self.port, exc_info=True)

    @property
    def is_open(self) -> bool:
        return self._ser is not None and self._ser.is_open


class TcpTransport(BaseTransport):
    name = "tcp"

    def __init__(self, host: str, port: int = 35000):
        self.host = host
        self.port = port
        self._sock = None

    def open(self):
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=5)
            self._sock.settimeout(0.05)
        except Exception as exc:
            raise TransportError(f"No se pudo conectar a {self.host}:{self.port}: {exc}") from exc

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                log.debug("Error al cerrar el socket %s:%s", self.host, self.port, exc_info=True)
            self._sock = None

    def write(self, data: bytes):
        if self._sock is None:
            raise TransportError("Socket cerrado")
        try:
            self._sock.sendall(data)
        except Exception as exc:
            raise TransportError(f"Error escribiendo: {exc}") from exc

    def read(self, size: int = 256) -> bytes:
        if self._sock is None:
            raise TransportError("Socket cerrado")
        try:
            data = self._sock.recv(size)
            if data == b"":
                raise TransportError("Conexión cerrada por el adaptador")
            return data
        except TimeoutError:
            return b""
        except TransportError:
            raise
        except Exception as exc:
            raise TransportError(f"Error leyendo: {exc}") from exc

    def flush_input(self):
        if self._sock is None:
            return
        self._sock.settimeout(0.0)
        try:
            while True:
                if not self._sock.recv(1024):
                    break
        except OSError:  # BlockingIOError = búfer vacío (lo normal)
            pass
        finally:
            self._sock.settimeout(0.05)

    @property
    def is_open(self) -> bool:
        return self._sock is not None


class SimTransport(BaseTransport):
    """Transporte en memoria conectado al simulador de ELM327."""

    name = "sim"

    def __init__(self, latency: float = 0.01, scenario: str = "base"):
        from core.simulator import SimulatedELM327

        self.latency = latency
        self._elm = SimulatedELM327(scenario)
        self._rx = bytearray()
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._open = False

    @property
    def simulator(self):
        return self._elm

    def open(self):
        self._open = True

    def close(self):
        self._open = False

    def write(self, data: bytes):
        if not self._open:
            raise TransportError("Simulador cerrado")
        self._buf.extend(data)
        while b"\r" in self._buf:
            idx = self._buf.index(b"\r")
            line = bytes(self._buf[:idx]).decode("ascii", errors="ignore")
            del self._buf[: idx + 1]
            if self.latency:
                time.sleep(self.latency)
            response = self._elm.handle(line)
            with self._lock:
                self._rx.extend(response.encode("ascii"))

    def read(self, size: int = 256) -> bytes:
        if not self._open:
            raise TransportError("Simulador cerrado")
        with self._lock:
            if not self._rx:
                time.sleep(0.002)
                return b""
            chunk = bytes(self._rx[:size])
            del self._rx[:size]
            return chunk

    def flush_input(self):
        with self._lock:
            self._rx.clear()

    @property
    def is_open(self) -> bool:
        return self._open


def list_serial_ports():
    """Devuelve lista de (puerto, descripción)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    ports = []
    for p in list_ports.comports():
        desc = p.description or ""
        if p.hwid and "BTHENUM" in p.hwid.upper():
            desc = f"{desc} [Bluetooth]"
        ports.append((p.device, desc))
    return ports
