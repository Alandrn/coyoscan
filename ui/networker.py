"""
Hilo de red: consultas a internet (NHTSA) fuera del hilo de la interfaz y del hilo del ELM327.

Igual que ui.worker.Worker: `net.submit(fn, *args, on_done=..., on_error=...)`. Cada trabajo corre en su propio
hilo daemon; el resultado vuelve al hilo de la interfaz con una señal de Qt (conexión en cola). Los trabajos NO
deben tocar SQLite ni widgets: devuelven datos y el callback (ya en el hilo de la interfaz) los guarda/muestra.
"""

import itertools
import logging
import threading

from PySide6.QtCore import QObject, Signal

from core.nhtsa import NhtsaError

log = logging.getLogger(__name__)


class NetWorker(QObject):
    _done = Signal(int, object, object)   # job_id, resultado, mensaje de error

    def __init__(self):
        super().__init__()
        self._ids = itertools.count(1)
        self._callbacks = {}
        self._done.connect(self._dispatch)

    def submit(self, fn, *args, on_done=None, on_error=None, **kwargs):
        job_id = next(self._ids)
        self._callbacks[job_id] = (on_done, on_error)

        def run():
            try:
                result = fn(*args, **kwargs)
                self._done.emit(job_id, result, None)
            except NhtsaError as exc:
                self._done.emit(job_id, None, str(exc))
            except Exception as exc:  # un error inesperado no debe perderse en un hilo
                log.exception("Error en trabajo de red")
                self._done.emit(job_id, None, f"{type(exc).__name__}: {exc}")

        threading.Thread(target=run, daemon=True, name=f"net-{job_id}").start()
        return job_id

    def _dispatch(self, job_id, result, error):
        on_done, on_error = self._callbacks.pop(job_id, (None, None))
        if error is not None:
            if on_error:
                on_error(error)
        elif on_done:
            on_done(result)
