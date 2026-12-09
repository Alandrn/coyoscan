"""
Verificaciones automáticas para el checkout de reparación. Sin Qt.

Cada verificación se divide en fases. Cada fase tiene una instrucción para el usuario ("enciende el motor", "mantén
2500 RPM"…) y una función que corre en el HILO DEL ELM327 (ui/worker.py) leyendo PIDs, ATRV o Modo 06. Al final,
`conclude` convierte lo medido en un resultado con tono (ok / warn / bad / None = informativo) y una conclusión en
español. Las funciones `analyze_*` son puras (sin ELM) y se prueban en tests/test_checks.py.

Las conclusiones son orientaciones a partir de lo que reporta la computadora del auto, no mediciones de taller.
"""

import logging
import statistics
import threading
import time
from dataclasses import asdict, dataclass, field

from core import battery_test as bt
from core.elm327 import ELMError
from core.guides import (
    CHK_BATTERY,
    CHK_CLEAR,
    CHK_MAF,
    CHK_MAP,
    CHK_MISFIRE,
    CHK_O2,
    CHK_THROTTLE,
    CHK_TRIMS,
    CHK_WARMUP,
)
from core.uds import ModuleInfo, ModuleScanner

log = logging.getLogger(__name__)

OK, WARN, BAD, INFO = bt.OK, bt.WARN, bt.BAD, None
_TONE_RANK = {BAD: 3, WARN: 2, INFO: 1, OK: 0}

IDLE_MAX_RPM = 1100
HIGH_RPM = (2200, 2900)
ENGINE_ON_RPM = 400
TRIM_LIMIT = 10.0


@dataclass
class CheckResult:
    key: str
    title: str
    tone: str | None
    conclusion: str
    details: list = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def evidence(self) -> str:
        return f"{self.title}: {self.conclusion}"

    def to_dict(self):
        return asdict(self)


def worst(tones):
    tones = list(tones)
    return max(tones, key=lambda t: _TONE_RANK.get(t, 0)) if tones else INFO


# ============================================================================ contexto de ejecución
class Ctx:
    """Lo que recibe cada fase en el hilo del ELM: el escáner, progreso y la orden de terminar."""

    def __init__(self, scanner, tick=None, vehicle=None, modules=None):
        self.scanner = scanner
        self.elm = scanner.elm if scanner is not None else None
        self.tick = tick or (lambda text, frac: None)
        self.vehicle = vehicle or {}
        self.modules = modules or []
        self.stop_event = threading.Event()
        self.results = {}               # resultados de fases anteriores (los pone run_phase)

    @property
    def stopped(self):
        return self.stop_event.is_set()

    def supported(self, pid) -> bool:
        sup = getattr(self.scanner, "all_supported", None)
        return not sup or pid in sup          # si no se descubrieron los PIDs, se intenta igual

    def sample(self, pids, seconds, interval=0.15, accept=None, need=None, label="Midiendo"):
        """Lee `pids` repetidamente hasta `seconds` (o hasta juntar `need` muestras aceptadas, o hasta 'Terminar').
        Devuelve lista de dicts pid -> valor (solo las muestras aceptadas)."""
        out = []
        t0 = time.monotonic()
        pids = [p for p in pids if self.supported(p)]
        if not pids:
            return out
        while not self.stopped:
            el = time.monotonic() - t0
            if el >= seconds:
                break
            try:
                res = self.scanner.read_pids(pids)
            except ELMError as e:
                log.info("Lectura fallida durante una verificación: %s", e)
                res = {}
            row = {p: v[0] for p, v in res.items() if v and v[0] is not None}
            if row and (accept is None or accept(row)):
                out.append(row)
            frac = el / seconds
            if need:
                frac = max(frac, len(out) / need)
                if len(out) >= need:
                    break
            self.tick(f"{label}… {len(out)} lecturas", min(frac, 1.0))
            time.sleep(interval)
        return out

    def voltage_avg(self, seconds=4.0):
        vals = []
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds and not self.stopped:
            v = self.elm.read_voltage()
            if v is not None:
                vals.append(v)
            self.tick(f"Midiendo voltaje… {v or 0:.1f} V", (time.monotonic() - t0) / seconds)
            time.sleep(0.25)
        return round(statistics.mean(vals), 2) if vals else None


@dataclass
class Phase:
    key: str
    prompt: str
    run: object                 # fn(ctx) -> dict
    engine: str | None = None   # "on" / "off": para el simulador y para validar
    seconds: int = 10
    finish_button: bool = False  # mostrar "Terminar" (fases largas que se pueden cortar)


@dataclass
class Check:
    key: str
    title: str
    intro: str
    phases: list
    conclude: object            # fn(results: dict, vehicle: dict) -> CheckResult
    needs_can: bool = False


def _avg(rows, pid):
    vals = [r[pid] for r in rows if pid in r]
    return statistics.mean(vals) if vals else None


# ============================================================================ batería y carga
def analyze_battery(rest_v, run_v, run_rpm=None, ev=False) -> CheckResult:
    title = "Batería y carga"
    details, tones = [], []
    tr, txt = bt.rate_rest(rest_v)
    if rest_v is not None:
        details.append(f"Motor apagado: {rest_v:.2f} V — {txt}")
        tones.append(tr)
    if run_rpm is not None and run_rpm < ENGINE_ON_RPM and not ev:
        details.append("En la segunda medición el motor no estaba encendido (0 RPM): no se pudo revisar el alternador.")
        tones.append(INFO)
    elif run_v is not None:
        tc, txt2 = bt.rate_charging(run_v, ev)
        details.append(f"Motor encendido: {run_v:.2f} V — {txt2}")
        tones.append(tc)
    tone = worst(t for t in tones if t is not None) if any(t is not None for t in tones) else INFO
    if not details:
        return CheckResult(CHK_BATTERY, title, INFO, "No se pudo leer el voltaje (ATRV).")
    if tone == OK:
        concl = "Batería y alternador en buen estado."
    elif rest_v is not None and rest_v < 12.2 and (run_v or 0) >= 13.5:
        concl = "La batería está baja pero el alternador carga: carga o cambia la batería."
    elif run_v is not None and run_v < 13.2 and (run_rpm is None or run_rpm >= ENGINE_ON_RPM):
        concl = "El alternador no está cargando bien: revisa banda, alternador y conexiones."
    else:
        concl = details[-1].split(" — ", 1)[-1]
    return CheckResult(CHK_BATTERY, title, tone, concl, details,
                       {"rest_v": rest_v, "run_v": run_v, "run_rpm": run_rpm})


def _ph_volt_off(ctx):
    return {"v": ctx.voltage_avg(4.0)}


def _ph_volt_on(ctx):
    rows = ctx.sample([0x0C], 2.0, need=3, label="Comprobando motor")
    return {"v": ctx.voltage_avg(5.0), "rpm": _avg(rows, 0x0C)}


def _concl_battery(res, vehicle):
    return analyze_battery(res.get("off", {}).get("v"), res.get("on", {}).get("v"), res.get("on", {}).get("rpm"),
                           bool(vehicle.get("fuel") == "Eléctrico"))


# ============================================================================ ajustes de combustible
def bank_totals(rows) -> dict:
    """{banco: ajuste total promedio (corto + largo)} con los bancos que tienen datos."""
    out = {}
    for bank, (st, lt) in ((1, (0x06, 0x07)), (2, (0x08, 0x09))):
        a, b = _avg(rows, st), _avg(rows, lt)
        if a is None and b is None:
            continue
        out[bank] = round((a or 0) + (b or 0), 1)
    return out


def analyze_trims(idle: dict, high: dict) -> CheckResult:
    """idle/high: {banco: ajuste total %}."""
    title = "Ajustes de combustible (ralentí y 2500 RPM)"
    if not idle and not high:
        return CheckResult(CHK_TRIMS, title, INFO, "El auto no reportó ajustes de combustible (PID 06-09).")
    details, tones, kinds = [], [], set()
    for bank in sorted(set(idle) | set(high)):
        i, h = idle.get(bank), high.get(bank)
        txt_i = f"{i:+.1f} %" if i is not None else "sin dato"
        txt_h = f"{h:+.1f} %" if h is not None else "sin dato (no se mantuvo 2500 RPM)"
        pre = f"Banco {bank}: ralentí {txt_i}, 2500 RPM {txt_h}"
        if i is not None and i > TRIM_LIMIT and h is not None and h < TRIM_LIMIT and h <= i - 5:
            tones.append(BAD)
            kinds.add("vacio")
            details.append(pre + " → pobre en ralentí que mejora al acelerar: típico de FUGA DE VACÍO.")
        elif i is not None and i > TRIM_LIMIT and (h is None or h >= TRIM_LIMIT):
            tones.append(BAD)
            kinds.add("gasolina" if h is not None else "pobre")
            details.append(pre + (" → pobre en ralentí y con carga: falta gasolina (bomba, filtro, inyectores) o el "
                                  "MAF lee de menos." if h is not None else " → mezcla pobre en ralentí."))
        elif h is not None and h > TRIM_LIMIT:
            tones.append(WARN)
            kinds.add("gasolina")
            details.append(pre + " → pobre solo con carga: presión de gasolina o MAF.")
        elif (i is not None and i < -TRIM_LIMIT) and (h is None or h < -TRIM_LIMIT):
            tones.append(BAD)
            kinds.add("rica")
            details.append(pre + " → mezcla rica: inyector goteando, presión alta, MAF o sensor de temperatura.")
        elif i is not None and i < -TRIM_LIMIT:
            tones.append(WARN)
            kinds.add("rica")
            details.append(pre + " → rica solo en ralentí: purga del EVAP abierta o inyector goteando.")
        else:
            tones.append(OK)
            details.append(pre + " → dentro de ±10 %.")
    tone = worst(tones)
    if tone == OK:
        concl = "Ajustes dentro de ±10 %: la mezcla está bien."
    elif "vacio" in kinds:
        concl = "Fuga de vacío probable (el ajuste alto en ralentí baja al acelerar)."
    elif "gasolina" in kinds:
        concl = "Falta de gasolina o MAF que lee de menos (pobre también con carga)."
    elif "rica" in kinds:
        concl = "Mezcla rica: entra gasolina de más."
    else:
        concl = "Mezcla pobre en ralentí."
    if len(idle) == 2 and tone != OK and len({t for t in tones}) == 1:
        details.append("Ambos bancos igual: la causa es común a todo el motor (MAF, presión de gasolina, admisión).")
    return CheckResult(CHK_TRIMS, title, tone, concl, details, {"idle": idle, "high": high})


TRIM_PIDS = [0x06, 0x07, 0x08, 0x09, 0x0C]


def _ph_trims_idle(ctx):
    rows = ctx.sample(TRIM_PIDS, 25, accept=lambda r: 0 < r.get(0x0C, 0) <= IDLE_MAX_RPM, need=20, label="Ralentí")
    return {"banks": bank_totals(rows), "n": len(rows)}


def _ph_trims_high(ctx):
    lo, hi = HIGH_RPM
    rows = ctx.sample(TRIM_PIDS, 40, accept=lambda r: lo <= r.get(0x0C, 0) <= hi, need=20, label="A 2500 RPM")
    return {"banks": bank_totals(rows) if len(rows) >= 5 else {}, "n": len(rows)}


def _concl_trims(res, vehicle):
    return analyze_trims(res.get("idle", {}).get("banks", {}), res.get("high", {}).get("banks", {}))


# ============================================================================ fallas de encendido (Modo 06)
def analyze_misfire(rows) -> CheckResult:
    """rows: dicts {mid, tid, value}. MID A2..AD = cilindros 1..12; TID 0B = promedio últimos 10 ciclos,
    TID 0C = ciclo actual."""
    title = "Contadores de fallas de encendido (Modo 06)"
    cyl = {}
    for r in rows:
        mid, tid = r["mid"], r["tid"]
        if 0xA2 <= mid <= 0xAD and tid in (0x0B, 0x0C):
            c = mid - 0xA1
            cyl.setdefault(c, {})[tid] = r["value"]
    if not cyl:
        return CheckResult(CHK_MISFIRE, title, INFO,
                           "El auto no reporta contadores de fallas por cilindro en el Modo 06 (no todas las marcas lo "
                           "hacen). Usa el intercambio de bobinas para ubicar el cilindro.")
    details, bad, warn = [], [], []
    for c in sorted(cyl):
        avg10, cur = cyl[c].get(0x0B, 0), cyl[c].get(0x0C, 0)
        details.append(f"Cilindro {c}: {avg10:.0f} (promedio 10 ciclos) · {cur:.0f} (ciclo actual)")
        top = max(avg10, cur)
        if top >= 10:
            bad.append((top, c))
        elif top >= 3:
            warn.append(c)
    if bad:
        bad.sort(reverse=True)
        names = ", ".join(str(c) for _, c in bad)
        concl = f"Fallas de encendido en el cilindro {names}." if len(bad) == 1 else \
            f"Fallas de encendido en los cilindros {names} (el primero es el peor)."
        if len(bad) >= 3:
            concl += " Varios cilindros a la vez apunta a una causa común: mezcla pobre, vacío o gasolina."
        tone = BAD
    elif warn:
        concl = f"Pocas fallas en el cilindro {', '.join(map(str, warn))}: vigílalo."
        tone = WARN
    else:
        concl = "Sin fallas de encendido en los contadores."
        tone = OK
    return CheckResult(CHK_MISFIRE, title, tone, concl, details,
                       {"cylinders": {str(c): v for c, v in cyl.items()}, "worst": bad[0][1] if bad else None})


def _ph_misfire(ctx):
    if not ctx.elm.is_can:
        return {"error": "El Modo 06 estandarizado solo está disponible en autos CAN (2008 en adelante, aprox.)."}
    res = ctx.scanner.mode06(progress=lambda t: ctx.tick(t, 0.5))
    return {"rows": [{"mid": r.mid, "tid": r.tid, "value": r.value} for r in res if 0xA1 <= r.mid <= 0xAD]}


def _concl_misfire(res, vehicle):
    r = res.get("read", {})
    if r.get("error"):
        return CheckResult(CHK_MISFIRE, "Contadores de fallas de encendido (Modo 06)", INFO, r["error"])
    return analyze_misfire(r.get("rows", []))


# ============================================================================ sensores de oxígeno
def _crossings(vals, mid=0.45):
    n, prev = 0, None
    for v in vals:
        side = v > mid
        if prev is not None and side != prev:
            n += 1
        prev = side
    return n


def analyze_o2(front, rear, seconds) -> CheckResult:
    """front/rear: voltajes (V) del sensor 1 y 2 del banco 1 a ~2500 RPM."""
    title = "Sensores de oxígeno delantero y trasero"
    if len(front) < 5:
        return CheckResult(CHK_O2, title, INFO, "El auto no reporta los sensores de oxígeno de banda estrecha (PID 14/15) "
                           "o no se juntaron suficientes lecturas.")
    seconds = max(seconds, 1)
    fx = _crossings(front)
    f_rate = fx / seconds * 10
    f_avg = statistics.mean(front)
    details = [(f"Delantero: {fx} cambios en {seconds:.0f} s ({f_rate:.1f} por 10 s), promedio {f_avg:.2f} V, "
               f"rango {min(front):.2f}-{max(front):.2f} V")]
    tones, concl = [], []
    if fx < 3:
        tones.append(BAD if (f_avg < 0.3 or f_avg > 0.65) else WARN)
        if f_avg < 0.3:
            concl.append("El sensor delantero se queda en POBRE (≈0.1 V): mezcla pobre real o sensor dañado.")
        elif f_avg > 0.65:
            concl.append("El sensor delantero se queda en RICO (≈0.9 V): mezcla rica real o sensor contaminado.")
        else:
            concl.append("El sensor delantero casi no oscila: está lento/envejecido (o el motor no está caliente).")
    else:
        tones.append(OK)
        concl.append("El sensor delantero oscila normal.")
    if len(rear) >= 5:
        rx = _crossings(rear)
        r_range = max(rear) - min(rear)
        details.append(f"Trasero: {rx} cambios, promedio {statistics.mean(rear):.2f} V, rango {min(rear):.2f}-"
                       f"{max(rear):.2f} V")
        if fx >= 3 and rx >= 0.6 * fx and r_range > 0.4:
            tones.append(BAD)
            concl.append("El trasero copia al delantero: el catalizador ya no almacena oxígeno (catalizador gastado).")
        elif r_range <= 0.3:
            tones.append(OK)
            concl.append("El trasero está estable: el catalizador trabaja.")
        else:
            tones.append(WARN)
            concl.append("El trasero se mueve más de lo normal: el catalizador empieza a perder eficiencia.")
    else:
        details.append("Sin lectura del sensor trasero (PID 15).")
    return CheckResult(CHK_O2, title, worst(tones), " ".join(concl), details,
                       {"front_crossings": fx, "seconds": round(seconds, 1)})


def _ph_o2(ctx):
    t0 = time.monotonic()
    rows = ctx.sample([0x14, 0x15, 0x0C], 15, interval=0.05, label="Leyendo sensores de oxígeno")
    el = time.monotonic() - t0
    return {"front": [r[0x14] for r in rows if 0x14 in r], "rear": [r[0x15] for r in rows if 0x15 in r],
            "seconds": el, "rpm": _avg(rows, 0x0C)}


def _concl_o2(res, vehicle):
    r = res.get("read", {})
    out = analyze_o2(r.get("front", []), r.get("rear", []), r.get("seconds", 15))
    if r.get("rpm") and r["rpm"] < 1500:
        out.details.append("Se midió cerca del ralentí: a ~2500 RPM la prueba es más confiable.")
    return out


# ============================================================================ MAF contra cilindrada / MAP contra barométrica
AIR_DENSITY_25C = 1.184     # g/L a 25 °C y nivel del mar
VOL_EFF = 0.85


def expected_maf(disp_l, rpm, map_kpa=None, baro_kpa=None, iat_c=None):
    """Flujo de aire esperado (g/s) por densidad-velocidad: cilindrada * RPM/120 * eficiencia * densidad."""
    rho = AIR_DENSITY_25C * (298.0 / (273.0 + iat_c) if iat_c is not None else 1.0)
    if map_kpa:
        rho *= map_kpa / 101.3
    else:
        rho *= 0.33 * ((baro_kpa or 101.3) / 101.3)     # vacío típico de ralentí
    return disp_l * rpm / 120.0 * VOL_EFF * rho


def analyze_maf(rows, disp_l) -> CheckResult:
    title = "Sensor MAF contra la cilindrada"
    if not disp_l:
        return CheckResult(CHK_MAF, title, INFO, "Falta la cilindrada del motor: consúltala con la NHTSA o captúrala en "
                           "'Funciones del vehículo → Capturar / corregir'.")
    good = [r for r in rows if 0x10 in r and r.get(0x0C)]
    if len(good) < 5:
        return CheckResult(CHK_MAF, title, INFO, "El auto no reporta el sensor MAF (PID 10) o no se juntaron lecturas en "
                           "ralentí. Muchos motores usan solo sensor MAP.")
    ratios, meas, exps = [], [], []
    for r in good:
        e = expected_maf(disp_l, r[0x0C], r.get(0x0B), r.get(0x33), r.get(0x0F))
        if e > 0:
            ratios.append(r[0x10] / e)
            meas.append(r[0x10])
            exps.append(e)
    ratio = statistics.median(ratios)
    details = [(f"MAF medido en ralentí: {statistics.mean(meas):.2f} g/s · esperado para {disp_l:.1f} L: "
               f"{statistics.mean(exps):.2f} g/s (estimación) · relación {ratio:.0%}")]
    if ratio < 0.7:
        tone, concl = WARN, ("El MAF lee menos aire del esperado: puede estar sucio, o entra aire después del MAF "
                             "(fuga entre el MAF y el cuerpo de aceleración).")
    elif ratio > 1.4:
        tone, concl = WARN, "El MAF lee más aire del esperado: sensor descalibrado o filtro/toma mal colocados."
    else:
        tone, concl = OK, "La lectura del MAF es razonable para la cilindrada del motor."
    details.append("Es una estimación (depende de la eficiencia del motor y la altura): úsala junto con los ajustes "
                   "de combustible.")
    return CheckResult(CHK_MAF, title, tone, concl, details, {"ratio": round(ratio, 2), "disp_l": disp_l})


def _ph_maf(ctx):
    rows = ctx.sample([0x10, 0x0C, 0x0B, 0x33, 0x0F], 30,
                      accept=lambda r: 0 < r.get(0x0C, 0) <= IDLE_MAX_RPM, need=15, label="MAF en ralentí")
    return {"rows": rows}


def _concl_maf(res, vehicle):
    return analyze_maf(res.get("idle", {}).get("rows", []), vehicle.get("displacement_l"))


def analyze_map(off: dict, idle: dict) -> CheckResult:
    """off/idle: {'map': kPa, 'baro': kPa}."""
    title = "Sensor MAP contra presión barométrica"
    details, tones = [], []
    m_off, b_off = off.get("map"), off.get("baro")
    m_idle = idle.get("map")
    baro = b_off or idle.get("baro") or m_off
    if m_off is None and m_idle is None:
        return CheckResult(CHK_MAP, title, INFO, "El auto no reporta el sensor MAP (PID 0B).")
    concl = []
    if m_off is not None and b_off is not None:
        diff = m_off - b_off
        details.append(f"Motor apagado: MAP {m_off:.0f} kPa · barométrica {b_off:.0f} kPa (diferencia {diff:+.0f})")
        if abs(diff) <= 4:
            tones.append(OK)
            concl.append("Con el motor apagado el MAP coincide con la barométrica.")
        else:
            tones.append(BAD)
            concl.append("Con el motor apagado el MAP no coincide con la barométrica: sensor descalibrado o su manguera.")
    elif m_off is not None:
        details.append(f"Motor apagado: MAP {m_off:.0f} kPa (el auto no reporta la barométrica; se usa como referencia)")
    if m_idle is not None and baro:
        r = m_idle / baro
        details.append(f"Ralentí: MAP {m_idle:.0f} kPa = {r:.0%} de la presión exterior")
        if r <= 0.55:
            tones.append(OK)
            concl.append("El vacío en ralentí es bueno.")
        elif r <= 0.7:
            tones.append(WARN)
            concl.append("Vacío algo bajo en ralentí: posible fuga de vacío, sensor o problema mecánico (válvulas).")
        else:
            tones.append(BAD)
            concl.append("Casi no hay vacío en ralentí: fuga grande, manguera del MAP rota o falla mecánica.")
    return CheckResult(CHK_MAP, title, worst(tones) if tones else INFO, " ".join(concl) or "Lectura parcial.", details,
                       {"off": off, "idle": idle})


def _ph_map_off(ctx):
    rows = ctx.sample([0x0B, 0x33, 0x0C], 4, need=8, label="MAP con motor apagado")
    rows = [r for r in rows if r.get(0x0C, 0) < 100]
    return {"map": _avg(rows, 0x0B), "baro": _avg(rows, 0x33)}


def _ph_map_idle(ctx):
    rows = ctx.sample([0x0B, 0x33, 0x0C], 25, accept=lambda r: 0 < r.get(0x0C, 0) <= IDLE_MAX_RPM, need=10,
                      label="MAP en ralentí")
    return {"map": _avg(rows, 0x0B), "baro": _avg(rows, 0x33)}


def _concl_map(res, vehicle):
    return analyze_map(res.get("off", {}), res.get("idle", {}))


# ============================================================================ calentamiento / termostato
def analyze_warmup(series, min_minutes=8.0) -> CheckResult:
    """series: [(segundos, °C)] desde motor frío."""
    title = "Curva de calentamiento (termostato)"
    if len(series) < 3:
        return CheckResult(CHK_WARMUP, title, INFO, "No se juntaron lecturas de temperatura del motor (PID 05).")
    t_end = series[-1][0]
    temps = [c for _, c in series]
    start, top = temps[0], max(temps)
    details = [f"Inicio {start:.0f} °C · máximo {top:.0f} °C · {t_end / 60:.1f} min"]
    reach = next((t for t, c in series if c >= 80), None)
    if start >= 60:
        details.append("El motor no estaba frío al empezar: la prueba es más clara desde motor frío (toda la noche).")
    if top >= 108:
        return CheckResult(CHK_WARMUP, title, BAD, f"El motor se sobrecalentó ({top:.0f} °C): detente y revisa el sistema "
                           "de enfriamiento.", details, {"max": top})
    if reach is not None:
        details.append(f"Llegó a 80 °C en {reach / 60:.1f} min.")
        slow = reach > 20 * 60 and start < 40
        return CheckResult(CHK_WARMUP, title, WARN if slow else OK,
                           "Calienta lento: el termostato podría abrir antes de tiempo." if slow else
                           "El motor llega a su temperatura normal: el termostato funciona.", details,
                           {"max": top, "reach_80_s": reach})
    last = [c for t, c in series if t >= t_end - 180]
    rise = (max(last) - min(last)) if last else 0
    if t_end >= min_minutes * 60 and rise < 2.0 and top < 75:
        details.append(f"En los últimos 3 minutos subió solo {rise:.1f} °C.")
        return CheckResult(CHK_WARMUP, title, BAD, f"La temperatura se estanca en {top:.0f} °C: termostato atorado "
                           "abierto (o sensor de temperatura que lee bajo).", details, {"max": top, "plateau": True})
    return CheckResult(CHK_WARMUP, title, INFO, f"Todavía no llega a 80 °C ({top:.0f} °C). Deja correr la prueba al "
                       f"menos {min_minutes:.0f} minutos desde motor frío, manejando o en ralentí.", details, {"max": top})


def _ph_warmup(ctx, max_minutes=20.0, every=5.0):
    series = []
    t0 = time.monotonic()
    while not ctx.stopped:
        el = time.monotonic() - t0
        if el >= max_minutes * 60:
            break
        try:
            res = ctx.scanner.read_pids([0x05])
        except ELMError:
            res = {}
        v = res.get(0x05)
        if v and v[0] is not None:
            series.append((round(el, 1), float(v[0])))
            if v[0] >= 88 and el > 30:
                break
        cur = f"{series[-1][1]:.0f} °C" if series else "—"
        ctx.tick(f"Temperatura del motor: {cur} · {el / 60:.1f} min (presiona Terminar cuando quieras)",
                 min(el / (max_minutes * 60), 1.0))
        end = time.monotonic() + every
        while time.monotonic() < end and not ctx.stopped:
            time.sleep(0.2)
    return {"series": series}


def _concl_warmup(res, vehicle):
    return analyze_warmup(res.get("run", {}).get("series", []))


# ============================================================================ barrido del acelerador
def analyze_throttle(vals, jump=15.0, window=20) -> CheckResult:
    title = "Barrido del acelerador"
    if len(vals) < 10:
        return CheckResult(CHK_THROTTLE, title, INFO, "El auto no reporta la posición del acelerador (PID 11).")
    glitches = 0
    i = 1
    while i < len(vals):
        if vals[i] <= vals[i - 1] - jump:
            ahead = vals[i + 1:i + 1 + window]           # ~1 s de lecturas: la señal regresa sola = caída
            if ahead and max(ahead) >= vals[i] + jump:
                glitches += 1
                i += window
                continue
        i += 1
    lo, hi = min(vals), max(vals)
    details = [f"Rango recorrido: {lo:.0f} % a {hi:.0f} % · {len(vals)} lecturas · caídas bruscas: {glitches}"]
    if glitches:
        return CheckResult(CHK_THROTTLE, title, BAD, f"La señal tuvo {glitches} caída(s) brusca(s) y regresó: sensor del "
                           "acelerador gastado o falso contacto en el conector.", details, {"glitches": glitches})
    if hi - lo < 50:
        return CheckResult(CHK_THROTTLE, title, WARN, "La señal no tuvo caídas, pero el recorrido fue corto: repite pisando "
                           "despacio hasta el fondo.", details, {"glitches": 0})
    return CheckResult(CHK_THROTTLE, title, OK, "La señal del acelerador sube y baja sin caídas.", details, {"glitches": 0})


def _ph_throttle(ctx):
    rows = ctx.sample([0x11], 15, interval=0.03, label="Pisa despacio hasta el fondo y suelta despacio")
    return {"vals": [r[0x11] for r in rows]}


def _concl_throttle(res, vehicle):
    return analyze_throttle(res.get("sweep", {}).get("vals", []))


# ============================================================================ borrar y verificar
def analyze_clear(before, after, cleared_ok=True, modules=None, permanent=None) -> CheckResult:
    """before/after: códigos almacenados/pendientes (str). permanent: códigos permanentes tras borrar (Modo 0A: no se
    borran con el Modo 04, se apagan solos cuando el monitor vuelve a pasar). modules: [{'name', 'ok', 'msg', 'after'}]."""
    title = "Borrar códigos y verificar"
    details = [f"Antes: {', '.join(sorted(set(before))) or 'sin códigos'}",
               f"Después: {', '.join(sorted(set(after))) or 'sin códigos'}"]
    if permanent:
        details.append(f"Permanentes: {', '.join(sorted(set(permanent)))} (no se pueden borrar con el escáner; se "
                       "quitan solos cuando la computadora comprueba que la falla ya no está, tras unos días de manejo)")
    returned = sorted(set(after) & set(before))
    new = sorted(set(after) - set(before))
    for m in modules or []:
        details.append(f"Módulo {m['name']}: {'borrado' if m['ok'] else 'no se pudo borrar (' + m['msg'] + ')'}"
                       + (f"; regresó: {', '.join(m['after'])}" if m.get("after") else ""))
        returned += [c for c in m.get("after") or [] if c not in returned]
    if not cleared_ok:
        return CheckResult(CHK_CLEAR, title, WARN, "La computadora no aceptó el borrado (algunas solo lo permiten con el "
                           "motor apagado y el switch en ON).", details, {"returned": returned})
    if returned or new:
        codes = ", ".join(returned + new)
        return CheckResult(CHK_CLEAR, title, BAD, f"La falla regresó de inmediato ({codes}): está presente ahora, no es "
                           "un código viejo.", details, {"returned": returned + new})
    return CheckResult(CHK_CLEAR, title, OK, "Ningún código regresó por ahora. Maneja normal 1-2 días y vuelve a escanear: "
                       "algunas fallas tardan en aparecer.", details, {"returned": []})


def _codes(dtcs, permanent=False):
    """Códigos almacenados/pendientes (o solo los permanentes si permanent=True)."""
    return [d.full_code[:5] for d in dtcs if (d.kind == "Permanente") == permanent]


def _ph_clear(ctx):
    sc = ctx.scanner
    before = _codes(sc.read_dtcs())
    ctx.tick("Borrando códigos del motor (Modo 04)…", 0.4)
    ok, err = sc.clear_dtcs()
    mods = []
    ms = ModuleScanner(ctx.elm)
    for m in ctx.modules:
        if not m.get("dtcs") or not m.get("tx"):
            continue
        info = ModuleInfo(tx=m["tx"], rx=m["rx"], name=m.get("name") or m["tx"], protocol=m.get("protocol") or "UDS")
        ctx.tick(f"Borrando {info.name} (servicio 0x14)…", 0.7)
        try:
            mok, msg = ms.clear_module(info)
        except ELMError as e:
            mok, msg = False, str(e)
        mods.append({"name": info.name, "tx": info.tx, "rx": info.rx, "protocol": info.protocol, "ok": mok,
                     "msg": msg, "before": [d["code"][:5] for d in m["dtcs"]]})
    return {"before": before, "ok": ok, "err": err, "modules": mods}


def _ph_verify(ctx):
    sc = ctx.scanner
    ctx.tick("Volviendo a leer los códigos…", 0.3)
    after = sc.read_dtcs()
    prev = ctx.results.get("clear", {})
    ms = ModuleScanner(ctx.elm)
    mods = []
    for m in prev.get("modules", []):
        info = ModuleInfo(tx=m["tx"], rx=m["rx"], name=m["name"], protocol=m["protocol"])
        ctx.tick(f"Leyendo {info.name}…", 0.7)
        try:
            ms.read_module(info)
            m = {**m, "after": [d.full_code[:5] for d in info.dtcs]}
        except ELMError as e:
            m = {**m, "after": [], "msg": f"{m['msg']} / relectura: {e}"}
        mods.append(m)
    return {"after": _codes(after), "permanent": _codes(after, permanent=True), "dtcs": [d.to_dict() for d in after],
            "modules": mods}


def _concl_clear(res, vehicle):
    c, v = res.get("clear", {}), res.get("verify", {})
    return analyze_clear(c.get("before", []), v.get("after", []), c.get("ok", False),
                         v.get("modules", c.get("modules", [])), v.get("permanent"))


# ============================================================================ catálogo
CHECKS = {
    CHK_BATTERY: Check(CHK_BATTERY, "Batería y carga",
                       "Mide el voltaje con el motor apagado (batería) y encendido (alternador).", [
                           Phase("off", "Motor APAGADO desde hace al menos 10 minutos, switch en ON (o el adaptador "
                                 "conectado), luces y A/C apagados.", _ph_volt_off, "off", 5),
                           Phase("on", "Enciende el motor y déjalo en ralentí, sin luces ni A/C.", _ph_volt_on, "on", 8),
                       ], _concl_battery),
    CHK_TRIMS: Check(CHK_TRIMS, "Ajustes de combustible en ralentí y a 2500 RPM",
                     "Compara cuánto corrige la computadora la mezcla en ralentí y con carga.", [
                         Phase("idle", "Motor CALIENTE (aguja de temperatura normal), en P o neutral, freno de mano "
                               "puesto, sin A/C. Déjalo en ralentí.", _ph_trims_idle, "on", 25),
                         Phase("high", "Ahora mantén el motor a unas 2500 RPM con el acelerador, firme, hasta que la "
                               "barra se llene (máximo 40 s).", _ph_trims_high, "on", 40),
                     ], _concl_trims),
    CHK_MISFIRE: Check(CHK_MISFIRE, "Contadores de fallas de encendido por cilindro",
                       "Lee el Modo 06: cuántas fallas de encendido contó la computadora en cada cilindro.", [
                           Phase("read", "Con el switch en ON (mejor con el motor encendido o recién apagado después de "
                                 "manejar).", _ph_misfire, None, 10),
                       ], _concl_misfire, needs_can=True),
    CHK_O2: Check(CHK_O2, "Sensores de oxígeno delantero y trasero",
                  "Revisa que el sensor delantero oscile y que el trasero se mantenga estable (catalizador sano).", [
                      Phase("read", "Motor CALIENTE. Mantén unas 2500 RPM, en P o neutral y con freno de mano, durante "
                            "15 segundos.", _ph_o2, "on", 15),
                  ], _concl_o2),
    CHK_MAF: Check(CHK_MAF, "Sensor MAF contra la cilindrada",
                   "Compara el flujo de aire en ralentí con lo esperado para el tamaño del motor.", [
                       Phase("idle", "Motor CALIENTE en ralentí, sin A/C ni luces.", _ph_maf, "on", 30),
                   ], _concl_maf),
    CHK_MAP: Check(CHK_MAP, "Sensor MAP contra presión barométrica",
                   "Con el motor apagado el MAP debe igualar la presión exterior; en ralentí debe bajar (vacío).", [
                       Phase("off", "Switch en ON con el motor APAGADO.", _ph_map_off, "off", 4),
                       Phase("idle", "Enciende el motor y déjalo en ralentí.", _ph_map_idle, "on", 25),
                   ], _concl_map),
    CHK_WARMUP: Check(CHK_WARMUP, "Curva de calentamiento (termostato)",
                      "Sigue la temperatura del motor desde frío. Puedes manejar mientras tanto (alguien más debe ver "
                      "la pantalla) o dejarlo en ralentí.", [
                          Phase("run", "Empieza con el motor FRÍO (apagado varias horas) y enciéndelo. La prueba termina "
                                "sola al llegar a 88 °C o a los 20 minutos; puedes presionar Terminar antes.",
                                _ph_warmup, "on", 1200, finish_button=True),
                      ], _concl_warmup),
    CHK_THROTTLE: Check(CHK_THROTTLE, "Barrido del acelerador",
                        "Busca caídas en la señal del acelerador mientras lo pisas despacio.", [
                            Phase("sweep", "Switch en ON con el motor APAGADO. Al presionar Comenzar, pisa el acelerador "
                                  "DESPACIO hasta el fondo (5 s) y suéltalo DESPACIO (5 s). Repite si alcanza el tiempo.",
                                  _ph_throttle, "off", 15),
                        ], _concl_throttle),
    CHK_CLEAR: Check(CHK_CLEAR, "Borrar códigos y verificar",
                     "Borra los códigos (Modo 04 y, si leíste Módulos, servicio 0x14 en los módulos con códigos), "
                     "vuelve a leerlos y te dice si la falla regresó.", [
                         Phase("clear", "Switch en ON con el motor APAGADO. Se borrarán los códigos y se reiniciarán los "
                               "monitores de emisiones (no lo hagas justo antes de la verificación vehicular).",
                               _ph_clear, "off", 10),
                         Phase("verify", "Enciende el motor y déjalo 1-2 minutos en ralentí (o maneja un poco). Luego "
                               "presiona Continuar para volver a leer los códigos.", _ph_verify, "on", 10),
                     ], _concl_clear),
}


def run_phase(check: Check, index: int, ctx: Ctx, results: dict) -> dict:
    """Corre la fase `index` (en el hilo del ELM). `results` lleva lo de fases anteriores."""
    phase = check.phases[index]
    ctx.results = results
    ctx.stop_event.clear()
    return phase.run(ctx)
