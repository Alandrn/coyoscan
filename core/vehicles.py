"""
Identificación del vehículo a partir del VIN (marca, modelo conocido, año) y "paquetes" de funciones
por marca. Sin Qt.

El paquete indica qué funciones especiales ofrece CoyoScan para ese vehículo y qué lista de módulos
(core.uds.PRESETS) conviene usar al buscar módulos.
"""

from dataclasses import dataclass, field
from datetime import date

# WMI (3 primeros caracteres del VIN) -> (marca, paquete)
_WMI = {
    # Nissan
    "JN1": ("Nissan", "nissan"), "JN8": ("Nissan", "nissan"), "1N4": ("Nissan", "nissan"),
    "1N6": ("Nissan", "nissan"), "3N1": ("Nissan", "nissan"), "3N6": ("Nissan", "nissan"),
    "3N8": ("Nissan", "nissan"), "5N1": ("Nissan", "nissan"), "VSK": ("Nissan", "nissan"),
    "MDH": ("Nissan", "nissan"), "SJN": ("Nissan", "nissan"),
    # Hyundai / Kia
    "KMH": ("Hyundai", "hyundai"), "KM8": ("Hyundai", "hyundai"), "5NP": ("Hyundai", "hyundai"),
    "5NM": ("Hyundai", "hyundai"), "MAL": ("Hyundai", "hyundai"), "TMA": ("Hyundai", "hyundai"),
    "KNA": ("Kia", "hyundai"), "KND": ("Kia", "hyundai"), "KNM": ("Kia", "hyundai"),
    "3KP": ("Kia", "hyundai"), "5XY": ("Kia", "hyundai"), "5XX": ("Kia", "hyundai"),
    # Honda
    "JHM": ("Honda", "honda"), "JHL": ("Honda", "honda"), "1HG": ("Honda", "honda"),
    "2HG": ("Honda", "honda"), "3HG": ("Honda", "honda"), "5FN": ("Honda", "honda"),
    "5J6": ("Honda", "honda"), "93H": ("Honda", "honda"), "MRH": ("Honda", "honda"),
    "LUC": ("Honda", "honda"), "SHH": ("Honda", "honda"), "19X": ("Honda", "honda"),
    # Mitsubishi (incluye Dodge Attitude 2015+, fabricado por Mitsubishi en Tailandia)
    "ML3": ("Mitsubishi", "mitsubishi"), "MMB": ("Mitsubishi", "mitsubishi"), "MMA": ("Mitsubishi", "mitsubishi"),
    "JA3": ("Mitsubishi", "mitsubishi"), "JA4": ("Mitsubishi", "mitsubishi"), "JA7": ("Mitsubishi", "mitsubishi"),
    "4A3": ("Mitsubishi", "mitsubishi"), "4A4": ("Mitsubishi", "mitsubishi"),
    # GM / Chevrolet
    "1G1": ("Chevrolet", "gm"), "1GN": ("Chevrolet", "gm"), "1GC": ("Chevrolet", "gm"),
    "1GB": ("Chevrolet", "gm"), "2G1": ("Chevrolet", "gm"), "3G1": ("Chevrolet", "gm"),
    "3GN": ("Chevrolet", "gm"), "3GC": ("Chevrolet", "gm"), "KL1": ("Chevrolet", "gm"),
    "KL7": ("Chevrolet", "gm"), "KL8": ("Chevrolet", "gm"), "9BG": ("Chevrolet", "gm"),
    "8AG": ("Chevrolet", "gm"), "LSG": ("Chevrolet", "gm"), "1GT": ("GMC", "gm"), "1GK": ("GMC", "gm"),
    "3GT": ("GMC", "gm"), "1G4": ("Buick", "gm"), "1G6": ("Cadillac", "gm"), "1GY": ("Cadillac", "gm"),
    "1G8": ("Saturn", "gm"), "1G2": ("Pontiac", "gm"),
    # Chrysler / Dodge / Jeep / Ram
    "1C3": ("Chrysler", "chrysler"), "1C4": ("Chrysler", "chrysler"), "1C6": ("Ram", "chrysler"),
    "2C3": ("Chrysler", "chrysler"), "2C4": ("Chrysler", "chrysler"), "3C3": ("Chrysler", "chrysler"),
    "3C4": ("Chrysler", "chrysler"), "3C6": ("Ram", "chrysler"), "1B3": ("Dodge", "chrysler"),
    "2B3": ("Dodge", "chrysler"), "1D3": ("Dodge", "chrysler"), "1D4": ("Dodge", "chrysler"),
    "1D7": ("Dodge", "chrysler"), "2D4": ("Dodge", "chrysler"), "2D8": ("Dodge", "chrysler"),
    "3D4": ("Dodge", "chrysler"), "3D7": ("Dodge", "chrysler"), "1J4": ("Jeep", "chrysler"),
    "1J8": ("Jeep", "chrysler"),
    # Fiat
    "ZFA": ("Fiat", "fiat"), "ZFB": ("Fiat", "fiat"), "9BD": ("Fiat", "fiat"),
    # Grupo VW
    "3VW": ("Volkswagen", "vag"), "WVW": ("Volkswagen", "vag"), "WV1": ("Volkswagen", "vag"),
    "WV2": ("Volkswagen", "vag"), "1VW": ("Volkswagen", "vag"), "9BW": ("Volkswagen", "vag"),
    "WAU": ("Audi", "vag"), "WA1": ("Audi", "vag"), "TRU": ("Audi", "vag"), "VSS": ("Seat", "vag"),
    "TMB": ("Skoda", "vag"),
    # Toyota
    "JTD": ("Toyota", "toyota"), "JTE": ("Toyota", "toyota"), "JTN": ("Toyota", "toyota"),
    "JTM": ("Toyota", "toyota"), "JTH": ("Lexus", "toyota"), "4T1": ("Toyota", "toyota"),
    "4T3": ("Toyota", "toyota"), "5TD": ("Toyota", "toyota"), "5TF": ("Toyota", "toyota"),
    "2T1": ("Toyota", "toyota"), "3TM": ("Toyota", "toyota"), "MR0": ("Toyota", "toyota"),
    "MHF": ("Toyota", "toyota"),
    # Ford / Mazda
    "1FA": ("Ford", "ford"), "1FT": ("Ford", "ford"), "1FM": ("Ford", "ford"), "1FD": ("Ford", "ford"),
    "3FA": ("Ford", "ford"), "3FT": ("Ford", "ford"), "3FM": ("Ford", "ford"), "2FM": ("Ford", "ford"),
    "MAJ": ("Ford", "ford"), "9BF": ("Ford", "ford"), "JM1": ("Mazda", "ford"), "JM3": ("Mazda", "ford"),
    "3MZ": ("Mazda", "ford"), "3MV": ("Mazda", "ford"),
}

_YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"  # A=1980/2010 ... 9=2009/2039


@dataclass
class Feature:
    key: str
    title: str
    description: str
    available: bool = False


@dataclass
class Package:
    key: str
    title: str
    modules_preset: str = ""
    notes: str = ""
    features: list = field(default_factory=list)


_SOON = "En una próxima entrega"

PACKAGES = {
    "leaf": Package(
        "leaf", "Nissan Leaf (eléctrico)", "Genérico (OBD 7E0-7E7)",
        "Funciones leídas del controlador de la batería (LBC, 79B/7BB). Encendido en ON o READY.",
        [
            Feature("leaf_battery", "Salud de la batería de alto voltaje",
                    "Estado de salud (SOH), capacidad en Ah, voltaje de cada una de las 96 celdas y temperaturas.", True),
            Feature("modules", "Módulos (ABS, airbag, carrocería)", "Lectura y borrado de códigos por módulo.", True),
        ],
    ),
    "nissan": Package(
        "nissan", "Nissan", "Genérico (OBD 7E0-7E7)",
        "Nissan usa su propio protocolo (Consult) para la mayoría de funciones especiales.",
        [
            Feature("modules", "Módulos (motor, transmisión)", "Lectura de códigos por módulo.", True),
            Feature("nissan_relearn", "Reaprendizaje de ralentí y cuerpo de aceleración",
                    "Procedimiento guiado (muy común tras limpiar el cuerpo de aceleración). " + _SOON + "."),
        ],
    ),
    "hyundai": Package(
        "hyundai", "Hyundai / Kia", "Hyundai / Kia",
        "Módulos accesibles por UDS en el conector OBD.",
        [
            Feature("modules", "Módulos (ABS, airbag, dirección, carrocería, tablero)", "Lectura y borrado de códigos.", True),
            Feature("actuators", "Pruebas de actuadores", "Activar ventilador, luces, seguros, etc., con candados de seguridad. " + _SOON + "."),
            Feature("tpms", "Sensores de presión de llantas", "Solo si el vehículo los trae. " + _SOON + "."),
        ],
    ),
    "honda": Package(
        "honda", "Honda", "Genérico (OBD 7E0-7E7)", "",
        [
            Feature("modules", "Módulos (motor, transmisión)", "Lectura de códigos por módulo.", True),
            Feature("honda_idle", "Reaprendizaje de ralentí", "Procedimiento guiado. " + _SOON + "."),
        ],
    ),
    "mitsubishi": Package(
        "mitsubishi", "Mitsubishi (incluye Dodge Attitude 2015+)", "Genérico (OBD 7E0-7E7)",
        "El Dodge Attitude 2015 en adelante es un Mitsubishi Mirage G4.",
        [Feature("modules", "Módulos (motor, CVT)", "Lectura de códigos por módulo.", True)],
    ),
    "gm": Package(
        "gm", "Chevrolet / GM", "GM (Chevrolet / GMC / Buick)",
        "Los GM anteriores a ~2008 usan J1850 VPW: solo diagnóstico del motor.",
        [
            Feature("modules", "Módulos (ABS, airbag, carrocería) — solo CAN", "Lectura y borrado de códigos.", True),
            Feature("actuators", "Pruebas de actuadores", _SOON + "."),
        ],
    ),
    "chrysler": Package(
        "chrysler", "Chrysler / Dodge / Fiat (Mopar)", "Genérico (OBD 7E0-7E7)",
        "Los modelos anteriores a ~2008 usan J1850: solo diagnóstico del motor.",
        [Feature("modules", "Módulos — solo vehículos CAN", "Lectura de códigos por módulo.", True)],
    ),
    "fiat": Package(
        "fiat", "Fiat", "Genérico (OBD 7E0-7E7)",
        "Algunos módulos de carrocería del Fiat 500 van en una red interna no accesible con un ELM327.",
        [Feature("modules", "Módulos (motor, ABS, airbag)", "Lectura de códigos por módulo.", True)],
    ),
    "vag": Package(
        "vag", "Volkswagen / Audi / Seat / Skoda", "VW / Audi / Seat / Skoda (UDS)",
        "En modelos ~2008-2014 (p. ej. Jetta MK6) varios módulos usan TP2.0, que el ELM327 no maneja bien.",
        [
            Feature("modules", "Módulos con UDS", "Lectura y borrado de códigos.", True),
            Feature("vag_service", "Reinicio de servicio de aceite", _SOON + "."),
        ],
    ),
    "toyota": Package(
        "toyota", "Toyota / Lexus", "Toyota / Lexus", "",
        [Feature("modules", "Módulos", "Lectura y borrado de códigos.", True)],
    ),
    "ford": Package(
        "ford", "Ford / Mazda", "Ford / Mazda / Lincoln", "",
        [Feature("modules", "Módulos", "Lectura y borrado de códigos.", True)],
    ),
    "generic": Package(
        "generic", "Genérico OBD-II", "Genérico (OBD 7E0-7E7)",
        "Sin funciones especiales para esta marca todavía. Todo el diagnóstico OBD-II funciona normal.",
        [Feature("modules", "Módulos", "Búsqueda de módulos con barrido completo.", True)],
    ),
}

# Opciones para elegir el vehículo a mano (cuando no hay VIN, p. ej. autos 1996-2004)
MANUAL_CHOICES = [
    ("leaf", "Nissan Leaf 2011-2017"),
    ("nissan", "Nissan (gasolina)"),
    ("hyundai", "Hyundai / Kia"),
    ("honda", "Honda"),
    ("mitsubishi", "Mitsubishi / Dodge Attitude 2015+"),
    ("gm", "Chevrolet / GM"),
    ("chrysler", "Chrysler / Dodge / Jeep"),
    ("fiat", "Fiat"),
    ("vag", "Volkswagen / Audi / Seat"),
    ("toyota", "Toyota / Lexus"),
    ("ford", "Ford / Mazda"),
    ("generic", "Otro / genérico"),
]


@dataclass
class VehicleId:
    vin: str = ""
    make: str = ""
    model: str = ""
    year: int = None
    package: str = "generic"
    ev: bool = False
    # Datos del motor (NHTSA o captura manual); None/"" si no se conocen
    displacement_l: float | None = None
    cylinders: int | None = None
    engine: str = ""
    fuel: str = ""
    trim: str = ""
    body: str = ""
    source: str = "offline"            # offline (tabla WMI) | nhtsa | manual
    check_ok: bool | None = None       # dígito verificador; None si no aplica

    @property
    def label(self):
        parts = [p for p in (self.make, self.model, str(self.year) if self.year else "") if p]
        return " ".join(parts) or "Vehículo no identificado"

    @property
    def engine_text(self):
        """'1.6 L · 4 cil. · Gasolina · HR16DE' con lo que se sepa."""
        parts = []
        if self.displacement_l:
            parts.append(f"{self.displacement_l:.1f} L")
        if self.cylinders:
            parts.append(f"{self.cylinders} cil.")
        if self.fuel:
            parts.append(self.fuel)
        if self.engine:
            parts.append(self.engine)
        return " · ".join(parts)

    def to_session(self) -> dict:
        """Datos que se guardan en la sesión (y que puede usar la IA: sin VIN)."""
        return {
            "make": self.make, "model": self.model, "year": self.year, "package": self.package,
            "displacement_l": self.displacement_l, "cylinders": self.cylinders, "engine": self.engine,
            "fuel": self.fuel, "trim": self.trim, "source": self.source,
        }


# Campos que se pueden corregir a mano (y que vienen de la NHTSA)
EDITABLE_FIELDS = ("make", "model", "year", "displacement_l", "cylinders", "engine", "fuel", "trim")


def merge_vehicle(base: VehicleId, decoded: dict | None = None, manual: dict | None = None) -> VehicleId:
    """Combina el respaldo offline (base) con la NHTSA (decoded) y la captura manual (manual, gana siempre).

    Si la marca cambia y el paquete era genérico, se elige el paquete por la marca. Leaf conserva su paquete.
    """
    vid = VehicleId(**{k: getattr(base, k) for k in base.__dataclass_fields__})
    if decoded and decoded.get("ok"):
        for k in EDITABLE_FIELDS:
            v = decoded.get(k)
            if v not in (None, ""):
                # El modelo offline del Leaf/Attitude es más útil para elegir funciones: solo se completa si falta
                if k == "model" and vid.model and vid.package == "leaf":
                    continue
                setattr(vid, k, v)
        vid.body = decoded.get("body") or vid.body
        vid.source = "nhtsa"
        if decoded.get("fuel") == "Eléctrico":
            vid.ev = True
    if manual:
        for k in EDITABLE_FIELDS:
            v = manual.get(k)
            if v not in (None, ""):
                setattr(vid, k, v)
        vid.source = "manual"
        if manual.get("make") and vid.package != "leaf":
            vid.package = package_for_make(manual["make"])
    if vid.package == "generic" and vid.make:
        vid.package = package_for_make(vid.make)
    return vid


def valid_vin(vin: str) -> bool:
    vin = (vin or "").strip().upper()
    return len(vin) == 17 and vin.isalnum() and not any(c in vin for c in "IOQ")


# Dígito verificador (posición 9), norma 49 CFR 565 / ISO 3779
_TRANSLIT = {
    **{str(d): d for d in range(10)},
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


def vin_check_digit(vin: str) -> str | None:
    """Dígito verificador que le corresponde al VIN ('0'-'9' o 'X'). None si el VIN no es válido."""
    vin = (vin or "").strip().upper()
    if not valid_vin(vin):
        return None
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS, strict=True))
    r = total % 11
    return "X" if r == 10 else str(r)


def check_digit_ok(vin: str) -> bool | None:
    """True/False si el dígito verificador coincide. None si no aplica (VIN inválido).

    Es obligatorio en vehículos para Norteamérica (VIN que empieza con 1-5). En otros mercados muchos
    fabricantes lo calculan igual, pero no todos: ahí un 'no coincide' es solo un aviso.
    """
    d = vin_check_digit(vin)
    if d is None:
        return None
    return vin.strip().upper()[8] == d


def with_check_digit(vin: str) -> str:
    """Devuelve el VIN con el dígito verificador corregido (para VIN de ejemplo del simulador y pruebas)."""
    vin = (vin or "").strip().upper()
    if len(vin) != 17:
        return vin
    tmp = vin[:8] + "0" + vin[9:]
    d = vin_check_digit(tmp)
    return vin[:8] + d + vin[9:] if d else vin


# Marca (texto de NHTSA o capturado) -> paquete de funciones
_MAKE_PACKAGES = {
    "NISSAN": "nissan", "INFINITI": "nissan", "HYUNDAI": "hyundai", "KIA": "hyundai", "GENESIS": "hyundai",
    "HONDA": "honda", "ACURA": "honda", "MITSUBISHI": "mitsubishi", "CHEVROLET": "gm", "GMC": "gm",
    "BUICK": "gm", "CADILLAC": "gm", "PONTIAC": "gm", "SATURN": "gm", "CHRYSLER": "chrysler", "DODGE": "chrysler",
    "JEEP": "chrysler", "RAM": "chrysler", "FIAT": "fiat", "VOLKSWAGEN": "vag", "AUDI": "vag", "SEAT": "vag",
    "SKODA": "vag", "TOYOTA": "toyota", "LEXUS": "toyota", "SCION": "toyota", "FORD": "ford", "MAZDA": "ford",
    "LINCOLN": "ford", "MERCURY": "ford",
}


def package_for_make(make: str) -> str:
    return _MAKE_PACKAGES.get((make or "").strip().upper(), "generic")


def model_year(vin: str, today: date | None = None):
    """Año modelo (carácter 10). Resuelve el ciclo de 30 años eligiendo el año más reciente posible."""
    if not valid_vin(vin):
        return None
    code = vin[9].upper()
    if code not in _YEAR_CODES:
        return None
    base = 1980 + _YEAR_CODES.index(code)
    limit = (today or date.today()).year + 1
    candidates = [y for y in (base, base + 30) if y <= limit]
    if not candidates:
        return None
    # En VIN norteamericanos (1-5) la posición 7 numérica indica el ciclo 1980-2009
    if vin[0] in "12345" and vin[6].isdigit():
        return min(candidates)
    return max(candidates)


def identify(vin: str, today: date | None = None) -> VehicleId:
    vin = (vin or "").strip().upper()
    vid = VehicleId(vin=vin)
    if not valid_vin(vin):
        return vid
    vid.check_ok = check_digit_ok(vin)
    make, pkg = _WMI.get(vin[:3], ("", "generic"))
    vid.make, vid.package = make, pkg
    vid.year = model_year(vin, today)
    vds = vin[3:8]
    if pkg == "nissan" and vds[:3] in ("AZ0", "AZ1"):
        vid.model, vid.package, vid.ev = "Leaf", "leaf" if vds[:3] == "AZ0" else "nissan", True
        if vds[:3] == "AZ1":
            vid.model = "Leaf (2018+)"
    elif vin[:3] == "3C3" and vds[:3] == "CFF":
        vid.make, vid.model, vid.package = "Fiat", "500", "fiat"
    elif vin[:3] == "ML3" and make == "Mitsubishi":
        vid.model = "Mirage / Dodge Attitude"
    return vid
