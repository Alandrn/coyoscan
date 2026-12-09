"""
Consultas gratuitas a la NHTSA (EE. UU.), sin clave de API. Sin Qt.

- decode_vin(vin): API vPIC DecodeVinValues → marca, modelo, año, cilindrada, cilindros, motor, combustible.
- recalls(make, model, year): API de recalls (llamados a revisión) por vehículo.

Las funciones de red bloquean (hasta TIMEOUT s): llamarlas SOLO desde el hilo de red (ui/networker.py), nunca
desde el hilo del ELM327 ni el de la interfaz. Las funciones parse_* no usan red y se prueban con respuestas
grabadas. La NHTSA cubre muy bien autos vendidos en EE. UU.; para modelos solo de México/Latinoamérica la
respuesta puede venir incompleta y se usa el respaldo offline de core/vehicles.py.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)

TIMEOUT = 10
USER_AGENT = "CoyoScan/2.0 (diagnostico OBD-II)"
VPIC_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}?format=json{year}"
RECALLS_URL = "https://api.nhtsa.gov/recalls/recallsByVehicle?make={make}&model={model}&modelYear={year}"


class NhtsaError(Exception):
    """Error de red o de respuesta de la NHTSA, con mensaje en español para mostrar al usuario."""


FUEL_ES = {
    "gasoline": "Gasolina",
    "diesel": "Diésel",
    "electric": "Eléctrico",
    "flexible fuel vehicle (ffv)": "Flex (gasolina/etanol)",
    "ethanol (e85)": "Etanol (E85)",
    "compressed natural gas (cng)": "Gas natural (GNC)",
    "liquefied petroleum gas (propane or lpg)": "Gas LP",
    "hydrogen": "Hidrógeno",
}

BODY_ES = {
    "sedan/saloon": "Sedán",
    "hatchback/liftback/notchback": "Hatchback",
    "sport utility vehicle (suv)/multi-purpose vehicle (mpv)": "SUV",
    "pickup": "Pickup",
    "minivan": "Minivan",
    "coupe": "Coupé",
    "convertible/cabriolet": "Convertible",
    "wagon": "Vagoneta",
    "crossover utility vehicle (cuv)": "Crossover",
    "van": "Van",
}


def _get_json(url: str):
    if not url.startswith("https://"):
        raise NhtsaError("Dirección no permitida.")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # nosec B310 (solo https fijo de la NHTSA)
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        log.warning("NHTSA respondió %s para %s", exc.code, url)
        raise NhtsaError(f"El servicio de la NHTSA respondió con error {exc.code}. Intenta más tarde.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.info("Sin conexión con la NHTSA: %s", exc)
        raise NhtsaError("Sin conexión a internet (o la NHTSA no responde).") from exc
    except ValueError as exc:
        raise NhtsaError("La NHTSA envió una respuesta que no se pudo leer.") from exc


def _num(text, cast=float):
    try:
        return cast(float(str(text).strip()))
    except (TypeError, ValueError):
        return None


def _clean(text) -> str:
    t = str(text or "").strip()
    return "" if t.lower() in ("", "null", "not applicable", "n/a") else t


def _title(text: str) -> str:
    """'NISSAN' -> 'Nissan', respetando siglas cortas como 'GMC' o 'BMW'."""
    t = _clean(text)
    return t.upper() if len(t) <= 3 else t.title()


def parse_vpic(data: dict) -> dict:
    """Convierte la respuesta de DecodeVinValues en un diccionario en español. Campos vacíos si no vienen."""
    results = (data or {}).get("Results") or [{}]
    r = results[0] if results else {}
    make = _title(r.get("Make"))
    fuel_raw = _clean(r.get("FuelTypePrimary"))
    body_raw = _clean(r.get("BodyClass"))
    engine_parts = [_clean(r.get("EngineModel")), _clean(r.get("EngineConfiguration"))]
    out = {
        "make": make,
        "model": _clean(r.get("Model")),
        "year": _num(r.get("ModelYear"), int),
        "trim": _clean(r.get("Trim")),
        "displacement_l": _num(r.get("DisplacementL")),
        "cylinders": _num(r.get("EngineCylinders"), int),
        "engine": " ".join(p for p in engine_parts if p),
        "fuel": FUEL_ES.get(fuel_raw.lower(), fuel_raw),
        "body": BODY_ES.get(body_raw.lower(), body_raw),
        "plant_country": _clean(r.get("PlantCountry")).title(),
        "error_code": _clean(r.get("ErrorCode")),
        "error_text": _clean(r.get("ErrorText")),
    }
    if out["displacement_l"] is not None:
        out["displacement_l"] = round(out["displacement_l"], 1)
    out["ok"] = bool(make)
    return out


def parse_recalls(data: dict) -> list:
    """Lista de recalls: campaña, fecha, componente, resumen, consecuencia y remedio (texto original en inglés)."""
    out = []
    for r in (data or {}).get("results") or []:
        out.append({
            "campaign": _clean(r.get("NHTSACampaignNumber")),
            "date": _clean(r.get("ReportReceivedDate")),
            "component": _clean(r.get("Component")),
            "summary": _clean(r.get("Summary")),
            "consequence": _clean(r.get("Consequence")),
            "remedy": _clean(r.get("Remedy")),
        })
    out.sort(key=lambda x: _date_key(x["date"]), reverse=True)    # más reciente primero
    return out


def _date_key(text: str):
    """'MM/DD/YYYY' (formato de la NHTSA) -> (YYYY, MM, DD) para ordenar; (0, 0, 0) si no se entiende."""
    try:
        m, d, y = (int(p) for p in text.split("/"))
        return (y, m, d)
    except ValueError:
        return (0, 0, 0)


def decode_vin(vin: str, model_year: int | None = None) -> dict:
    vin = (vin or "").strip().upper()
    year = f"&modelyear={int(model_year)}" if model_year else ""
    data = _get_json(VPIC_URL.format(vin=urllib.parse.quote(vin), year=year))
    return parse_vpic(data)


def recalls(make: str, model: str, year: int) -> list:
    if not (make and model and year):
        raise NhtsaError("Para buscar recalls se necesitan marca, modelo y año.")
    url = RECALLS_URL.format(make=urllib.parse.quote(make), model=urllib.parse.quote(model), year=int(year))
    return parse_recalls(_get_json(url))
