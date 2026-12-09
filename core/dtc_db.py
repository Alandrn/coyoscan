"""
Base de datos de códigos de falla genéricos (SAE J2012 / ISO 15031-6) en español.

Los códigos con segundo dígito 1 (P1xxx, B1xxx, C1xxx, U1xxx) y la mayoría de P3xxx,
B2xxx, C2xxx, U2xxx son específicos del fabricante. Para agregar descripciones de una
marca crea el archivo `dtc_extra.csv` junto a main.py con el formato:  CODIGO;Descripción
"""

DTC_DB = {}


def _set(code, text):
    DTC_DB[code] = text


SENSORS_O2 = [
    (130, "Banco 1 Sensor 1"),
    (136, "Banco 1 Sensor 2"),
    (142, "Banco 1 Sensor 3"),
    (150, "Banco 2 Sensor 1"),
    (156, "Banco 2 Sensor 2"),
    (162, "Banco 2 Sensor 3"),
]
O2_SUFFIX = [
    "Sensor O2 - mal funcionamiento del circuito",
    "Sensor O2 - voltaje bajo en el circuito",
    "Sensor O2 - voltaje alto en el circuito",
    "Sensor O2 - respuesta lenta del circuito",
    "Sensor O2 - no se detecta actividad",
    "Sensor O2 - circuito del calentador",
]


def _build():
    # ---------------- Árbol de levas / sincronización
    for bank, base in ((1, 0x10), (2, 0x20)):
        _set(f"P00{base:02X}", f"Actuador posición árbol de levas \"A\" - circuito (Banco {bank})")
        _set(f"P00{base + 1:02X}", f"Árbol de levas \"A\" - sincronización demasiado avanzada o rendimiento (Banco {bank})")
        _set(f"P00{base + 2:02X}", f"Árbol de levas \"A\" - sincronización demasiado retardada (Banco {bank})")
        _set(f"P00{base + 3:02X}", f"Actuador posición árbol de levas \"B\" - circuito (Banco {bank})")
        _set(f"P00{base + 4:02X}", f"Árbol de levas \"B\" - sincronización demasiado avanzada o rendimiento (Banco {bank})")
        _set(f"P00{base + 5:02X}", f"Árbol de levas \"B\" - sincronización demasiado retardada (Banco {bank})")
    _set("P0016", "Correlación posición cigüeñal / árbol de levas (Banco 1 Sensor A)")
    _set("P0017", "Correlación posición cigüeñal / árbol de levas (Banco 1 Sensor B)")
    _set("P0018", "Correlación posición cigüeñal / árbol de levas (Banco 2 Sensor A)")
    _set("P0019", "Correlación posición cigüeñal / árbol de levas (Banco 2 Sensor B)")

    # ---------------- Calentadores O2
    heaters = [("P0030", "Banco 1 Sensor 1"), ("P0036", "Banco 1 Sensor 2"), ("P0050", "Banco 2 Sensor 1"), ("P0056", "Banco 2 Sensor 2")]
    for code, loc in heaters:
        n = int(code[1:])
        _set(f"P{n:04d}", f"Circuito de control del calentador del sensor O2 ({loc})")
        _set(f"P{n + 1:04d}", f"Calentador sensor O2 - circuito bajo ({loc})")
        _set(f"P{n + 2:04d}", f"Calentador sensor O2 - circuito alto ({loc})")

    _set("P0068", "Correlación MAP/MAF - posición del acelerador")
    _set("P0069", "Correlación presión absoluta del múltiple - presión barométrica")
    _set("P0087", "Presión del riel/sistema de combustible demasiado baja")
    _set("P0088", "Presión del riel/sistema de combustible demasiado alta")
    _set("P0089", "Rendimiento del regulador de presión de combustible")
    _set("P0090", "Circuito de control del regulador de presión de combustible")

    # ---------------- Sensores de admisión
    families = [
        (0x100, "Sensor de flujo de aire (MAF) \"A\""),
        (0x105, "Sensor de presión absoluta del múltiple (MAP) / barométrica"),
        (0x110, "Sensor de temperatura del aire de admisión (IAT)"),
        (0x115, "Sensor de temperatura del refrigerante (ECT)"),
        (0x120, "Sensor de posición del acelerador / pedal \"A\" (TPS)"),
    ]
    suffix5 = ["circuito", "rango / rendimiento del circuito", "entrada baja del circuito", "entrada alta del circuito", "circuito intermitente"]
    for base, name in families:
        for i, s in enumerate(suffix5):
            _set(f"P{base + i:04X}", f"{name} - {s}")
    _set("P0125", "Temperatura del refrigerante insuficiente para control de combustible en lazo cerrado")
    _set("P0126", "Temperatura del refrigerante insuficiente para operación estable")
    _set("P0128", "Termostato del refrigerante (temperatura por debajo de la de regulación)")

    # ---------------- Sensores O2
    for start, loc in SENSORS_O2:
        for i, s in enumerate(O2_SUFFIX):
            _set(f"P{start + i:04d}", f"{s} ({loc})")

    _set("P0170", "Ajuste de combustible - mal funcionamiento (Banco 1)")
    _set("P0171", "Sistema demasiado pobre (Banco 1)")
    _set("P0172", "Sistema demasiado rico (Banco 1)")
    _set("P0173", "Ajuste de combustible - mal funcionamiento (Banco 2)")
    _set("P0174", "Sistema demasiado pobre (Banco 2)")
    _set("P0175", "Sistema demasiado rico (Banco 2)")
    _set("P0176", "Sensor de composición del combustible - circuito")
    _set("P0180", "Sensor de temperatura del combustible \"A\" - circuito")
    _set("P0181", "Sensor de temperatura del combustible \"A\" - rango/rendimiento")
    _set("P0182", "Sensor de temperatura del combustible \"A\" - entrada baja")
    _set("P0183", "Sensor de temperatura del combustible \"A\" - entrada alta")
    _set("P0190", "Sensor de presión del riel de combustible - circuito")
    _set("P0191", "Sensor de presión del riel de combustible - rango/rendimiento")
    _set("P0192", "Sensor de presión del riel de combustible - entrada baja")
    _set("P0193", "Sensor de presión del riel de combustible - entrada alta")
    _set("P0194", "Sensor de presión del riel de combustible - intermitente")
    _set("P0196", "Sensor de temperatura del aceite del motor - rango/rendimiento")
    _set("P0197", "Sensor de temperatura del aceite del motor - entrada baja")
    _set("P0198", "Sensor de temperatura del aceite del motor - entrada alta")

    # ---------------- Inyectores
    _set("P0200", "Circuito de inyectores - mal funcionamiento")
    for cyl in range(1, 13):
        _set(f"P{200 + cyl:04d}", f"Circuito del inyector - cilindro {cyl}")
    _set("P0217", "Condición de sobretemperatura del motor")
    _set("P0218", "Condición de sobretemperatura de la transmisión")
    _set("P0219", "Condición de sobrevelocidad del motor")
    for i, s in enumerate(suffix5):
        _set(f"P{0x220 + i:04X}", f"Sensor de posición del acelerador / pedal \"B\" - {s}")
    _set("P0225", "Sensor de posición del acelerador / pedal \"C\" - circuito")
    _set("P0230", "Circuito primario de la bomba de combustible")
    _set("P0234", "Turbo / supercargador - condición de sobrealimentación (overboost)")
    _set("P0235", "Sensor de presión de sobrealimentación \"A\" - circuito")
    _set("P0236", "Sensor de presión de sobrealimentación \"A\" - rango/rendimiento")
    _set("P0237", "Sensor de presión de sobrealimentación \"A\" - bajo")
    _set("P0238", "Sensor de presión de sobrealimentación \"A\" - alto")
    _set("P0243", "Solenoide de la válvula de descarga (wastegate) \"A\" del turbo")
    _set("P0261", "Inyector cilindro 1 - circuito bajo")
    _set("P0262", "Inyector cilindro 1 - circuito alto")
    _set("P0299", "Turbo / supercargador - baja presión de sobrealimentación (underboost)")

    # ---------------- Fallas de encendido
    _set("P0300", "Falla de encendido aleatoria / múltiples cilindros detectada")
    for cyl in range(1, 13):
        _set(f"P{300 + cyl:04d}", f"Falla de encendido detectada - cilindro {cyl}")
    _set("P0313", "Falla de encendido detectada con bajo nivel de combustible")
    _set("P0314", "Falla de encendido en un solo cilindro (cilindro no especificado)")
    _set("P0315", "Variación del sistema de posición del cigüeñal no aprendida")
    _set("P0316", "Falla de encendido detectada en el arranque (primeras 1000 revoluciones)")
    _set("P0320", "Sensor de posición del cigüeñal / velocidad del motor - circuito de entrada")
    _set("P0321", "Sensor de posición del cigüeñal / velocidad - rango/rendimiento")
    _set("P0322", "Sensor de posición del cigüeñal / velocidad - sin señal")
    _set("P0325", "Sensor de detonación 1 - circuito (Banco 1 o sensor único)")
    _set("P0326", "Sensor de detonación 1 - rango/rendimiento (Banco 1)")
    _set("P0327", "Sensor de detonación 1 - entrada baja (Banco 1)")
    _set("P0328", "Sensor de detonación 1 - entrada alta (Banco 1)")
    _set("P0330", "Sensor de detonación 2 - circuito (Banco 2)")
    _set("P0331", "Sensor de detonación 2 - rango/rendimiento (Banco 2)")
    _set("P0332", "Sensor de detonación 2 - entrada baja (Banco 2)")
    _set("P0333", "Sensor de detonación 2 - entrada alta (Banco 2)")
    _set("P0335", "Sensor de posición del cigüeñal \"A\" - circuito")
    _set("P0336", "Sensor de posición del cigüeñal \"A\" - rango/rendimiento")
    _set("P0337", "Sensor de posición del cigüeñal \"A\" - entrada baja")
    _set("P0338", "Sensor de posición del cigüeñal \"A\" - entrada alta")
    _set("P0339", "Sensor de posición del cigüeñal \"A\" - intermitente")
    _set("P0340", "Sensor de posición del árbol de levas \"A\" - circuito (Banco 1 o sensor único)")
    _set("P0341", "Sensor de posición del árbol de levas \"A\" - rango/rendimiento (Banco 1)")
    _set("P0342", "Sensor de posición del árbol de levas \"A\" - entrada baja (Banco 1)")
    _set("P0343", "Sensor de posición del árbol de levas \"A\" - entrada alta (Banco 1)")
    _set("P0344", "Sensor de posición del árbol de levas \"A\" - intermitente (Banco 1)")
    _set("P0345", "Sensor de posición del árbol de levas \"A\" - circuito (Banco 2)")
    _set("P0346", "Sensor de posición del árbol de levas \"A\" - rango/rendimiento (Banco 2)")
    _set("P0350", "Bobina de encendido - circuito primario/secundario")
    for coil in range(1, 13):
        _set(f"P{350 + coil:04d}", f"Bobina de encendido {chr(64 + coil)} (cilindro {coil}) - circuito primario/secundario")
    _set("P0365", "Sensor de posición del árbol de levas \"B\" - circuito (Banco 1)")
    _set("P0366", "Sensor de posición del árbol de levas \"B\" - rango/rendimiento (Banco 1)")
    _set("P0367", "Sensor de posición del árbol de levas \"B\" - entrada baja (Banco 1)")
    _set("P0368", "Sensor de posición del árbol de levas \"B\" - entrada alta (Banco 1)")
    _set("P0390", "Sensor de posición del árbol de levas \"B\" - circuito (Banco 2)")

    # ---------------- Emisiones auxiliares
    _set("P0400", "Flujo de recirculación de gases de escape (EGR) - mal funcionamiento")
    _set("P0401", "Flujo EGR insuficiente detectado")
    _set("P0402", "Flujo EGR excesivo detectado")
    _set("P0403", "Circuito de control EGR")
    _set("P0404", "Circuito de control EGR - rango/rendimiento")
    _set("P0405", "Sensor de posición EGR \"A\" - circuito bajo")
    _set("P0406", "Sensor de posición EGR \"A\" - circuito alto")
    _set("P0410", "Sistema de inyección de aire secundario")
    _set("P0411", "Sistema de aire secundario - flujo incorrecto detectado")
    _set("P0420", "Eficiencia del sistema catalizador por debajo del umbral (Banco 1)")
    _set("P0421", "Eficiencia del catalizador de calentamiento por debajo del umbral (Banco 1)")
    _set("P0430", "Eficiencia del sistema catalizador por debajo del umbral (Banco 2)")
    _set("P0431", "Eficiencia del catalizador de calentamiento por debajo del umbral (Banco 2)")
    _set("P0440", "Sistema de control de emisiones evaporativas (EVAP)")
    _set("P0441", "Sistema EVAP - flujo de purga incorrecto")
    _set("P0442", "Sistema EVAP - fuga pequeña detectada")
    _set("P0443", "Válvula de control de purga EVAP - circuito")
    _set("P0444", "Válvula de control de purga EVAP - circuito abierto")
    _set("P0445", "Válvula de control de purga EVAP - circuito en corto")
    _set("P0446", "Control de ventilación EVAP - circuito")
    _set("P0447", "Control de ventilación EVAP - circuito abierto")
    _set("P0448", "Control de ventilación EVAP - circuito en corto")
    _set("P0449", "Válvula/solenoide de ventilación EVAP - circuito")
    _set("P0450", "Sensor de presión EVAP - circuito")
    _set("P0451", "Sensor de presión EVAP - rango/rendimiento")
    _set("P0452", "Sensor de presión EVAP - entrada baja")
    _set("P0453", "Sensor de presión EVAP - entrada alta")
    _set("P0454", "Sensor de presión EVAP - intermitente")
    _set("P0455", "Sistema EVAP - fuga grande detectada (sin flujo de purga)")
    _set("P0456", "Sistema EVAP - fuga muy pequeña detectada")
    _set("P0457", "Sistema EVAP - fuga detectada (tapón de combustible flojo o ausente)")
    _set("P0460", "Sensor de nivel de combustible \"A\" - circuito")
    _set("P0461", "Sensor de nivel de combustible \"A\" - rango/rendimiento")
    _set("P0462", "Sensor de nivel de combustible \"A\" - entrada baja")
    _set("P0463", "Sensor de nivel de combustible \"A\" - entrada alta")
    _set("P0480", "Ventilador de enfriamiento 1 - circuito de control")
    _set("P0481", "Ventilador de enfriamiento 2 - circuito de control")
    _set("P0496", "Sistema EVAP - flujo de purga alto")
    _set("P0497", "Sistema EVAP - flujo de purga bajo")

    # ---------------- Velocidad / ralentí
    _set("P0500", "Sensor de velocidad del vehículo \"A\"")
    _set("P0501", "Sensor de velocidad del vehículo \"A\" - rango/rendimiento")
    _set("P0502", "Sensor de velocidad del vehículo \"A\" - entrada baja")
    _set("P0503", "Sensor de velocidad del vehículo \"A\" - intermitente/errático/alto")
    _set("P0505", "Sistema de control de ralentí (IAC)")
    _set("P0506", "Sistema de control de ralentí - RPM menores a lo esperado")
    _set("P0507", "Sistema de control de ralentí - RPM mayores a lo esperado")
    _set("P0520", "Sensor/interruptor de presión de aceite - circuito")
    _set("P0521", "Sensor/interruptor de presión de aceite - rango/rendimiento")
    _set("P0522", "Sensor/interruptor de presión de aceite - voltaje bajo")
    _set("P0523", "Sensor/interruptor de presión de aceite - voltaje alto")
    _set("P0530", "Sensor de presión del refrigerante A/C \"A\" - circuito")
    _set("P0532", "Sensor de presión del refrigerante A/C \"A\" - entrada baja")
    _set("P0533", "Sensor de presión del refrigerante A/C \"A\" - entrada alta")
    _set("P0550", "Sensor de presión de la dirección hidráulica - circuito")
    _set("P0560", "Voltaje del sistema")
    _set("P0561", "Voltaje del sistema inestable")
    _set("P0562", "Voltaje del sistema bajo")
    _set("P0563", "Voltaje del sistema alto")
    _set("P0571", "Interruptor de freno \"A\" - circuito")

    # ---------------- Computadora
    _set("P0600", "Enlace de comunicación serial")
    _set("P0601", "Módulo de control interno - error de suma de verificación de memoria")
    _set("P0602", "Módulo de control - error de programación")
    _set("P0603", "Módulo de control interno - error de memoria KAM")
    _set("P0604", "Módulo de control interno - error de memoria RAM")
    _set("P0605", "Módulo de control interno - error de memoria ROM")
    _set("P0606", "Procesador del módulo de control")
    _set("P0607", "Rendimiento del módulo de control")
    _set("P0615", "Relé del motor de arranque - circuito")
    _set("P0620", "Generador (alternador) - circuito de control")
    _set("P0625", "Terminal de campo del generador - circuito bajo")
    _set("P0626", "Terminal de campo del generador - circuito alto")
    _set("P0627", "Bomba de combustible \"A\" - circuito de control abierto")
    _set("P0641", "Voltaje de referencia del sensor \"A\" - circuito abierto")
    _set("P0651", "Voltaje de referencia del sensor \"B\" - circuito abierto")
    _set("P0685", "Relé de alimentación del ECM/PCM - circuito de control abierto")

    # ---------------- Transmisión
    _set("P0700", "Sistema de control de la transmisión (solicitud de MIL) - revisar TCM")
    _set("P0705", "Sensor de rango de la transmisión \"A\" - circuito (entrada PRNDL)")
    _set("P0706", "Sensor de rango de la transmisión \"A\" - rango/rendimiento")
    _set("P0710", "Sensor de temperatura del fluido de transmisión \"A\" - circuito")
    _set("P0711", "Sensor de temperatura del fluido de transmisión \"A\" - rango/rendimiento")
    _set("P0712", "Sensor de temperatura del fluido de transmisión \"A\" - entrada baja")
    _set("P0713", "Sensor de temperatura del fluido de transmisión \"A\" - entrada alta")
    _set("P0715", "Sensor de velocidad de entrada/turbina \"A\" - circuito")
    _set("P0716", "Sensor de velocidad de entrada/turbina \"A\" - rango/rendimiento")
    _set("P0717", "Sensor de velocidad de entrada/turbina \"A\" - sin señal")
    _set("P0720", "Sensor de velocidad de salida - circuito")
    _set("P0721", "Sensor de velocidad de salida - rango/rendimiento")
    _set("P0722", "Sensor de velocidad de salida - sin señal")
    _set("P0725", "Entrada de velocidad del motor - circuito")
    _set("P0730", "Relación de engranaje incorrecta")
    for g, name in ((1, "1ª"), (2, "2ª"), (3, "3ª"), (4, "4ª"), (5, "5ª")):
        _set(f"P073{g}", f"Relación de engranaje incorrecta - {name} marcha")
    _set("P0736", "Relación de engranaje incorrecta - reversa")
    _set("P0740", "Embrague del convertidor de par - circuito")
    _set("P0741", "Embrague del convertidor de par - rendimiento o atascado en apagado")
    _set("P0742", "Embrague del convertidor de par - atascado en encendido")
    for letter, base in (("A", 0x750), ("B", 0x755), ("C", 0x760), ("D", 0x765), ("E", 0x770)):
        _set(f"P{base:04X}", f"Solenoide de cambio \"{letter}\"")
        _set(f"P{base + 1:04X}", f"Solenoide de cambio \"{letter}\" - rendimiento o atascado en apagado")
        _set(f"P{base + 2:04X}", f"Solenoide de cambio \"{letter}\" - atascado en encendido")
    _set("P0780", "Falla en el cambio de marcha")
    _set("P0850", "Interruptor Park/Neutral - circuito de entrada")

    # ---------------- P2xxx comunes
    p2 = {
        "P2002": "Eficiencia del filtro de partículas diésel por debajo del umbral (Banco 1)",
        "P2004": "Control de corredor del múltiple de admisión atascado abierto (Banco 1)",
        "P2096": "Ajuste de combustible post-catalizador - sistema demasiado pobre (Banco 1)",
        "P2097": "Ajuste de combustible post-catalizador - sistema demasiado rico (Banco 1)",
        "P2098": "Ajuste de combustible post-catalizador - sistema demasiado pobre (Banco 2)",
        "P2099": "Ajuste de combustible post-catalizador - sistema demasiado rico (Banco 2)",
        "P2101": "Motor del actuador del acelerador - rango/rendimiento del circuito",
        "P2111": "Sistema actuador del acelerador atascado abierto",
        "P2112": "Sistema actuador del acelerador atascado cerrado",
        "P2119": "Cuerpo del acelerador (actuador) - rango/rendimiento",
        "P2122": "Sensor de posición del pedal \"D\" - entrada baja",
        "P2123": "Sensor de posición del pedal \"D\" - entrada alta",
        "P2127": "Sensor de posición del pedal \"E\" - entrada baja",
        "P2128": "Sensor de posición del pedal \"E\" - entrada alta",
        "P2135": "Correlación de voltaje sensores de posición acelerador/pedal \"A\"/\"B\"",
        "P2138": "Correlación de voltaje sensores de posición acelerador/pedal \"D\"/\"E\"",
        "P2181": "Rendimiento del sistema de enfriamiento",
        "P2187": "Sistema demasiado pobre en ralentí (Banco 1)",
        "P2188": "Sistema demasiado rico en ralentí (Banco 1)",
        "P2189": "Sistema demasiado pobre en ralentí (Banco 2)",
        "P2190": "Sistema demasiado rico en ralentí (Banco 2)",
        "P2195": "Señal del sensor O2 atascada en pobre (Banco 1 Sensor 1)",
        "P2196": "Señal del sensor O2 atascada en rico (Banco 1 Sensor 1)",
        "P2197": "Señal del sensor O2 atascada en pobre (Banco 2 Sensor 1)",
        "P2198": "Señal del sensor O2 atascada en rico (Banco 2 Sensor 1)",
        "P2263": "Sistema de sobrealimentación turbo/supercargador - rendimiento",
        "P2270": "Señal del sensor O2 atascada en pobre (Banco 1 Sensor 2)",
        "P2271": "Señal del sensor O2 atascada en rico (Banco 1 Sensor 2)",
        "P2272": "Señal del sensor O2 atascada en pobre (Banco 2 Sensor 2)",
        "P2273": "Señal del sensor O2 atascada en rico (Banco 2 Sensor 2)",
        "P2463": "Filtro de partículas diésel - acumulación de hollín",
        "P242F": "Filtro de partículas diésel - restricción por acumulación de ceniza",
        "P20EE": "Eficiencia del catalizador SCR NOx por debajo del umbral (Banco 1)",
        "P0A80": "Reemplazar batería del híbrido",
    }
    for k, v in p2.items():
        _set(k, v)

    # ---------------- Chasis / carrocería / red (genéricos más comunes)
    _set("C0035", "Sensor de velocidad rueda delantera izquierda - circuito")
    _set("C0040", "Sensor de velocidad rueda delantera derecha - circuito")
    _set("C0045", "Sensor de velocidad rueda trasera izquierda - circuito")
    _set("C0050", "Sensor de velocidad rueda trasera derecha - circuito")
    _set("C0060", "Solenoide ABS delantero izquierdo - circuito")
    _set("C0110", "Circuito del motor de la bomba ABS")
    _set("C0121", "Circuito del relé de válvulas ABS")
    _set("C0265", "Circuito del relé del motor EBCM")
    _set("C0561", "Sistema de control de estabilidad deshabilitado - información almacenada")
    _set("B0001", "Control de despliegue frontal del conductor - etapa 1")
    _set("B0002", "Control de despliegue frontal del conductor - etapa 2")
    _set("B0010", "Control de despliegue frontal del pasajero - etapa 1")
    _set("B0020", "Control de despliegue lateral izquierdo - etapa 1")
    _set("B0028", "Control de despliegue lateral derecho - etapa 1")
    _set("B0051", "Diagnóstico de despliegue - información de choque almacenada")
    _set("B0081", "Sensor de presencia del pasajero (clasificación de ocupante)")
    _set("U0001", "Bus de comunicación CAN de alta velocidad")
    _set("U0073", "Bus de comunicación del módulo de control apagado (bus off)")
    _set("U0100", "Pérdida de comunicación con ECM/PCM \"A\"")
    _set("U0101", "Pérdida de comunicación con TCM")
    _set("U0102", "Pérdida de comunicación con módulo de control de caja de transferencia")
    _set("U0121", "Pérdida de comunicación con módulo ABS")
    _set("U0122", "Pérdida de comunicación con módulo de control de dinámica del vehículo")
    _set("U0126", "Pérdida de comunicación con módulo del sensor de ángulo de dirección")
    _set("U0131", "Pérdida de comunicación con módulo de dirección asistida")
    _set("U0140", "Pérdida de comunicación con módulo de control de carrocería (BCM)")
    _set("U0151", "Pérdida de comunicación con módulo de bolsas de aire (SRS)")
    _set("U0155", "Pérdida de comunicación con tablero de instrumentos (IPC)")
    _set("U0164", "Pérdida de comunicación con módulo de control de clima (HVAC)")
    _set("U0167", "Pérdida de comunicación con inmovilizador")
    _set("U0184", "Pérdida de comunicación con radio")
    _set("U0401", "Datos inválidos recibidos de ECM/PCM \"A\"")
    _set("U0402", "Datos inválidos recibidos de TCM")
    _set("U0415", "Datos inválidos recibidos de módulo ABS")


_build()

FTB_NAMES = {
    0x00: "Sin información de subtipo",
    0x01: "Falla eléctrica general",
    0x02: "Falla de señal general",
    0x03: "Falla de frecuencia / PWM",
    0x04: "Fallas internas del sistema",
    0x05: "Falla de programación del sistema",
    0x06: "Falla de algoritmo",
    0x07: "Falla mecánica",
    0x08: "Falla de mensaje de bus / señal",
    0x09: "Fallas de componente",
    0x11: "Circuito en corto a tierra",
    0x12: "Circuito en corto a batería",
    0x13: "Circuito abierto",
    0x14: "Circuito en corto a tierra o abierto",
    0x15: "Circuito en corto a batería o abierto",
    0x16: "Voltaje del circuito por debajo del umbral",
    0x17: "Voltaje del circuito por encima del umbral",
    0x18: "Corriente por debajo del umbral",
    0x19: "Corriente por encima del umbral",
    0x1A: "Resistencia por debajo del umbral",
    0x1B: "Resistencia por encima del umbral",
    0x1C: "Voltaje fuera de rango",
    0x1D: "Corriente fuera de rango",
    0x1E: "Resistencia fuera de rango",
    0x1F: "Circuito intermitente",
    0x21: "Amplitud de señal < mínimo",
    0x22: "Amplitud de señal > máximo",
    0x23: "Señal atascada en bajo",
    0x24: "Señal atascada en alto",
    0x25: "Forma de onda inválida",
    0x26: "Tasa de cambio de señal < mínimo",
    0x27: "Tasa de cambio de señal > máximo",
    0x28: "Polarización/offset de señal fuera de rango",
    0x29: "Señal inválida",
    0x2F: "Señal errática",
    0x31: "Sin señal",
    0x36: "Frecuencia de señal demasiado baja",
    0x37: "Frecuencia de señal demasiado alta",
    0x38: "Frecuencia de señal incorrecta",
    0x41: "Falla de checksum general",
    0x42: "Falla de memoria general",
    0x44: "Falla de memoria de datos",
    0x45: "Falla de memoria de programa",
    0x46: "Falla de memoria de calibración/parámetros",
    0x47: "Falla de watchdog / seguridad",
    0x48: "Falla de supervisión de software",
    0x49: "Falla electrónica interna",
    0x4A: "Componente incorrecto instalado",
    0x4B: "Sobretemperatura",
    0x51: "No programado",
    0x52: "No activado",
    0x53: "Desactivado",
    0x54: "Falta calibración",
    0x55: "No configurado",
    0x61: "Cálculo de señal fallido",
    0x62: "Comparación de señal fallida",
    0x63: "Tiempo de protección del circuito/componente excedido",
    0x64: "Falla de plausibilidad de señal",
    0x67: "Señal incorrecta después de evento",
    0x68: "Evento de información",
    0x71: "Actuador atascado",
    0x72: "Actuador atascado abierto",
    0x73: "Actuador atascado cerrado",
    0x74: "Actuador patinando",
    0x75: "Paro de emergencia",
    0x76: "Posición de montaje incorrecta",
    0x77: "Posición comandada no alcanzable",
    0x78: "Alineación o ajuste incorrecto",
    0x7A: "Fuga de fluido o falla de sello",
    0x7B: "Nivel de fluido bajo",
    0x81: "Datos seriales inválidos recibidos",
    0x82: "Contador de vida / secuencia incorrecto",
    0x83: "Valor de protección (checksum) incorrecto",
    0x84: "Señal por debajo del rango permitido",
    0x85: "Señal por encima del rango permitido",
    0x86: "Señal inválida",
    0x87: "Mensaje faltante",
    0x88: "Bus off",
    0x8F: "Datos erráticos",
    0x91: "Parámetro",
    0x92: "Rendimiento o resultado incorrecto",
    0x93: "Sin operación",
    0x94: "Operación inesperada",
    0x95: "Ensamble incorrecto",
    0x96: "Falla interna del componente",
    0x97: "Operación obstruida o bloqueada",
    0x98: "Sobretemperatura del componente o sistema",
}
