"""
Diagnóstico guiado: convierte los datos del escaneo en hallazgos en lenguaje simple.

- explain_dtc(code): sistema, gravedad, explicación y qué revisar primero.
- analyze_session(session): analiza códigos, monitores, voltaje, Modo 06 y datos en vivo guardados.
- analyze_engine_test(idle, high): analiza la prueba guiada (ralentí + 2500 RPM) con muestras por PID.

Gravedad: "alta" (atender pronto / no forzar el auto), "media", "baja", "ok" (todo bien).
"""

from dataclasses import asdict, dataclass, field
from itertools import pairwise
from statistics import mean, pstdev

ALTA, MEDIA, BAJA, OKS = "alta", "media", "baja", "ok"
_ORDER = {ALTA: 0, MEDIA: 1, BAJA: 2, OKS: 3}


@dataclass
class Finding:
    severity: str
    title: str
    detail: str
    checks: list = field(default_factory=list)
    source: str = ""

    def to_dict(self):
        return asdict(self)


def sort_findings(items):
    return sorted(items, key=lambda f: _ORDER.get(f.severity, 9))


# ---------------------------------------------------------------------- explicaciones de DTC
# (desde, hasta, sistema, gravedad, explicación, revisiones)
_RANGES = [
    ("P0010", "P0025", "Distribución variable (VVT)", MEDIA,
     "La computadora no logra controlar el tiempo del árbol de levas.",
     ["Nivel y estado del aceite (aceite sucio o bajo es la causa n.º 1)", "Solenoide / válvula VVT y su conector",
      "Cadena o banda de distribución estirada"]),
    ("P0030", "P0064", "Calentador del sensor de oxígeno", BAJA,
     "Falla el calentador de un sensor de oxígeno; el motor contamina más al arrancar en frío.",
     ["Fusible del calentador", "Conector y cables del sensor", "Sensor de oxígeno (resistencia del calentador)"]),
    ("P0068", "P0068", "Admisión de aire", MEDIA, "Las lecturas de MAF/MAP y acelerador no coinciden.",
     ["Fugas de vacío después del MAF", "Sensor MAF/MAP", "Cuerpo de aceleración sucio"]),
    ("P0087", "P0093", "Presión de combustible", ALTA, "La presión de combustible está fuera de rango.",
     ["Bomba de gasolina", "Filtro de combustible", "Regulador / sensor de presión"]),
    ("P0100", "P0104", "Sensor de flujo de aire (MAF)", MEDIA,
     "El sensor que mide el aire que entra al motor da lecturas incorrectas.",
     ["Filtro de aire", "Limpiar el MAF con limpiador especial (no tocar el filamento)", "Conector del MAF", "Fugas entre el MAF y el motor"]),
    ("P0105", "P0109", "Sensor de presión del múltiple (MAP)", MEDIA, "Lecturas incorrectas del sensor MAP.",
     ["Manguera de vacío del sensor", "Conector", "Sensor MAP"]),
    ("P0110", "P0114", "Sensor de temperatura del aire (IAT)", BAJA, "Lecturas incorrectas del sensor de temperatura del aire.",
     ["Conector del sensor (a menudo está en el MAF)", "Sensor IAT"]),
    ("P0115", "P0119", "Sensor de temperatura del motor", MEDIA,
     "El sensor de temperatura del refrigerante da lecturas fuera de rango; puede afectar el ventilador y el consumo.",
     ["Nivel de refrigerante", "Conector del sensor", "Sensor de temperatura"]),
    ("P0120", "P0124", "Sensor del acelerador (TPS)", MEDIA, "El sensor de posición del acelerador da lecturas erráticas.",
     ["Conector del cuerpo de aceleración", "Cuerpo de aceleración", "Sensor TPS"]),
    ("P0125", "P0125", "Temperatura del motor", BAJA, "El motor tarda demasiado en calentarse.",
     ["Termostato (atorado abierto)", "Sensor de temperatura", "Nivel de refrigerante"]),
    ("P0128", "P0128", "Termostato", BAJA,
     "El motor no llega a su temperatura normal; casi siempre es el termostato atorado abierto. Gasta más gasolina.",
     ["Termostato", "Sensor de temperatura del refrigerante", "Ventilador que se queda encendido"]),
    ("P0130", "P0167", "Sensor de oxígeno", MEDIA,
     "Un sensor de oxígeno no responde como debe. Afecta la mezcla y el consumo.",
     ["Fugas en el escape antes del sensor", "Conector y cables del sensor", "Sensor de oxígeno"]),
    ("P0171", "P0171", "Mezcla pobre (banco 1)", MEDIA,
     "Entra más aire o menos gasolina de lo que la computadora espera.",
     ["Fugas de vacío (mangueras rotas, empaque de admisión)", "Sensor MAF sucio", "Presión de combustible / filtro / bomba",
      "Inyectores tapados"]),
    ("P0172", "P0172", "Mezcla rica (banco 1)", MEDIA, "Entra demasiada gasolina para el aire medido.",
     ["Inyector goteando", "Presión de combustible alta (regulador)", "Sensor MAF / temperatura", "Filtro de aire muy sucio"]),
    ("P0174", "P0174", "Mezcla pobre (banco 2)", MEDIA, "Entra más aire o menos gasolina de lo esperado en el banco 2.",
     ["Fugas de vacío", "Sensor MAF sucio", "Presión de combustible"]),
    ("P0175", "P0175", "Mezcla rica (banco 2)", MEDIA, "Exceso de gasolina en el banco 2.",
     ["Inyector goteando", "Presión de combustible alta", "Sensor MAF"]),
    ("P0200", "P0212", "Inyectores", ALTA, "Falla eléctrica en el circuito de un inyector.",
     ["Conector del inyector", "Cableado", "Inyector"]),
    ("P0217", "P0217", "Sobrecalentamiento", ALTA, "El motor se sobrecalentó.",
     ["DETENTE si la aguja de temperatura sube", "Nivel de refrigerante (con el motor frío)", "Ventilador del radiador", "Bomba de agua / termostato"]),
    ("P0220", "P0229", "Sensor del acelerador/pedal", MEDIA, "Lecturas incorrectas de un sensor de acelerador o pedal.",
     ["Conector del pedal / cuerpo de aceleración", "Sensor"]),
    ("P0230", "P0232", "Bomba de combustible", ALTA, "Falla en el circuito de la bomba de gasolina.",
     ["Relevador y fusible de la bomba", "Conector de la bomba"]),
    ("P0261", "P0272", "Inyectores", ALTA, "Falla eléctrica en el circuito de un inyector.",
     ["Conector del inyector", "Cableado", "Inyector"]),
    ("P0300", "P0300", "Fallas de encendido", ALTA,
     "Varios cilindros están fallando (el motor 'tiembla'). Manejar así puede dañar el catalizador.",
     ["Bujías", "Bobinas de encendido", "Fugas de vacío", "Presión de combustible", "Inyectores"]),
    ("P0301", "P0312", "Falla de encendido en un cilindro", ALTA,
     "Un cilindro específico está fallando (el último número del código es el cilindro). Si la luz parpadea, no aceleres fuerte.",
     ["Bujía de ese cilindro", "Bobina: intercámbiala con otro cilindro y mira si la falla se mueve", "Inyector de ese cilindro",
      "Compresión del cilindro"]),
    ("P0325", "P0334", "Sensor de cascabeleo (detonación)", BAJA, "Falla el sensor que detecta el golpeteo del motor.",
     ["Conector y cable del sensor", "Sensor de detonación"]),
    ("P0335", "P0339", "Sensor del cigüeñal (CKP)", ALTA, "Falla el sensor de posición del cigüeñal; el motor puede apagarse o no arrancar.",
     ["Conector del sensor", "Sensor CKP", "Rueda dentada (reluctor)"]),
    ("P0340", "P0349", "Sensor del árbol de levas (CMP)", MEDIA, "Falla el sensor de posición del árbol de levas.",
     ["Conector", "Sensor CMP", "Sincronización de la distribución"]),
    ("P0350", "P0362", "Bobinas de encendido", ALTA, "Falla en el circuito de una bobina de encendido.",
     ["Conector de la bobina", "Bobina", "Cableado"]),
    ("P0400", "P0409", "Recirculación de gases (EGR)", BAJA, "El sistema EGR no funciona como debe.",
     ["Válvula EGR tapada de carbón", "Conductos EGR", "Sensor de posición EGR"]),
    ("P0410", "P0419", "Aire secundario", BAJA, "Falla el sistema de aire secundario.", ["Bomba de aire", "Válvula check"]),
    ("P0420", "P0420", "Catalizador (banco 1)", BAJA,
     "El convertidor catalítico ya no limpia bien los gases. No es urgente, pero no pasará verificación.",
     ["Primero corregir fallas de encendido o mezcla si las hay", "Fugas en el escape", "Sensor de oxígeno trasero", "Catalizador"]),
    ("P0430", "P0430", "Catalizador (banco 2)", BAJA, "El catalizador del banco 2 ya no limpia bien los gases.",
     ["Fallas de encendido o mezcla", "Fugas en el escape", "Sensor de oxígeno trasero", "Catalizador"]),
    ("P0440", "P0446", "Sistema evaporativo (EVAP)", BAJA,
     "Hay una fuga o falla en el sistema que atrapa los vapores de gasolina. No afecta el manejo.",
     ["Tapón de gasolina: apriétalo hasta que truene o cámbialo", "Mangueras del cánister", "Válvula de purga / ventilación"]),
    ("P0455", "P0457", "Fuga grande en EVAP", BAJA, "Fuga grande de vapores de gasolina; muy seguido es el tapón.",
     ["Tapón de gasolina flojo o sin empaque", "Mangueras del cánister", "Válvula de purga"]),
    ("P0480", "P0485", "Ventilador del radiador", ALTA, "Falla el control del ventilador; riesgo de sobrecalentamiento.",
     ["Relevador y fusible del ventilador", "Motor del ventilador", "Conector"]),
    ("P0500", "P0503", "Sensor de velocidad", MEDIA, "No hay señal correcta de velocidad del vehículo.",
     ["Conector del sensor de velocidad", "Sensor", "Sensores de rueda del ABS (en autos modernos)"]),
    ("P0505", "P0509", "Control de ralentí", MEDIA, "La computadora no logra controlar las RPM en ralentí.",
     ["Cuerpo de aceleración sucio (limpiar)", "Válvula IAC", "Fugas de vacío", "Reaprendizaje de ralentí tras limpiar"]),
    ("P0520", "P0524", "Presión de aceite", ALTA, "Problema con la presión de aceite o su sensor.",
     ["NIVEL DE ACEITE de inmediato", "Sensor/bulbo de presión", "Bomba de aceite"]),
    ("P0560", "P0563", "Voltaje del sistema", MEDIA, "El voltaje de alimentación de la computadora está fuera de rango.",
     ["Batería y bornes", "Alternador (usa la prueba de batería y carga)", "Tierras del motor"]),
    ("P0600", "P0610", "Computadora del motor", ALTA, "Falla interna o de comunicación de la computadora del motor.",
     ["Voltaje de batería estable", "Tierras y conectores de la ECU", "Diagnóstico profesional"]),
    ("P0620", "P0625", "Circuito del alternador", MEDIA, "Falla en el control del alternador.",
     ["Conector del alternador", "Alternador", "Prueba de batería y carga"]),
    ("P0700", "P0700", "Transmisión", MEDIA, "La computadora de la transmisión registró una falla; léela en 'Módulos'.",
     ["Nivel y estado del aceite de transmisión", "Leer códigos del módulo de transmisión"]),
    ("P0705", "P0799", "Transmisión", MEDIA, "Falla en un sensor o solenoide de la transmisión.",
     ["Nivel y estado del aceite de transmisión", "Conectores de la transmisión", "Diagnóstico en taller de transmisiones"]),
    ("P0A00", "P0AFF", "Sistema híbrido / eléctrico", ALTA, "Falla en el sistema de alto voltaje.",
     ["No manipular cables naranjas", "Diagnóstico en taller especializado"]),
    ("P2096", "P2099", "Ajuste después del catalizador", MEDIA, "La mezcla medida después del catalizador está fuera de rango.",
     ["Fugas en el escape", "Fallas de mezcla (ver ajustes de combustible)", "Sensor de oxígeno trasero"]),
    ("P2100", "P2119", "Control del acelerador electrónico", ALTA,
     "Falla en el cuerpo de aceleración electrónico; el auto puede entrar en modo de emergencia (sin potencia).",
     ["Limpiar cuerpo de aceleración", "Conector del cuerpo de aceleración", "Pedal del acelerador"]),
    ("P2135", "P2138", "Sensores del acelerador / pedal", ALTA,
     "Los dos sensores del acelerador o del pedal no coinciden; puede limitar la potencia.",
     ["Conector del cuerpo de aceleración y del pedal", "Cuerpo de aceleración", "Pedal"]),
    ("P2177", "P2180", "Mezcla pobre fuera de ralentí", MEDIA, "Mezcla pobre a velocidad crucero.",
     ["Sensor MAF sucio", "Presión de combustible", "Fugas de vacío"]),
    ("P2187", "P2190", "Mezcla pobre en ralentí", MEDIA, "Mezcla pobre en ralentí; típico de fugas de vacío.",
     ["Fugas de vacío", "Válvula PCV", "Empaque de admisión"]),
    ("P2195", "P2199", "Sensor de oxígeno (mezcla)", MEDIA, "El sensor de oxígeno indica mezcla pobre/rica fuera de lo normal.",
     ["Fugas de vacío o escape", "Sensor de oxígeno", "Presión de combustible"]),
    ("P2270", "P2273", "Sensor de oxígeno trasero", BAJA, "El sensor de oxígeno trasero se queda fijo en pobre/rico.",
     ["Fugas en el escape", "Sensor de oxígeno trasero"]),
]


def _code_key(code):
    code = code.upper()
    try:
        return (code[0], int(code[1:], 16))
    except ValueError:
        return (code[0], -1)


def explain_dtc(code: str) -> dict:
    code = (code or "").upper().split("-")[0]
    k = _code_key(code)
    for lo, hi, system, sev, text, checks in _RANGES:
        if _code_key(lo)[0] == k[0] and _code_key(lo)[1] <= k[1] <= _code_key(hi)[1]:
            return {"system": system, "severity": sev, "text": text, "checks": list(checks)}
    letter = code[:1]
    if letter == "U":
        return {"system": "Comunicación entre módulos", "severity": MEDIA,
                "text": "Un módulo dejó de comunicarse con otro. A veces aparece tras desconectar la batería o con voltaje bajo.",
                "checks": ["Voltaje de batería", "Fusibles del módulo indicado", "Conectores de la red CAN", "Borrar y ver si regresa"]}
    if letter == "C":
        return {"system": "Chasis (frenos ABS, suspensión, dirección)", "severity": MEDIA,
                "text": "Falla en un sistema del chasis, normalmente ABS/control de estabilidad.",
                "checks": ["Leer el módulo ABS en 'Módulos'", "Sensores de velocidad de rueda", "Nivel de líquido de frenos"]}
    if letter == "B":
        return {"system": "Carrocería (airbag, confort)", "severity": MEDIA,
                "text": "Falla en un sistema de carrocería. Si es del airbag, la bolsa podría no activarse en un choque.",
                "checks": ["Leer el módulo correspondiente en 'Módulos'", "Conectores bajo los asientos (airbag)"]}
    if len(code) == 5 and code[1] in "13":
        return {"system": "Código del fabricante", "severity": MEDIA,
                "text": "Código específico de la marca. Su significado exacto depende del modelo.",
                "checks": ["Buscar el código con marca y modelo (botón 'Buscar en la web' en Códigos)"]}
    return {"system": "Tren motriz", "severity": MEDIA, "text": "Falla registrada en el motor o la transmisión.",
            "checks": ["Buscar el código en la web con marca y modelo"]}


# ---------------------------------------------------------------------- análisis de sesión
def _live_map(session):
    return {d["pid"]: d for d in (session.get("live") or [])}


def analyze_session(session: dict) -> list:
    out = []
    dtcs = session.get("dtcs") or []
    seen = set()
    for d in dtcs:
        code = d["code"].split("-")[0]
        if code in seen:
            continue
        seen.add(code)
        ex = explain_dtc(code)
        sev = ex["severity"]
        if d.get("kind") == "Pendiente" and sev == ALTA:
            sev = MEDIA
        kind = (d.get("kind") or "").lower()
        out.append(Finding(sev, f"{code} — {ex['system']}",
                           f"{ex['text']} ({d.get('description', '')}; código {kind})", ex["checks"], "Códigos de falla"))
    for mod in session.get("modules") or []:
        for d in mod.get("dtcs") or []:
            code = d["code"].split("-")[0]
            if (mod["name"], code) in seen:
                continue
            seen.add((mod["name"], code))
            ex = explain_dtc(code)
            out.append(Finding(ex["severity"], f"{code} en {mod['name']}", f"{ex['text']} ({d.get('description', '')})",
                               ex["checks"], "Módulos"))

    readiness = session.get("readiness") or []
    if readiness:
        mil = any(r["mil"] for r in readiness)
        if mil and not dtcs:
            out.append(Finding(MEDIA, "Luz de check engine encendida sin códigos genéricos",
                               "La computadora pide encender la luz pero no reporta códigos OBD genéricos. Puede haber "
                               "códigos del fabricante en otro módulo.", ["Buscar en 'Módulos' (motor y transmisión)"],
                               "Monitores"))
        incomplete = [name for r in readiness for name, st in r["monitors"] if st == "Incompleto"]
        if incomplete:
            out.append(Finding(BAJA, f"{len(incomplete)} monitor(es) de emisiones sin completar",
                               "Pasa después de borrar códigos o desconectar la batería. El auto puede no pasar la "
                               "verificación hasta que se completen: " + ", ".join(sorted(set(incomplete))) + ".",
                               ["Manejar normal unos días (ciudad y carretera)", "No borrar códigos justo antes de verificar"],
                               "Monitores"))
        elif not mil:
            out.append(Finding(OKS, "Monitores de emisiones completos", "Todos los autodiagnósticos soportados terminaron.",
                               [], "Monitores"))

    v = session.get("voltage")
    if v:
        if v < 12.0:
            out.append(Finding(MEDIA, f"Voltaje bajo en el conector OBD ({v:.1f} V)",
                               "La batería podría estar baja o el alternador no estar cargando.",
                               ["Hacer la prueba de 'Batería y carga'"], "Voltaje"))
        elif v > 15.2:
            out.append(Finding(ALTA, f"Voltaje muy alto ({v:.1f} V)", "Posible sobrecarga del alternador.",
                               ["Regulador del alternador", "Hacer la prueba de 'Batería y carga'"], "Voltaje"))

    fails = [r for r in session.get("mode06") or [] if not r.get("passed")]
    if fails:
        names = sorted({r["mid_name"] for r in fails})
        out.append(Finding(MEDIA, f"{len(fails)} prueba(s) internas fuera de límite (Modo 06)",
                           "La computadora detectó resultados fuera de rango que aún pueden no haber encendido la luz: "
                           + ", ".join(names) + ".", ["Ver detalle en 'Modo 06'"], "Modo 06"))

    live = _live_map(session)
    out += _trim_findings({p: live[p]["avg"] for p in (0x06, 0x07, 0x08, 0x09) if p in live}, "Datos en vivo (promedio)")
    if 0x05 in live and live[0x05]["max"] >= 108:
        out.append(Finding(ALTA, f"Temperatura del motor alta ({live[0x05]['max']:.0f} °C)",
                           "El motor llegó a una temperatura peligrosa.",
                           ["Nivel de refrigerante (con motor frío)", "Ventilador", "Termostato / bomba de agua"], "Datos en vivo"))
    if not out:
        out.append(Finding(OKS, "Sin problemas detectados", "No hay códigos ni lecturas fuera de lo normal en este escaneo.",
                           ["Para revisar más a fondo, haz la 'Prueba de motor' con el motor caliente"], ""))
    return sort_findings(out)


def _trim_findings(avg, source, idle=None, high=None):
    """avg: pid -> promedio de ajuste (%). idle/high: totales por banco en cada condición (prueba guiada)."""
    out = []
    for bank, (st, lt) in ((1, (0x06, 0x07)), (2, (0x08, 0x09))):
        guided = idle is not None and high is not None and bank in idle and bank in high
        if not guided and lt not in avg and st not in avg:
            continue
        total = avg.get(st, 0) + avg.get(lt, 0)
        label = f"banco {bank}"
        if guided:
            ti, th = idle[bank], high[bank]
            if ti > 10 and th < ti - 5:
                out.append(Finding(MEDIA, f"Mezcla pobre en ralentí que mejora al acelerar ({label})",
                                   f"Ajuste total {ti:+.0f} % en ralentí y {th:+.0f} % a 2500 RPM. Este patrón es típico de una "
                                   "FUGA DE VACÍO (entra aire que no pasa por el sensor MAF).",
                                   ["Mangueras de vacío rotas o sueltas", "Empaque del múltiple de admisión", "Válvula PCV",
                                    "Escuchar un silbido con el motor encendido"], source))
                continue
            if ti > 10 and th > 10:
                out.append(Finding(MEDIA, f"Mezcla pobre en todo el rango ({label})",
                                   f"Ajuste total {ti:+.0f} % en ralentí y {th:+.0f} % a 2500 RPM. Suele ser falta de gasolina "
                                   "(bomba, filtro) o un sensor MAF sucio.",
                                   ["Limpiar el sensor MAF", "Presión de combustible / filtro / bomba", "Inyectores"], source))
                continue
            if ti < -10 or th < -10:
                out.append(Finding(MEDIA, f"Mezcla rica ({label})",
                                   f"Ajuste total {ti:+.0f} % en ralentí y {th:+.0f} % a 2500 RPM: la computadora está quitando gasolina.",
                                   ["Inyector goteando", "Presión de combustible alta", "Sensor MAF / temperatura",
                                    "Filtro de aire muy sucio"], source))
                continue
            out.append(Finding(OKS, f"Mezcla aire-gasolina correcta ({label})",
                               f"Ajuste total {ti:+.0f} % en ralentí y {th:+.0f} % a 2500 RPM (normal: entre -10 % y +10 %).",
                               [], source))
            continue
        if total > 10:
            out.append(Finding(MEDIA, f"Mezcla pobre ({label}: {total:+.0f} %)",
                               "La computadora está agregando gasolina extra. Haz la 'Prueba de motor' para saber si es una "
                               "fuga de vacío o falta de combustible.",
                               ["Fugas de vacío", "Sensor MAF sucio", "Presión de combustible"], source))
        elif total < -10:
            out.append(Finding(MEDIA, f"Mezcla rica ({label}: {total:+.0f} %)", "La computadora está quitando gasolina.",
                               ["Inyector goteando", "Presión de combustible alta", "Sensor MAF"], source))
    return out


# ---------------------------------------------------------------------- prueba guiada del motor
ENGINE_TEST_PIDS = [0x0C, 0x05, 0x06, 0x07, 0x08, 0x09, 0x14, 0x15, 0x18, 0x19, 0x42, 0x04, 0x1F]


def _vals(samples, pid):
    return [v for v in samples.get(pid, []) if v is not None]


def _crossings(vals, thr=0.45):
    n = 0
    for a, b in pairwise(vals):
        if (a - thr) * (b - thr) < 0:
            n += 1
    return n


def analyze_engine_test(idle: dict, high: dict) -> list:
    """idle/high: pid -> lista de valores leídos durante cada fase."""
    out = []
    # --- mezcla (ajustes de combustible)
    def bank_totals(s):
        t = {}
        for bank, (st, lt) in ((1, (0x06, 0x07)), (2, (0x08, 0x09))):
            sv, lv = _vals(s, st), _vals(s, lt)
            if sv or lv:
                t[bank] = (mean(sv) if sv else 0) + (mean(lv) if lv else 0)
        return t
    ti, th = bank_totals(idle), bank_totals(high)
    if ti and th:
        out += _trim_findings({}, "Prueba de motor", ti, th)
    elif ti:
        out += _trim_findings({0x07: ti.get(1, 0)}, "Prueba de motor")

    # --- estabilidad del ralentí
    rpm = _vals(idle, 0x0C)
    if len(rpm) >= 5:
        sd = pstdev(rpm)
        if sd > 80:
            out.append(Finding(MEDIA, f"Ralentí inestable (varía ±{sd:.0f} RPM)",
                               "Las RPM suben y bajan en ralentí. Puede ser falla de encendido leve, cuerpo de aceleración sucio "
                               "o fuga de vacío.", ["Bujías y bobinas", "Limpiar cuerpo de aceleración", "Fugas de vacío"],
                               "Prueba de motor"))
        else:
            out.append(Finding(OKS, f"Ralentí estable ({mean(rpm):.0f} RPM, ±{sd:.0f})", "Las RPM se mantienen firmes.", [],
                               "Prueba de motor"))

    # --- temperatura
    ect = _vals(idle, 0x05) + _vals(high, 0x05)
    run = _vals(idle, 0x1F) + _vals(high, 0x1F)
    if ect:
        tmax = max(ect)
        if tmax >= 108:
            out.append(Finding(ALTA, f"Motor sobrecalentado ({tmax:.0f} °C)", "Apaga el motor y deja que se enfríe.",
                               ["Nivel de refrigerante (con motor frío)", "Ventilador", "Termostato / bomba de agua"], "Prueba de motor"))
        elif tmax < 70 and run and max(run) > 900:
            out.append(Finding(MEDIA, f"El motor no se calienta ({tmax:.0f} °C tras {max(run) / 60:.0f} min)",
                               "Debería llegar a 85-100 °C. Lo más común es el termostato atorado abierto.",
                               ["Termostato", "Sensor de temperatura"], "Prueba de motor"))
        elif tmax < 70:
            out.append(Finding(BAJA, f"Motor aún frío ({tmax:.0f} °C)",
                               "Para un resultado confiable repite la prueba con el motor caliente (85-100 °C).", [], "Prueba de motor"))
        else:
            out.append(Finding(OKS, f"Temperatura del motor normal ({tmax:.0f} °C)", "", [], "Prueba de motor"))

    # --- sensores de oxígeno y catalizador (sensores de banda estrecha)
    for bank, up, down in ((1, 0x14, 0x15), (2, 0x18, 0x19)):
        u, d = _vals(high, up), _vals(high, down)
        if len(u) < 8:
            continue
        cu = _crossings(u)
        if max(u) < 0.35:
            out.append(Finding(MEDIA, f"Sensor de oxígeno delantero siempre en pobre (banco {bank})",
                               f"El sensor no pasa de {max(u):.2f} V. Mezcla pobre o sensor dañado.",
                               ["Fugas de vacío o de escape", "Sensor de oxígeno"], "Prueba de motor"))
        elif min(u) > 0.55:
            out.append(Finding(MEDIA, f"Sensor de oxígeno delantero siempre en rico (banco {bank})",
                               f"El sensor no baja de {min(u):.2f} V. Mezcla rica o sensor dañado.",
                               ["Inyectores", "Presión de combustible", "Sensor de oxígeno"], "Prueba de motor"))
        elif cu < 3:
            out.append(Finding(BAJA, f"Sensor de oxígeno delantero lento (banco {bank})",
                               f"Solo cambió {cu} veces durante la prueba; un sensor sano oscila continuamente a 2500 RPM.",
                               ["Sensor de oxígeno envejecido"], "Prueba de motor"))
        else:
            out.append(Finding(OKS, f"Sensor de oxígeno delantero activo (banco {bank})", f"Oscila normalmente ({cu} cambios).",
                               [], "Prueba de motor"))
            if len(d) >= 8:
                cd = _crossings(d)
                if cd >= max(3, 0.7 * cu):
                    out.append(Finding(MEDIA, f"Catalizador posiblemente gastado (banco {bank})",
                                       f"El sensor trasero copia al delantero ({cd} vs {cu} cambios). Un catalizador sano "
                                       "mantiene estable el sensor trasero.",
                                       ["Fugas en el escape", "Catalizador"], "Prueba de motor"))
                else:
                    out.append(Finding(OKS, f"Catalizador trabajando (banco {bank})",
                                       f"El sensor trasero se mantiene estable ({cd} cambios vs {cu} del delantero).", [],
                                       "Prueba de motor"))

    # --- voltaje de carga reportado por la ECU
    volt = _vals(high, 0x42) or _vals(idle, 0x42)
    if volt:
        v = mean(volt)
        if v < 13.0:
            out.append(Finding(MEDIA, f"Voltaje de carga bajo ({v:.1f} V)", "El alternador podría no estar cargando bien.",
                               ["Hacer la prueba de 'Batería y carga'"], "Prueba de motor"))
        elif v > 15.2:
            out.append(Finding(ALTA, f"Voltaje de carga muy alto ({v:.1f} V)", "Posible sobrecarga del alternador.",
                               ["Regulador del alternador"], "Prueba de motor"))
        else:
            out.append(Finding(OKS, f"Voltaje de carga correcto ({v:.1f} V)", "", [], "Prueba de motor"))
    if not out:
        out.append(Finding(BAJA, "Sin datos suficientes", "El vehículo no reportó los sensores necesarios para esta prueba.", [],
                           "Prueba de motor"))
    return sort_findings(out)
