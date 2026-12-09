"""
Prueba de batería de 12 V y del sistema de carga (alternador) con el voltaje que mide el ELM327 en el
conector OBD (comando ATRV). Funciona en cualquier vehículo, incluso sin comunicación con la ECU.

Pasos: 1) en reposo (motor apagado), 2) arranque (caída mínima), 3) ralentí, 4) ralentí con consumo
(luces, A/C, desempañador). Para eléctricos/híbridos se omite el arranque y el paso 3 mide el
convertidor DC-DC (modo READY).

Nota: el ELM327 puede leer 0.1-0.3 V menos que un multímetro en los bornes de la batería.
"""

import time

from core.elm327 import ELMError

OK, WARN, BAD = "ok", "warn", "bad"


def rate_rest(v):
    """Voltaje en reposo (motor apagado al menos unos minutos)."""
    if v is None:
        return None, "Sin lectura"
    if v >= 12.6:
        return OK, "Batería cargada (≈100 %)."
    if v >= 12.4:
        return OK, "Batería bien (≈75 %)."
    if v >= 12.2:
        return WARN, "Batería a media carga (≈50 %). Maneja un rato o cárgala y vuelve a medir."
    if v >= 12.0:
        return BAD, "Batería baja (≈25 %). Puede fallar al arrancar; cárgala y repite la prueba."
    return BAD, "Batería descargada o dañada. Si después de cargarla sigue baja, hay que reemplazarla."


def rate_crank(vmin, rest=None):
    """Voltaje mínimo durante el arranque."""
    if vmin is None:
        return None, "No se detectó el arranque"
    if rest is not None and rest - vmin < 0.4:
        return None, "No se detectó el arranque (el voltaje casi no bajó). Repite y arranca durante la medición."
    if vmin >= 10.0:
        return OK, "Arranque fuerte: la batería entrega bien la corriente."
    if vmin >= 9.6:
        return WARN, "Arranque débil: la batería empieza a cansarse (o hace frío). Vigílala."
    return BAD, "Caída excesiva al arrancar: batería débil o bornes sulfatados/flojos."


def rate_charging(v, ev=False):
    """Voltaje con el motor encendido (alternador) o en READY (DC-DC en eléctricos)."""
    if v is None:
        return None, "Sin lectura"
    low = 12.9 if ev else 13.2
    if v < low:
        return BAD, ("El sistema NO está cargando la batería. Revisa alternador, banda y fusibles."
                     if not ev else "El convertidor DC-DC no está cargando la batería de 12 V.")
    if v < 13.5 and not ev:
        return WARN, "Carga baja. Algunos autos modernos bajan la carga a propósito; si la batería se descarga, revisa el alternador."
    if v <= 14.8:
        return OK, "Carga correcta."
    if v <= 15.2:
        return WARN, "Carga algo alta. Normal unos minutos tras arrancar en frío; si se mantiene, revisa el regulador."
    return BAD, "Sobrecarga: el regulador del alternador puede estar fallando y dañar la batería."


def rate_load(v_load, v_idle=None, ev=False):
    """Voltaje en ralentí con consumos encendidos."""
    if v_load is None:
        return None, "Sin lectura"
    if v_load < (12.8 if ev else 13.0):
        return BAD, "Con consumo el alternador no alcanza a cargar. Revisa banda, alternador y conexiones."
    if v_idle is not None and v_idle - v_load > 0.6:
        return WARN, "El voltaje cae bastante con consumo; el alternador está al límite."
    return OK, "El sistema de carga soporta bien el consumo."


def overall(results: dict):
    """results: paso -> (tono, texto). Devuelve (tono, resumen)."""
    tones = [r[0] for r in results.values() if r and r[0]]
    if not tones:
        return None, "Haz al menos una medición."
    if BAD in tones:
        return BAD, "Hay un problema en la batería o el sistema de carga. Revisa el detalle de cada paso."
    if WARN in tones:
        return WARN, "Todo funciona, pero algo está al límite. Revisa el detalle."
    return OK, "Batería y sistema de carga en buen estado."


class BatteryTester:
    def __init__(self, elm):
        self.elm = elm
        self.stop_requested = False

    def read_v(self):
        return self.elm.read_voltage()

    def average(self, seconds=3.0, interval=0.25):
        vals = []
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self.stop_requested:
            v = self.read_v()
            if v:
                vals.append(v)
            time.sleep(interval)
        return round(sum(vals) / len(vals), 2) if vals else None

    def crank(self, seconds=12.0, tick=None):
        """Lee el voltaje lo más rápido posible mientras el usuario da marcha. Devuelve (mínimo, muestras)."""
        samples = []
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds and not self.stop_requested:
            try:
                v = self.read_v()
            except ELMError:
                # El adaptador puede reiniciarse si el voltaje cae demasiado
                time.sleep(0.2)
                continue
            if v:
                samples.append((round(time.monotonic() - t0, 2), v))
                if tick:
                    tick(v, seconds - (time.monotonic() - t0))
        if not samples:
            return None, samples
        return min(v for _, v in samples), samples
