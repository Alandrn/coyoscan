"""
Hilo de comunicación: todas las operaciones con el ELM327 se ejecutan aquí para no
bloquear la interfaz. La UI envía trabajos (funciones) y recibe resultados por señales.
"""

import logging
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal

from core.elm327 import ELMError

log = logging.getLogger(__name__)


class Worker(QObject):
    job_done = Signal(int, object, object)      # id, resultado, error (str | None)
    live_data = Signal(object, float)             # valores, muestras/seg
    progress = Signal(str)
    log = Signal(str, str)
    connection_lost = Signal(str)

    def __init__(self):
        super().__init__()
        self._q = queue.Queue()
        self._callbacks = {}
        self._next_id = 1
        self._running = True
        self._live_pids = []
        self._live_lock = threading.Lock()
        self.scanner = None
        self.busy = False
        self.job_done.connect(self._dispatch)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="elm-worker")
        self._thread.start()

    # ------------------------------------------------------------------ API para la UI
    def submit(self, fn, *args, on_done=None, on_error=None, **kwargs):
        job_id = self._next_id
        self._next_id += 1
        self._callbacks[job_id] = (on_done, on_error)
        self._q.put((job_id, fn, args, kwargs))
        return job_id

    def set_live(self, pids):
        with self._live_lock:
            self._live_pids = list(pids or [])

    @property
    def live_active(self):
        with self._live_lock:
            return bool(self._live_pids)

    def stop(self):
        self._running = False
        self._q.put(None)

    # ------------------------------------------------------------------ interno
    def _dispatch(self, job_id, result, error):
        on_done, on_error = self._callbacks.pop(job_id, (None, None))
        if error is not None:
            if on_error:
                on_error(error)
            else:
                self.progress.emit(f"Error: {error}")
        elif on_done:
            on_done(result)

    def _loop(self):
        samples = 0
        t_rate = time.monotonic()
        rate = 0.0
        while self._running:
            with self._live_lock:
                live = list(self._live_pids)
            try:
                item = self._q.get(timeout=0.0 if live else 0.2)
            except queue.Empty:
                item = False
            if item is None:
                break
            if item:
                job_id, fn, args, kwargs = item
                self.busy = True
                try:
                    result = fn(*args, **kwargs)
                    self.job_done.emit(job_id, result, None)
                except ELMError as exc:
                    self.job_done.emit(job_id, None, str(exc))
                    if "conectado" in str(exc) or "Puerto" in str(exc) or "Sin respuesta del adaptador" in str(exc):
                        self.connection_lost.emit(str(exc))
                except Exception as exc:  # el hilo del ELM nunca debe morir por un trabajo
                    log.exception("Error en trabajo del worker")
                    self.job_done.emit(job_id, None, f"{type(exc).__name__}: {exc}")
                finally:
                    self.busy = False
                continue
            if live and self.scanner is not None:
                try:
                    values = self.scanner.read_pids(live)
                    samples += 1
                    now = time.monotonic()
                    if now - t_rate >= 1.0:
                        rate = samples / (now - t_rate)
                        samples = 0
                        t_rate = now
                    self.live_data.emit(values, rate)
                except ELMError as exc:
                    self.set_live([])
                    self.connection_lost.emit(str(exc))
                except Exception as exc:
                    log.exception("Error en datos en vivo")
                    self.progress.emit(f"Error en datos en vivo: {exc}")
                    time.sleep(0.5)
