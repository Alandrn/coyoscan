"""
Guías de reparación por familia de códigos para el diagnóstico guiado con checkout. Sin Qt.

Cada guía: severidad, "¿Puedo manejar?", explicación, causas comunes y pasos ordenados SIEMPRE
Fácil → Intermedio → Difícil (lo prueba tests/test_checkout.py). Cada paso: instrucciones, herramientas, tiempo,
costo ($ / $$ / $$$), advertencias de seguridad, pista de fusibles/relés y, si aplica, una verificación automática
de core/checks.py (campo `check`).

Son orientaciones generales para el dueño del auto, no procedimientos de fábrica: los valores exactos
(torques, resistencias, presiones) dependen del modelo y se deben confirmar en el manual del vehículo.

guide_for_code(code) elige la guía; PRIORITY y DEPENDS ordenan las fallas ("Primero resuelve X").
"""

from dataclasses import asdict, dataclass, field

FACIL, INTERMEDIO, DIFICIL = "Fácil", "Intermedio", "Difícil"
LEVEL_ORDER = {FACIL: 0, INTERMEDIO: 1, DIFICIL: 2}
ALTA, MEDIA, BAJA = "alta", "media", "baja"

# Verificaciones automáticas (core/checks.py)
CHK_BATTERY, CHK_TRIMS, CHK_MISFIRE, CHK_O2 = "battery", "fuel_trims", "misfire", "o2"
CHK_MAF, CHK_MAP, CHK_WARMUP, CHK_THROTTLE, CHK_CLEAR = "maf", "map", "warmup", "throttle", "clear_verify"

SEGURIDAD_MOTOR = "Motor apagado y frío, freno de mano puesto y llave fuera del switch."


@dataclass
class Step:
    key: str
    level: str
    title: str
    instructions: str
    tools: list = field(default_factory=list)
    minutes: int = 10
    cost: str = "$"
    safety: str = ""
    fuses: str = ""
    check: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Guide:
    key: str
    title: str
    system: str
    severity: str
    can_drive: str
    explanation: str
    causes: list
    steps: list

    def step(self, i):
        return self.steps[i] if 0 <= i < len(self.steps) else None


def S(level, key, title, instructions, tools=(), minutes=10, cost="$", safety="", fuses="", check=""):
    return Step(key, level, title, instructions, list(tools), minutes, cost, safety, fuses, check)


# Pasos que se repiten en varias guías
def _step_clear_verify(key="borrar"):
    return S(FACIL, key, "Borrar códigos y verificar",
             "Usa 'Borrar códigos y verificar': CoyoScan borra el código, lo vuelve a leer y te dice si regresó de "
             "inmediato. Si regresa enseguida, la falla está presente ahora mismo (no es un registro viejo). Si no "
             "regresa, maneja normalmente uno o dos días y vuelve a escanear.",
             ["CoyoScan"], 5, "$",
             "Borrar códigos también reinicia los monitores: no lo hagas justo antes de la verificación vehicular.",
             check=CHK_CLEAR)


def _step_battery(key="bateria"):
    return S(FACIL, key, "Revisar batería y carga con CoyoScan",
             "Con el motor apagado (mínimo 10 minutos) la batería debe marcar 12.4 V o más. Con el motor encendido, "
             "el alternador debe dar entre 13.8 y 14.8 V. Un voltaje bajo provoca códigos falsos en otros módulos.",
             ["CoyoScan"], 5, "$", check=CHK_BATTERY)


def _step_workshop(key, title, instructions, minutes=120, cost="$$$", safety=""):
    return S(DIFICIL, key, title, instructions, ["Taller especializado"], minutes, cost, safety)


GUIDES = {}


def _add(g: Guide):
    GUIDES[g.key] = g


# ============================================================================ eléctrico
_add(Guide(
    "bateria", "Batería y sistema de carga", "Eléctrico", MEDIA,
    "Sí, en trayectos cortos. Si con el motor encendido el voltaje baja de 12.5 V, el alternador no está cargando y el "
    "auto puede apagarse: ve directo a revisarlo.",
    "El voltaje del sistema está fuera de lo normal. Un voltaje bajo hace que otros módulos registren códigos "
    "falsos (comunicación U, ABS, tablero), por eso se atiende primero.",
    ["Batería vieja (más de 3-4 años) o descargada", "Bornes sulfatados o flojos",
     "Alternador o regulador de voltaje", "Banda del alternador floja o gastada", "Tierras del motor o del chasis"],
    [
        _step_battery("medir"),
        S(FACIL, "bornes", "Limpiar y apretar los bornes",
          "Quita primero el cable negativo (−) y luego el positivo (+). Limpia el polvo blanco/verde con agua y "
          "bicarbonato y un cepillo de alambre. Conecta primero el positivo, al final el negativo, y aprieta bien.",
          ["Llave de 10 mm", "Cepillo de alambre", "Bicarbonato y agua", "Guantes y lentes"], 20, "$",
          "El sulfato es ácido: usa guantes y lentes. No juntes los dos bornes con la llave."),
        S(FACIL, "banda", "Revisar la banda del alternador",
          "Con el motor apagado busca grietas, partes brillantes o banda floja. Si chilla al arrancar o al prender "
          "luces y A/C, probablemente patina y no deja cargar.",
          ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "prueba_carga", "Prueba de carga de la batería",
          "Muchas refaccionarias la hacen gratis con un probador de carga. También sirve la medición de arranque de "
          "CoyoScan (Diagnóstico guiado → Batería y carga): durante el arranque no debe bajar de 9.6 V.",
          ["Probador de carga o CoyoScan"], 30, "$"),
        S(INTERMEDIO, "tierras", "Revisar tierras y cable principal",
          "Revisa que los cables de tierra (del negativo al chasis y al motor) estén firmes y sin corrosión, y que el "
          "cable grueso del alternador esté apretado.",
          ["Llaves", "Multímetro"], 30, "$", SEGURIDAD_MOTOR,
          "Fusible principal y fusible del alternador (ALT o MAIN, 80-150 A) en la caja de fusibles del motor."),
        _step_workshop("alternador", "Probar o reemplazar el alternador",
                       "Si la batería está bien y la carga sigue fuera de 13.8-14.8 V, un taller eléctrico debe probar "
                       "diodos y regulador del alternador.", 180, "$$$",
                       "Desconecta la batería antes de trabajar en el alternador."),
    ],
))

_add(Guide(
    "comunicacion_u", "Comunicación entre módulos (códigos U)", "Red de comunicación", MEDIA,
    "Depende del módulo que no responde: si es transmisión, ABS o dirección, maneja con precaución y lleva el auto a "
    "revisar pronto.",
    "Uno o varios módulos dejaron de comunicarse por la red del auto (CAN). Es muy común después de batería baja, "
    "un conector flojo o humedad; muchas veces el código queda guardado aunque ya se haya resuelto.",
    ["Voltaje bajo (batería o alternador)", "Fusible del módulo que no responde",
     "Conector flojo, sulfatado o mojado", "Cableado de la red dañado", "Módulo dañado (menos común)"],
    [
        _step_battery(),
        _step_clear_verify(),
        S(INTERMEDIO, "fusibles", "Revisar el fusible del módulo que no responde",
          "El código dice qué módulo se perdió (por ejemplo U0100 = motor, U0101 = transmisión, U0121 = ABS, "
          "U0140 = carrocería). Busca su fusible en la tapa de la caja o en el manual y revísalo contra la luz.",
          ["Pinzas para fusibles", "Manual del auto"], 20, "$", "",
          "Caja de fusibles del motor y la del tablero; busca el nombre del módulo (ECM, TCM, ABS, BCM)."),
        S(INTERMEDIO, "conectores", "Revisar conectores y tierras del módulo",
          "Revisa que el conector del módulo esté bien puesto, sin humedad ni sulfato verde. Revisa también que no "
          "haya agua en el piso del auto (algunos módulos van bajo la alfombra o los asientos).",
          ["Lámpara", "Limpiador de contactos"], 45, "$", SEGURIDAD_MOTOR),
        _step_workshop("red_can", "Diagnóstico de la red CAN",
                       "Un taller mide la resistencia de la red en el conector OBD (pines 6 y 14: unos 60 Ω con la batería "
                       "desconectada) y revisa el cableado hasta encontrar el corte.", 180, "$$"),
    ],
))

# ============================================================================ combustible y mezcla
_add(Guide(
    "bomba_combustible", "Presión de gasolina / bomba", "Combustible", ALTA,
    "Con precaución: el motor puede jalonearse o apagarse al acelerar. Evita la carretera hasta revisarlo.",
    "La presión de gasolina está fuera de rango o hay falla en el circuito de la bomba. Sin presión suficiente el "
    "motor se queda sin gasolina al acelerar.",
    ["Tanque casi vacío", "Filtro de gasolina tapado", "Bomba débil", "Relé o fusible de la bomba",
     "Regulador o sensor de presión"],
    [
        S(FACIL, "nivel", "Revisar el nivel de gasolina",
          "Mantén el tanque arriba de 1/4. Con poca gasolina la bomba se calienta y aspira aire en curvas o subidas.",
          [], 2, "$"),
        S(FACIL, "escuchar", "Escuchar la bomba al poner el switch en ON",
          "Sin arrancar, pon el switch en ON y escucha un zumbido de 2 segundos debajo del asiento trasero o cerca "
          "del tanque. Si no se oye, revisa fusible y relé.",
          [], 5, "$", "",
          "Fusible FUEL PUMP o EFI y relé de la bomba (caja del motor o bajo el tablero)."),
        S(FACIL, "rele", "Probar el relé de la bomba",
          "Intercambia el relé de la bomba con otro idéntico de la misma caja (por ejemplo el del claxon). Si la "
          "bomba ahora funciona, cambia el relé.",
          ["Pinzas", "Manual del auto"], 15, "$", SEGURIDAD_MOTOR,
          "Relé FUEL PUMP / EFI MAIN en la caja de fusibles del motor."),
        S(INTERMEDIO, "filtro", "Cambiar el filtro de gasolina (si es externo)",
          "Muchos autos lo tienen bajo el chasis. Antes, alivia la presión: quita el fusible de la bomba, arranca "
          "y deja que el motor se apague solo.",
          ["Llaves", "Filtro nuevo", "Recipiente", "Lentes"], 60, "$$",
          "Gasolina: sin fumar ni chispas, motor frío, en lugar ventilado y con extintor cerca."),
        S(INTERMEDIO, "presion", "Medir la presión de gasolina",
          "Con un manómetro para gasolina en el riel de inyectores compara la presión con la del manual, en ralentí y "
          "al acelerar. Muchas refaccionarias rentan el manómetro.",
          ["Manómetro de gasolina"], 45, "$$",
          "Gasolina a presión: lentes, trapo en la conexión y sin chispas."),
        _step_workshop("bomba", "Cambiar la bomba de gasolina",
                       "Si la presión es baja con filtro, relé y fusible bien, la bomba está débil. Se cambia por la tapa "
                       "bajo el asiento trasero o bajando el tanque.", 240, "$$$",
                       "Trabajo con gasolina: mejor en taller."),
    ],
))

_add(Guide(
    "mezcla_pobre", "Mezcla pobre (entra aire de más o falta gasolina)", "Combustible", MEDIA,
    "Sí, pero no por mucho tiempo: una mezcla pobre puede causar fallas de encendido y dañar el catalizador.",
    "La computadora está agregando gasolina extra porque el sensor de oxígeno ve la mezcla pobre. La verificación de "
    "ajustes en ralentí y a 2500 RPM distingue entre fuga de vacío y falta de gasolina o MAF sucio.",
    ["Fuga de vacío (mangueras, válvula PCV, empaque de admisión)", "Sensor MAF sucio",
     "Presión de gasolina baja", "Inyectores tapados", "Fuga de escape antes del sensor de oxígeno"],
    [
        S(FACIL, "ajustes", "Medir ajustes de combustible en ralentí y a 2500 RPM",
          "Motor caliente, en P o neutral. CoyoScan mide los ajustes en ralentí y luego a ~2500 RPM. Si el ajuste "
          "alto en ralentí baja al acelerar → fuga de vacío. Si sigue alto en ambos → MAF o gasolina.",
          ["CoyoScan"], 5, "$", "Freno de mano puesto y en P o neutral durante la prueba.", check=CHK_TRIMS),
        S(FACIL, "mangueras", "Revisar mangueras de vacío y tapón de aceite",
          "Con el motor encendido escucha un silbido. Con el motor apagado revisa mangueras rotas o sueltas, la "
          "manguera grande entre el filtro de aire y el cuerpo de aceleración, el tapón de aceite y la varilla.",
          ["Lámpara"], 20, "$", "No acerques las manos a la banda ni al ventilador con el motor encendido."),
        S(FACIL, "maf_check", "Revisar el MAF contra la cilindrada",
          "CoyoScan compara el flujo del MAF en ralentí con lo esperado para la cilindrada del motor. Un MAF que lee "
          "bajo hace que falte gasolina.",
          ["CoyoScan"], 5, "$", check=CHK_MAF),
        S(INTERMEDIO, "limpiar_maf", "Limpiar el sensor MAF",
          "Desconecta y quita el sensor. Rocía limpiador especial para MAF (no limpiador de carburador) sin tocar el "
          "filamento. Déjalo secar 10 minutos antes de instalarlo.",
          ["Limpiador de MAF", "Desarmador o llave Torx"], 20, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "humo", "Buscar la fuga con prueba de humo",
          "Un taller inyecta humo en la admisión y se ve por dónde sale. También puedes rociar agua jabonosa en "
          "uniones sospechosas con el motor encendido: si cambian las RPM, ahí está la fuga.",
          ["Máquina de humo (taller) o agua jabonosa"], 45, "$$",
          "No rocíes líquidos inflamables (limpiador de carburador) cerca del escape caliente."),
        S(INTERMEDIO, "pcv", "Revisar o cambiar la válvula PCV",
          "La PCV va en la tapa de punterías o en una manguera hacia la admisión. Si está rota, pegada o su "
          "manguera está agrietada, deja entrar aire.",
          ["Llaves", "PCV nueva"], 30, "$", SEGURIDAD_MOTOR),
        _step_workshop("presion_inyectores", "Medir presión de gasolina y revisar inyectores",
                       "Si no hay fuga de vacío y el MAF está bien, el taller mide la presión de gasolina y el caudal de "
                       "los inyectores (limpieza por ultrasonido o cambio).", 180, "$$$"),
    ],
))

_add(Guide(
    "mezcla_rica", "Mezcla rica (entra gasolina de más)", "Combustible", MEDIA,
    "Sí, por poco tiempo: gasta más gasolina, ensucia bujías y puede dañar el catalizador.",
    "La computadora está quitando gasolina porque el sensor de oxígeno ve la mezcla rica.",
    ["Filtro de aire muy sucio", "Sensor MAF o de temperatura con lectura errónea", "Inyector goteando",
     "Presión de gasolina alta (regulador)", "Cánister EVAP saturado (purga abierta)"],
    [
        S(FACIL, "ajustes", "Medir ajustes de combustible en ralentí y a 2500 RPM",
          "Motor caliente. Ajustes muy negativos (menos de −10 %) confirman mezcla rica.",
          ["CoyoScan"], 5, "$", "Freno de mano puesto y en P o neutral.", check=CHK_TRIMS),
        S(FACIL, "filtro_aire", "Revisar el filtro de aire",
          "Si está negro o tapado, cámbialo. Revisa que la caja no tenga basura ni nidos.",
          ["Filtro nuevo"], 10, "$"),
        S(FACIL, "maf_check", "Revisar el MAF contra la cilindrada",
          "Un MAF que lee de más hace que entre gasolina de más.", ["CoyoScan"], 5, "$", check=CHK_MAF),
        S(INTERMEDIO, "temp", "Revisar el sensor de temperatura del motor",
          "Si el sensor marca el motor frío cuando está caliente, la computadora enriquece la mezcla. La curva de "
          "calentamiento de CoyoScan lo revisa.",
          ["CoyoScan"], 15, "$", check=CHK_WARMUP),
        S(INTERMEDIO, "limpiar_maf", "Limpiar el sensor MAF",
          "Con limpiador especial para MAF, sin tocar el filamento; dejar secar 10 minutos.",
          ["Limpiador de MAF"], 20, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "regulador", "Revisar el regulador de presión",
          "En autos con regulador con manguera de vacío: si al quitar la manguera sale gasolina, el regulador está "
          "roto.", ["Lámpara"], 20, "$$", "Gasolina: sin chispas, motor frío."),
        _step_workshop("inyectores", "Probar inyectores y presión de gasolina",
                       "El taller revisa si algún inyector gotea y si la presión está alta.", 180, "$$$"),
    ],
))

# ============================================================================ encendido
_add(Guide(
    "fallas_encendido", "Fallas de encendido (el motor 'tiembla')", "Encendido", ALTA,
    "Si la luz check parpadea: NO aceleres fuerte y lleva el auto despacio a revisar. La gasolina sin quemar puede "
    "sobrecalentar y derretir el catalizador.",
    "Uno o varios cilindros no están quemando bien la mezcla. El último número del código es el cilindro (P0302 = "
    "cilindro 2); P0300 significa varios cilindros o al azar.",
    ["Bujías gastadas", "Bobina o cable de bujía", "Inyector tapado o sin pulso", "Fuga de vacío / mezcla pobre",
     "Compresión baja (válvulas, anillos)"],
    [
        S(FACIL, "contadores", "Leer contadores de fallas por cilindro",
          "CoyoScan lee el Modo 06 (contadores de fallas de encendido de cada cilindro) para confirmar cuál falla, "
          "aunque el código diga 'varios cilindros'.",
          ["CoyoScan"], 5, "$", check=CHK_MISFIRE),
        S(FACIL, "intercambio_bobina", "Intercambiar la bobina con otro cilindro",
          "Cambia la bobina del cilindro que falla con la de un cilindro sano. Borra los códigos, maneja y vuelve a "
          "escanear: si la falla 'se movió' al otro cilindro, la bobina está mala.",
          ["Dado o llave (8-10 mm)"], 20, "$",
          "Motor apagado. Nunca toques bobinas ni cables de bujía con el motor encendido (alto voltaje)."),
        S(FACIL, "borrar", "Borrar y verificar después del intercambio",
          "Borra los códigos y comprueba si la falla regresa de inmediato o en qué cilindro aparece.",
          ["CoyoScan"], 5, "$", check=CHK_CLEAR),
        S(INTERMEDIO, "bujias", "Revisar o cambiar las bujías",
          "Revisa la bujía del cilindro que falla: electrodo gastado, aceite, hollín o porcelana rota. Si tienen más "
          "kilometraje del indicado en el manual, cambia todas.",
          ["Dado para bujías", "Calibrador", "Torquímetro"], 60, "$$",
          "Motor frío: muchas cabezas son de aluminio y la rosca se daña. Aprieta al torque del manual."),
        S(INTERMEDIO, "inyector", "Revisar el inyector del cilindro",
          "Con un estetoscopio (o un desarmador largo al oído) escucha el 'tic' del inyector. Puedes intercambiarlo "
          "con otro cilindro como la bobina.",
          ["Estetoscopio mecánico", "Llaves"], 60, "$$", "Gasolina: sin chispas; alivia la presión antes."),
        _step_workshop("compresion", "Prueba de compresión del cilindro",
                       "Si bobina, bujía e inyector están bien, el taller mide la compresión. Baja compresión indica "
                       "válvulas, junta de cabeza o anillos.", 120, "$$"),
        _step_workshop("mecanica", "Reparación mecánica (válvulas / distribución)",
                       "Según la prueba de compresión: ajuste de válvulas, junta de cabeza o reparación de motor.",
                       480, "$$$"),
    ],
))

_add(Guide(
    "bobinas", "Circuito de bobina de encendido", "Encendido", ALTA,
    "Con precaución: un cilindro sin chispa hace temblar el motor y puede dañar el catalizador.",
    "La computadora detectó una falla eléctrica en el circuito de una bobina (no recibe o no responde a la señal).",
    ["Conector de la bobina flojo o roto", "Bobina dañada", "Cableado", "Fusible de bobinas"],
    [
        S(FACIL, "conector", "Revisar el conector de la bobina",
          "Revisa que el conector esté bien puesto, con su seguro, y sin pines verdes o doblados.",
          ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(FACIL, "intercambio", "Intercambiar la bobina con otro cilindro",
          "Si el código cambia de cilindro, la bobina está mala.", ["Dado o llave"], 20, "$",
          "Motor apagado. No toques bobinas con el motor encendido."),
        S(INTERMEDIO, "alimentacion", "Medir alimentación y señal de la bobina",
          "Con el switch en ON, el conector debe tener 12 V en el pin de alimentación. La señal se prueba con una "
          "punta lógica o lámpara LED al dar marcha.",
          ["Multímetro", "Punta lógica"], 45, "$", "",
          "Fusible IGN, IG COIL o ENGINE en la caja del motor."),
        _step_workshop("cableado", "Revisar cableado hasta la computadora",
                       "Si llega alimentación pero no señal, el taller revisa el cable hasta la computadora del motor.",
                       120, "$$"),
    ],
))

_add(Guide(
    "inyectores", "Circuito de inyector", "Combustible", ALTA,
    "Con precaución: el cilindro afectado no recibe gasolina y el motor tiembla.",
    "Falla eléctrica en el circuito de un inyector (abierto o en corto).",
    ["Conector del inyector", "Inyector dañado", "Cableado", "Fusible de inyectores"],
    [
        S(FACIL, "conector", "Revisar el conector del inyector",
          "Busca conectores sueltos, rotos o con sulfato.", ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(FACIL, "fusible", "Revisar el fusible de inyectores", "Revísalo contra la luz o con multímetro.",
          ["Pinzas para fusibles"], 10, "$", "", "Fusible INJ o EFI en la caja del motor."),
        S(INTERMEDIO, "resistencia", "Medir la resistencia del inyector",
          "Desconectado, mide entre sus dos pines. Los de alta impedancia suelen marcar unos 11-18 Ω (confírmalo en "
          "el manual); compáralo con los de otros cilindros.", ["Multímetro"], 30, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "noid", "Probar el pulso con una lámpara noid",
          "La lámpara noid en el conector debe parpadear al dar marcha.", ["Lámpara noid"], 30, "$"),
        _step_workshop("cambio", "Cambiar inyector o reparar cableado",
                       "Según las mediciones: inyector nuevo o reparación del cable hasta la computadora.", 120, "$$$",
                       "Gasolina a presión: mejor en taller."),
    ],
))

# ============================================================================ sensores de oxígeno y catalizador
_add(Guide(
    "o2_calentador", "Calentador del sensor de oxígeno", "Emisiones", BAJA,
    "Sí. Afecta principalmente las emisiones en frío y el consumo; no daña el motor.",
    "El calentador interno del sensor de oxígeno no funciona. Sin él, el sensor tarda en empezar a medir.",
    ["Fusible del calentador", "Conector quemado o suelto (está cerca del escape)", "Sensor de oxígeno dañado",
     "Cableado"],
    [
        S(FACIL, "fusible", "Revisar el fusible del calentador", "Revísalo contra la luz o con multímetro.",
          ["Pinzas para fusibles"], 10, "$", "", "Fusible O2 HTR, O2 SENSOR o EFI en la caja del motor."),
        S(FACIL, "conector", "Revisar el conector del sensor",
          "Sigue el cable desde el sensor: busca partes derretidas por el escape o el conector suelto.",
          ["Lámpara"], 15, "$", "El escape quema: hazlo con el motor frío."),
        S(INTERMEDIO, "resistencia", "Medir la resistencia del calentador",
          "Con el sensor desconectado y frío, mide entre los dos cables del mismo color (normalmente blancos). "
          "Suele estar entre 2 y 20 Ω; abierto (OL) = calentador quemado.", ["Multímetro"], 20, "$",
          "Motor frío."),
        S(INTERMEDIO, "cambio", "Cambiar el sensor de oxígeno",
          "Usa un dado especial para sensor O2 y pon antiadherente en la rosca (los nuevos ya lo traen).",
          ["Dado para sensor O2", "Antiadherente"], 45, "$$", "Escape frío; el sensor suele estar muy apretado."),
        _step_workshop("cableado", "Revisar cableado del calentador",
                       "Si el sensor es nuevo y el código sigue, el taller revisa el cable hasta la computadora.", 120, "$$"),
    ],
))

_add(Guide(
    "o2_senal", "Señal del sensor de oxígeno", "Emisiones", MEDIA,
    "Sí, pero gasta más y puede contaminar de más; atiéndelo pronto.",
    "Un sensor de oxígeno no responde como debe (lento, fijo en pobre/rico o sin actividad). Antes de cambiarlo "
    "hay que descartar mezcla pobre/rica y fugas de escape, que lo engañan.",
    ["Fuga de escape antes del sensor", "Mezcla realmente pobre o rica", "Sensor envejecido o contaminado",
     "Conector o cableado"],
    [
        S(FACIL, "conmutacion", "Comparar sensores de oxígeno delantero y trasero",
          "Con el motor caliente a ~2500 RPM, el sensor delantero debe oscilar rápido entre ~0.1 y ~0.9 V y el "
          "trasero mantenerse más estable.", ["CoyoScan"], 5, "$", check=CHK_O2),
        S(FACIL, "fugas_escape", "Buscar fugas de escape",
          "Con el motor frío busca hollín negro en uniones del escape antes del sensor; con el motor encendido, un "
          "ruido de 'soplido' o 'tic-tic'.", ["Lámpara"], 15, "$", "El escape quema y los gases son tóxicos."),
        S(FACIL, "ajustes", "Descartar mezcla pobre o rica",
          "Si los ajustes de combustible están fuera de ±10 %, el sensor solo está reportando una mezcla real.",
          ["CoyoScan"], 5, "$", check=CHK_TRIMS),
        S(INTERMEDIO, "conector", "Revisar conector y cableado del sensor",
          "Cables derretidos, rozados o conector con aceite.", ["Lámpara"], 20, "$", "Escape frío."),
        S(INTERMEDIO, "cambio", "Cambiar el sensor de oxígeno",
          "Cambia el sensor indicado por el código (banco/sensor).", ["Dado para sensor O2"], 45, "$$", "Escape frío."),
        _step_workshop("taller", "Diagnóstico con osciloscopio",
                       "El taller revisa la señal del sensor con osciloscopio y el cableado.", 90, "$$"),
    ],
))

_add(Guide(
    "catalizador", "Eficiencia del catalizador", "Emisiones", BAJA,
    "Sí. No es urgente, pero no pasarás la verificación y puede gastar un poco más.",
    "El catalizador ya no limpia bien los gases: el sensor de oxígeno trasero oscila igual que el delantero. Antes "
    "de cambiarlo (es caro) hay que corregir fallas de encendido o de mezcla, que lo dañan o lo hacen parecer malo.",
    ["Catalizador gastado o contaminado", "Fallas de encendido o mezcla rica previas",
     "Fuga de escape cerca de los sensores", "Sensor de oxígeno trasero dañado"],
    [
        S(FACIL, "comparar_o2", "Comparar sensores de oxígeno delantero y trasero",
          "Si el trasero copia al delantero, el catalizador está gastado. Si el trasero está estable, el catalizador "
          "probablemente está bien y el problema es otro.", ["CoyoScan"], 5, "$", check=CHK_O2),
        S(FACIL, "misfire", "Confirmar que no hay fallas de encendido",
          "Las fallas de encendido destruyen el catalizador: deben corregirse primero.", ["CoyoScan"], 5, "$",
          check=CHK_MISFIRE),
        S(FACIL, "fugas", "Buscar fugas de escape",
          "Una fuga entre el motor y el sensor trasero altera la lectura.", ["Lámpara"], 15, "$",
          "Escape frío; los gases son tóxicos."),
        S(INTERMEDIO, "o2_trasero", "Revisar el sensor de oxígeno trasero",
          "Un sensor trasero lento o dañado puede dar este código con un catalizador sano.", ["Multímetro"], 30, "$$",
          "Escape frío."),
        _step_workshop("cambio", "Cambiar el catalizador",
                       "Usa un catalizador que cumpla la norma para tu verificación (en México, los genéricos baratos "
                       "suelen volver a fallar).", 120, "$$$"),
    ],
))

# ============================================================================ EVAP, EGR
_add(Guide(
    "evap_fuga", "Fuga en el sistema evaporativo (EVAP)", "Emisiones", BAJA,
    "Sí. No afecta el manejo; solo emisiones (y quizá olor a gasolina).",
    "El sistema que atrapa los vapores del tanque tiene una fuga. Muy seguido es el tapón de gasolina. El monitor "
    "EVAP tarda días en volver a probarse, así que después de una reparación el código puede tardar en "
    "desaparecer.",
    ["Tapón de gasolina flojo o sin empaque", "Mangueras del cánister rotas", "Válvula de ventilación (vent) o de purga", "Cuello de llenado oxidado"],
    [
        S(FACIL, "tapon", "Apretar o cambiar el tapón de gasolina",
          "Apriétalo hasta que truene. Revisa el empaque; si está agrietado cambia el tapón (original o de buena "
          "marca).", ["Tapón nuevo (si hace falta)"], 5, "$"),
        _step_clear_verify(),
        S(FACIL, "mangueras", "Revisar mangueras del cánister",
          "Busca mangueras sueltas o rotas cerca del tanque y del cánister (caja negra con carbón).",
          ["Lámpara"], 20, "$", "Sin chispas cerca de vapores de gasolina."),
        S(INTERMEDIO, "valvulas", "Revisar válvulas de purga y ventilación",
          "Con el switch en OFF, la válvula de purga no debe dejar pasar aire; la de ventilación debe estar abierta.",
          ["Bomba de vacío manual"], 45, "$$"),
        S(INTERMEDIO, "humo", "Prueba de humo del EVAP", "El taller llena el sistema de humo para ver la fuga.",
          ["Máquina de humo (taller)"], 45, "$$"),
        _step_workshop("cuello", "Reparar cuello de llenado o tanque",
                       "Si la fuga está en el cuello de llenado o el tanque, se cambia la pieza.", 180, "$$$"),
    ],
))

_add(Guide(
    "evap_circuito", "Circuito de válvula EVAP (purga / ventilación)", "Emisiones", BAJA,
    "Sí. No afecta el manejo, aunque una purga pegada abierta puede dificultar el arranque después de cargar "
    "gasolina.",
    "Falla eléctrica o mecánica en una válvula del sistema evaporativo.",
    ["Conector de la válvula", "Válvula de purga o de ventilación dañada", "Fusible", "Cableado"],
    [
        S(FACIL, "conector", "Revisar conectores de las válvulas",
          "La de purga suele estar en el motor; la de ventilación junto al cánister.", ["Lámpara"], 15, "$"),
        S(FACIL, "fusible", "Revisar el fusible",
          "Saca el fusible y revísalo contra la luz: si el alambre interno está cortado, cámbialo por uno del mismo "
          "amperaje. Si se vuelve a fundir, hay un corto: no pongas uno más grande.", ["Pinzas para fusibles"], 10, "$", "",
          "Fusible EVAP, EFI o ECM en la caja del motor."),
        S(INTERMEDIO, "resistencia", "Medir la resistencia de la válvula",
          "Desconectada, la bobina suele marcar unos 20-30 Ω (confírmalo en el manual).", ["Multímetro"], 20, "$"),
        S(INTERMEDIO, "cambio", "Cambiar la válvula", "Cambia la válvula indicada por el código.", ["Llaves"], 45, "$$"),
        _step_workshop("cableado", "Revisar cableado", "El taller sigue el cable hasta la computadora.", 120, "$$"),
    ],
))

_add(Guide(
    "egr", "Recirculación de gases (EGR)", "Emisiones", BAJA,
    "Sí, con precaución: una EGR pegada abierta puede hacer que el motor se apague en ralentí.",
    "El sistema EGR no tiene el flujo esperado. Lo más común es carbón que tapa la válvula o los conductos.",
    ["Válvula EGR tapada de carbón", "Conductos EGR tapados", "Sensor de posición de la EGR", "Conector"],
    [
        S(FACIL, "conector", "Revisar el conector y mangueras de la EGR",
          "Revisa que el conector de la válvula EGR esté firme y sin sulfato, y que sus mangueras de vacío (si tiene) "
          "no estén rotas ni sueltas.", ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "limpiar", "Quitar y limpiar la válvula EGR",
          "Retira la válvula y limpia el carbón con limpiador de admisión. Cambia el empaque.",
          ["Llaves", "Limpiador", "Empaque nuevo"], 90, "$", "Motor frío; la EGR está pegada al escape."),
        S(INTERMEDIO, "conductos", "Limpiar los conductos EGR",
          "Con la válvula fuera, limpia el carbón de los conductos del múltiple con cepillo largo y limpiador hasta que "
          "pase el aire libremente.", ["Cepillo largo", "Limpiador"], 120, "$$",
          "Motor frío."),
        _step_workshop("cambio", "Cambiar válvula o sensor EGR", "Si limpia sigue fallando, se cambia.", 120, "$$$"),
    ],
))

# ============================================================================ sensores de admisión y temperatura
_add(Guide(
    "maf", "Sensor de flujo de aire (MAF)", "Admisión", MEDIA,
    "Sí, con precaución: puede jalonearse o tener poca potencia.",
    "El sensor que mide el aire que entra al motor da lecturas fuera de lo esperado.",
    ["Filtro de aire sucio o mal colocado", "MAF sucio", "Conector del MAF", "Fuga de aire después del MAF",
     "MAF dañado"],
    [
        S(FACIL, "filtro", "Revisar filtro de aire y toma", "Filtro limpio y bien sentado, abrazaderas apretadas.",
          ["Filtro nuevo (si hace falta)"], 10, "$"),
        S(FACIL, "maf_check", "Revisar el MAF contra la cilindrada",
          "CoyoScan compara el flujo en ralentí con lo esperado para el motor (necesita la cilindrada: NHTSA o "
          "captura manual en Funciones del vehículo).", ["CoyoScan"], 5, "$", check=CHK_MAF),
        S(FACIL, "conector", "Revisar el conector del MAF",
          "Con el switch en OFF desconecta y conecta el MAF: revisa pines verdes o doblados y que el seguro quede puesto.",
          ["Lámpara"], 5, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "limpiar", "Limpiar el MAF", "Limpiador especial para MAF, sin tocar el filamento.",
          ["Limpiador de MAF"], 20, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "alimentacion", "Revisar alimentación y tierra del MAF",
          "Con el switch en ON debe haber 12 V (o 5 V, según el sensor) y una buena tierra.", ["Multímetro"], 30, "$"),
        _step_workshop("cambio", "Cambiar el MAF",
                       "Usa sensor original o de marca reconocida; los genéricos muy baratos suelen leer mal.", 30, "$$$"),
    ],
))

_add(Guide(
    "map", "Sensor de presión del múltiple (MAP)", "Admisión", MEDIA,
    "Sí, con precaución: puede afectar la potencia y el consumo.",
    "El sensor que mide el vacío del motor da lecturas fuera de rango.",
    ["Manguera de vacío del sensor rota o suelta", "Conector", "Sensor dañado", "Fuga de vacío"],
    [
        S(FACIL, "manguera", "Revisar la manguera del sensor MAP",
          "Si el MAP se conecta con una manguera de vacío, revisa que no esté agrietada, suelta o tapada con aceite.",
          ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(FACIL, "map_check", "Comparar MAP contra la presión barométrica",
          "Con el switch en ON y el motor apagado, el MAP debe ser casi igual a la presión barométrica. En "
          "ralentí debe bajar mucho (vacío).", ["CoyoScan"], 5, "$", check=CHK_MAP),
        S(INTERMEDIO, "alimentacion", "Revisar conector y alimentación de 5 V",
          "El sensor recibe 5 V de referencia; si falta, revisa otros sensores que comparten esa línea.",
          ["Multímetro"], 30, "$"),
        _step_workshop("cambio", "Cambiar el sensor MAP",
                       "Si la lectura no coincide con la presión barométrica con el motor apagado, se cambia el sensor.", 30, "$$"),
    ],
))

_add(Guide(
    "temp_sensores", "Sensor de temperatura (motor o aire)", "Sensores", MEDIA,
    "Sí, pero vigila la aguja de temperatura: si el sensor del motor falla, el ventilador podría no encender.",
    "Un sensor de temperatura da lecturas fuera de rango o sin lógica.",
    ["Conector del sensor", "Nivel de refrigerante bajo (sensor del motor)", "Sensor dañado", "Cableado"],
    [
        S(FACIL, "conector", "Revisar el conector del sensor",
          "Revisa que el conector del sensor esté firme, sin sulfato y con el seguro puesto; busca cables rozados.",
          ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(FACIL, "refrigerante", "Revisar el nivel de refrigerante",
          "Con el motor FRÍO, en el depósito de expansión. Si el sensor queda al aire, lee mal.", [], 5, "$",
          "Nunca abras el tapón del radiador con el motor caliente: el refrigerante sale hirviendo."),
        S(INTERMEDIO, "comparar", "Comparar la lectura con la temperatura real",
          "Con el motor frío (toda la noche), la temperatura del motor y la del aire deben parecerse a la del "
          "ambiente. Luego la curva de calentamiento debe subir de forma continua.", ["CoyoScan"], 20, "$",
          check=CHK_WARMUP),
        S(INTERMEDIO, "resistencia", "Medir la resistencia del sensor",
          "Compárala con la tabla del manual a la temperatura actual.", ["Multímetro"], 30, "$"),
        _step_workshop("cambio", "Cambiar el sensor",
                       "En el sensor del motor hay que purgar el aire del sistema de enfriamiento después.", 60, "$$"),
    ],
))

_add(Guide(
    "termostato", "Termostato / el motor no se calienta", "Enfriamiento", BAJA,
    "Sí. No es peligroso, pero gasta más gasolina y la calefacción calienta poco.",
    "El motor tarda demasiado en llegar a su temperatura normal. Casi siempre es el termostato atorado abierto.",
    ["Termostato atorado abierto", "Sensor de temperatura del motor", "Ventilador que se queda encendido",
     "Nivel de refrigerante bajo"],
    [
        S(FACIL, "curva", "Medir la curva de calentamiento",
          "Desde motor frío, CoyoScan sigue la temperatura del refrigerante. Debe subir de forma continua hasta "
          "85-100 °C en unos 10-15 minutos de manejo. Si se queda en 60-75 °C, el termostato está abierto.",
          ["CoyoScan"], 20, "$", check=CHK_WARMUP),
        S(FACIL, "refrigerante", "Revisar el nivel de refrigerante", "Con el motor frío, en el depósito.", [], 5, "$",
          "Nunca abras el tapón del radiador caliente."),
        S(FACIL, "ventilador", "Revisar que el ventilador no esté siempre encendido",
          "Con el motor frío y sin A/C, el ventilador del radiador no debería girar.", [], 5, "$"),
        S(INTERMEDIO, "cambio", "Cambiar el termostato",
          "Usa la temperatura de apertura correcta para tu motor, empaque nuevo y purga el aire al rellenar.",
          ["Llaves", "Termostato y empaque", "Refrigerante"], 120, "$$",
          "Motor frío. El refrigerante es tóxico para niños y mascotas: recógelo."),
        _step_workshop("sensor", "Revisar sensor de temperatura y cableado",
                       "Si con termostato nuevo sigue el código, el taller revisa el sensor y su cableado.", 90, "$$"),
    ],
))

_add(Guide(
    "sobrecalentamiento", "Sobrecalentamiento del motor", "Enfriamiento", ALTA,
    "NO. Detente en un lugar seguro y apaga el motor. Manejar sobrecalentado puede dañar la junta de cabeza.",
    "La temperatura del motor subió demasiado.",
    ["Refrigerante bajo o fuga", "Ventilador que no enciende", "Termostato pegado cerrado", "Tapón del radiador",
     "Bomba de agua", "Junta de cabeza dañada"],
    [
        S(FACIL, "nivel", "Dejar enfriar y revisar el refrigerante",
          "Espera al menos 30 minutos. Con el motor frío revisa el depósito y el radiador; rellena con el refrigerante "
          "indicado (o agua solo para llegar al taller).", ["Refrigerante"], 40, "$",
          "NUNCA abras el tapón con el motor caliente: el refrigerante sale hirviendo y causa quemaduras graves."),
        S(FACIL, "fugas", "Buscar fugas",
          "Charcos verdes/rosas bajo el auto, mangueras húmedas o abrazaderas flojas, radiador con costras.",
          ["Lámpara"], 15, "$", SEGURIDAD_MOTOR),
        S(FACIL, "ventilador", "Comprobar que el ventilador encienda",
          "Con el motor caliente o al prender el A/C, el ventilador debe girar.", [], 10, "$",
          "Mantén manos y ropa lejos del ventilador: puede arrancar solo aunque el motor esté apagado.",
          "Fusible y relé del ventilador (FAN, RDTR FAN) en la caja del motor."),
        S(INTERMEDIO, "termostato", "Revisar termostato y tapón del radiador",
          "Un termostato pegado cerrado o un tapón que no sostiene presión provocan sobrecalentamiento.",
          ["Llaves", "Termostato", "Tapón"], 120, "$$", "Motor frío."),
        _step_workshop("bomba_junta", "Revisar bomba de agua y junta de cabeza",
                       "Aceite color café con leche, humo blanco por el escape o burbujas en el radiador indican junta de "
                       "cabeza: no manejes el auto.", 480, "$$$"),
    ],
))

_add(Guide(
    "presion_aceite", "Presión de aceite", "Lubricación", ALTA,
    "NO si se enciende la luz de aceite: apaga el motor de inmediato. Sin presión de aceite el motor se daña en "
    "minutos.",
    "La computadora detectó presión de aceite baja o falla en su sensor.",
    ["Nivel de aceite bajo", "Sensor/bulbo de presión", "Aceite de viscosidad incorrecta", "Bomba de aceite"],
    [
        S(FACIL, "nivel", "Revisar el nivel de aceite",
          "Motor apagado 5 minutos, en piso plano: el nivel debe estar entre las marcas de la varilla.",
          ["Trapo"], 5, "$", "Motor apagado."),
        S(FACIL, "conector", "Revisar el conector del sensor de presión",
          "El sensor (bulbo) suele estar cerca del filtro de aceite. Revisa que el cable esté conectado y que no haya "
          "fuga de aceite por el sensor.", ["Lámpara"], 10, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "sensor", "Cambiar el bulbo/sensor de presión",
          "Si el nivel de aceite está bien y la luz o el código sigue, el bulbo puede estar dañado. Pon sellador de "
          "rosca y revisa el nivel de aceite después.", ["Dado para bulbo"], 45, "$$",
          "Motor frío."),
        _step_workshop("presion", "Medir la presión con manómetro",
                       "El taller mide la presión real. Si es baja con aceite correcto, revisa bomba y cojinetes.",
                       120, "$$$"),
    ],
))

# ============================================================================ acelerador, ralentí, distribución
_add(Guide(
    "acelerador", "Acelerador electrónico / sensor TPS", "Admisión", ALTA,
    "Con precaución: el auto puede entrar en modo de emergencia (sin potencia) de repente. Evita carretera y "
    "rebasar.",
    "Los sensores del acelerador o del pedal no coinciden o tienen caídas de señal.",
    ["Conector del cuerpo de aceleración o del pedal", "Cuerpo de aceleración sucio",
     "Sensor del pedal o del cuerpo gastado", "Cableado (alimentación de 5 V)"],
    [
        S(FACIL, "barrido", "Barrido del acelerador",
          "Con el switch en ON y el motor APAGADO, pisa el acelerador despacio hasta el fondo y suéltalo despacio. "
          "CoyoScan busca saltos o caídas en la señal.", ["CoyoScan"], 5, "$",
          "Motor apagado durante el barrido.", check=CHK_THROTTLE),
        S(FACIL, "conectores", "Revisar conectores del cuerpo de aceleración y del pedal",
          "Seguro puesto, sin pines verdes ni cables tensos.", ["Lámpara"], 15, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "limpiar", "Limpiar el cuerpo de aceleración",
          "Con el switch en OFF, quita la manguera de admisión y limpia el carbón de la mariposa con un trapo y "
          "limpiador. Después puede requerir reaprendizaje de ralentí.",
          ["Limpiador de cuerpo de aceleración", "Trapo"], 30, "$",
          "Switch en OFF: en acelerador electrónico la mariposa puede moverse sola y prensar los dedos."),
        S(INTERMEDIO, "alimentacion", "Medir alimentación de 5 V y tierra",
          "En el conector con el switch en ON debe haber 5 V de referencia y buena tierra.", ["Multímetro"], 30, "$"),
        _step_workshop("cambio", "Cambiar cuerpo de aceleración o pedal",
                       "Según qué sensor falla. Después se hace el aprendizaje de la mariposa.", 90, "$$$"),
    ],
))

_add(Guide(
    "ralenti", "Control de ralentí", "Admisión", MEDIA,
    "Sí, con precaución: el motor podría apagarse al detenerte.",
    "La computadora no logra mantener las RPM correctas en ralentí.",
    ["Cuerpo de aceleración sucio", "Fuga de vacío", "Válvula IAC (autos con cable)", "Falta de reaprendizaje"],
    [
        S(FACIL, "vacio", "Revisar fugas de vacío", "Silbidos, mangueras sueltas o rotas.", ["Lámpara"], 15, "$",
          "Cuidado con la banda y el ventilador con el motor encendido."),
        S(FACIL, "ajustes", "Revisar ajustes de combustible en ralentí", "Un ajuste alto en ralentí indica fuga.",
          ["CoyoScan"], 5, "$", check=CHK_TRIMS),
        S(INTERMEDIO, "limpiar", "Limpiar cuerpo de aceleración / válvula IAC",
          "Con el switch en OFF, quita la manguera de admisión y limpia el carbón de la mariposa (y de la válvula IAC si "
          "tiene) con limpiador y un trapo.",
          ["Limpiador", "Trapo"], 30, "$", "Switch en OFF."),
        S(INTERMEDIO, "reaprendizaje", "Hacer el reaprendizaje de ralentí",
          "Cada marca tiene su procedimiento (por ejemplo Nissan: secuencia de pedal y switch). Consulta el manual.",
          ["Manual del auto"], 20, "$"),
        _step_workshop("iac", "Cambiar válvula IAC o cuerpo de aceleración",
                       "Si limpio y con reaprendizaje el ralentí sigue mal, se cambia la pieza.", 90, "$$"),
    ],
))

_add(Guide(
    "vvt", "Distribución variable (VVT)", "Motor", MEDIA,
    "Sí, con precaución: puede perder potencia o tener ralentí irregular. Si hace ruido de 'cascabel' al arrancar, "
    "revísalo pronto.",
    "La computadora no logra controlar la posición del árbol de levas. El VVT funciona con presión de aceite, así que "
    "el aceite es lo primero.",
    ["Aceite bajo, sucio o de viscosidad incorrecta", "Solenoide VVT o su filtro de malla",
     "Cadena de distribución estirada", "Engrane VVT (actuador)"],
    [
        S(FACIL, "aceite", "Revisar nivel y estado del aceite",
          "Nivel entre las marcas y aceite no negro ni espeso.", ["Trapo"], 5, "$", "Motor apagado."),
        S(FACIL, "cambio_aceite", "Cambio de aceite y filtro con la viscosidad correcta",
          "Usa exactamente la viscosidad del manual (por ejemplo 0W-20). Después borra y verifica.",
          ["Aceite", "Filtro", "Llaves"], 45, "$$", "Aceite caliente quema: espera a que se entibie."),
        S(INTERMEDIO, "solenoide", "Revisar el solenoide VVT",
          "Revisa el conector y mide la resistencia (suele ser 6-13 Ω). Algunos tienen una mallita que se tapa.",
          ["Multímetro", "Llaves"], 60, "$$", "Motor frío."),
        _step_workshop("distribucion", "Revisar cadena, tensor y engrane VVT",
                       "Si el aceite y el solenoide están bien, el taller revisa la distribución.", 480, "$$$"),
    ],
))

_add(Guide(
    "ckp_cmp", "Sensores del cigüeñal / árbol de levas (CKP / CMP)", "Motor", ALTA,
    "Con precaución: el motor puede apagarse en marcha o no arrancar. Evita carretera.",
    "La computadora pierde la señal de posición del cigüeñal o del árbol de levas, o no coinciden entre sí.",
    ["Conector del sensor", "Sensor dañado", "Cableado", "Distribución brincada (si no coinciden)",
     "Rueda reluctora dañada"],
    [
        S(FACIL, "conector", "Revisar el conector del sensor", "Busca aceite dentro del conector o cables rozados.",
          ["Lámpara"], 15, "$", SEGURIDAD_MOTOR),
        _step_clear_verify(),
        S(INTERMEDIO, "medir", "Medir el sensor y su cableado",
          "Según el tipo (inductivo o Hall), mide resistencia o la señal con multímetro/punta lógica.",
          ["Multímetro"], 45, "$"),
        S(INTERMEDIO, "cambio", "Cambiar el sensor", "Usa sensor de buena calidad; aprieta el tornillo con cuidado.",
          ["Llaves"], 60, "$$", SEGURIDAD_MOTOR),
        _step_workshop("distribucion", "Revisar sincronización de la distribución",
                       "Si los códigos indican correlación (P0016-P0019), el taller revisa si la distribución brincó.",
                       300, "$$$"),
    ],
))

_add(Guide(
    "detonacion", "Sensor de detonación (cascabeleo)", "Motor", BAJA,
    "Sí. La computadora atrasa el tiempo para proteger el motor: puede perder algo de potencia.",
    "Falla en el sensor que detecta el golpeteo del motor.",
    ["Gasolina de octanaje menor al recomendado", "Conector o cable del sensor", "Sensor dañado o mal apretado"],
    [
        S(FACIL, "gasolina", "Usar la gasolina recomendada",
          "Si el manual pide Premium, úsala. Carga un tanque completo y verifica.", [], 5, "$"),
        S(FACIL, "conector", "Revisar el conector del sensor",
          "El sensor de detonación está en el bloque del motor, a veces bajo el múltiple de admisión. Revisa el "
          "conector y el cable hasta donde se alcance.", ["Lámpara"], 15, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "torque", "Revisar el apriete o cambiar el sensor",
          "El sensor debe ir apretado al torque del manual; flojo o muy apretado lee mal.", ["Torquímetro"], 90, "$$",
          "Motor frío."),
        _step_workshop("carbon", "Revisar carbonización o sobrecalentamiento",
                       "Si hay cascabeleo real con gasolina correcta, el taller revisa carbón en cámaras y enfriamiento.",
                       180, "$$$"),
    ],
))

_add(Guide(
    "ventilador", "Ventilador del radiador", "Enfriamiento", ALTA,
    "Con precaución: vigila la aguja de temperatura; en tráfico lento puede sobrecalentarse.",
    "Falla en el control o en el circuito del ventilador del radiador.",
    ["Fusible o relé del ventilador", "Motor del ventilador", "Conector", "Sensor de temperatura"],
    [
        S(FACIL, "prueba_ac", "Ver si el ventilador enciende con el A/C",
          "Enciende el motor y el A/C: en la mayoría de los autos el ventilador debe girar.", [], 5, "$",
          "Manos lejos del ventilador."),
        S(FACIL, "fusible_rele", "Revisar fusible y relé del ventilador",
          "Intercambia el relé con otro igual de la caja.", ["Pinzas para fusibles"], 15, "$", SEGURIDAD_MOTOR,
          "Fusible y relé FAN / RDTR FAN / COOLING FAN en la caja del motor."),
        S(INTERMEDIO, "motor", "Probar el motor del ventilador directo",
          "Con el conector suelto, alimenta el motor con 12 V y tierra (con fusible en línea): debe girar firme.",
          ["Cables con caimanes y fusible en línea"], 30, "$",
          "Puede arrancar de golpe: manos lejos. Usa fusible para no quemar cables."),
        S(INTERMEDIO, "sensor", "Revisar el sensor de temperatura",
          "Si el sensor marca menos temperatura de la real, la computadora no manda encender el ventilador. La curva de "
          "calentamiento lo revisa.", ["CoyoScan"], 15, "$", check=CHK_WARMUP),
        _step_workshop("modulo", "Revisar módulo del ventilador y cableado",
                       "Si el motor del ventilador funciona directo pero no enciende solo, el taller revisa el módulo o "
                       "relé de control y el cableado.", 120, "$$$"),
    ],
))

_add(Guide(
    "vss", "Sensor de velocidad del vehículo", "Transmisión", MEDIA,
    "Sí, con precaución: el velocímetro, los cambios de la transmisión o el control de crucero pueden fallar.",
    "La computadora no recibe una señal correcta de velocidad.",
    ["Conector del sensor", "Sensor de velocidad", "Sensores de rueda del ABS (en autos modernos)", "Cableado"],
    [
        S(FACIL, "velocimetro", "Revisar si funciona el velocímetro",
          "Si el velocímetro no se mueve, el problema está en la señal de velocidad.", [], 5, "$"),
        S(FACIL, "conector", "Revisar el conector del sensor",
          "El sensor de velocidad suele estar en la transmisión. Revisa que el conector esté firme y sin aceite.",
          ["Lámpara"], 15, "$", SEGURIDAD_MOTOR),
        S(INTERMEDIO, "abs", "Revisar códigos del ABS",
          "En muchos autos la velocidad viene de los sensores de rueda: escanea el módulo ABS en 'Módulos'.",
          ["CoyoScan"], 10, "$"),
        _step_workshop("sensor", "Cambiar el sensor de velocidad",
                       "Si el sensor no da señal con buen conector y cableado, se cambia.", 90, "$$"),
    ],
))

_add(Guide(
    "transmision", "Transmisión", "Transmisión", MEDIA,
    "Con precaución: si los cambios son bruscos, patina o entra en modo de emergencia (se queda en una velocidad), "
    "maneja despacio al taller.",
    "La transmisión o su computadora registró una falla. P0700 solo avisa que hay un código en la computadora de la "
    "transmisión: hay que leerlo en 'Módulos'.",
    ["Nivel o estado del aceite de transmisión", "Solenoides de cambio", "Sensores de velocidad de la transmisión",
     "Conectores", "Desgaste interno"],
    [
        S(FACIL, "leer_tcm", "Leer los códigos del módulo de transmisión",
          "Ve a 'Módulos' y lee el módulo de transmisión (TCM) para saber la falla exacta.", ["CoyoScan"], 10, "$"),
        S(FACIL, "nivel", "Revisar nivel y estado del aceite de transmisión",
          "Sigue el procedimiento del manual (muchos autos: motor encendido, caliente, en P). Aceite quemado (negro "
          "con olor a quemado) es mala señal.", ["Trapo"], 10, "$",
          "Con el motor encendido, cuidado con partes en movimiento y el escape."),
        S(INTERMEDIO, "conectores", "Revisar conectores de la transmisión",
          "Revisa los conectores sobre la transmisión y el de la computadora de transmisión: firmes, sin aceite ni "
          "sulfato.", ["Lámpara"], 30, "$",
          SEGURIDAD_MOTOR),
        S(INTERMEDIO, "cambio_aceite", "Cambio de aceite de transmisión (tipo correcto)",
          "Usa EXACTAMENTE el aceite que indica el manual (ATF o CVT específico).", ["Aceite", "Llaves"], 90, "$$"),
        _step_workshop("taller", "Diagnóstico en taller de transmisiones",
                       "Con el código exacto del módulo de transmisión, un taller especializado revisa solenoides, presión "
                       "de línea y desgaste interno.", 240, "$$$"),
    ],
))

# ============================================================================ chasis y carrocería
_add(Guide(
    "abs", "Frenos ABS / control de estabilidad", "Chasis", MEDIA,
    "Sí, con precaución: los frenos normales funcionan, pero sin ABS ni control de estabilidad. Deja más distancia "
    "y evita frenar fuerte en piso mojado.",
    "El módulo ABS registró una falla, casi siempre en un sensor de velocidad de rueda o su cable.",
    ["Sensor de rueda sucio o dañado", "Cable del sensor rozado", "Anillo reluctor oxidado o roto",
     "Nivel de líquido de frenos", "Módulo o bomba ABS"],
    [
        S(FACIL, "leer", "Leer el código exacto del módulo ABS",
          "En 'Módulos' lee el ABS: el código dice qué rueda o qué componente falla.", ["CoyoScan"], 10, "$"),
        S(FACIL, "liquido", "Revisar el nivel de líquido de frenos",
          "Debe estar entre MIN y MAX. Si baja seguido, hay fuga o balatas gastadas.", [], 5, "$",
          "El líquido de frenos daña la pintura y los ojos."),
        S(FACIL, "visual", "Revisar el sensor y el cable de la rueda indicada",
          "Mira detrás de la rueda: cable rozado, conector suelto o sensor lleno de lodo/óxido.", ["Lámpara"], 20, "$",
          "Auto en piso plano, freno de mano y calzas. Nunca te metas bajo un auto sostenido solo con el gato."),
        S(INTERMEDIO, "resistencia", "Medir el sensor de rueda",
          "Compara la resistencia o la señal con el sensor de la rueda opuesta.", ["Multímetro"], 45, "$"),
        S(INTERMEDIO, "reluctor", "Revisar el anillo reluctor", "Dientes rotos u óxido en el anillo de la flecha o "
          "maza.", ["Lámpara", "Gato y torres"], 60, "$$", "Usa torres de seguridad, no solo el gato."),
        _step_workshop("modulo", "Revisar módulo o unidad hidráulica ABS",
                       "Frenos: si no estás seguro, llévalo a un taller.", 180, "$$$"),
    ],
))

_add(Guide(
    "airbag", "Bolsas de aire (SRS)", "Seguridad", ALTA,
    "Sí, pero las bolsas de aire podrían NO abrirse en un choque. Atiéndelo pronto.",
    "El módulo de bolsas de aire registró una falla. Por seguridad, CoyoScan solo guía revisiones sin tocar "
    "componentes: la reparación debe hacerla un taller.",
    ["Conector bajo los asientos delanteros (pretensores, sensor del asiento)", "Clockspring (resorte del volante)",
     "Voltaje bajo de la batería", "Sensor de impacto o módulo"],
    [
        S(FACIL, "leer", "Leer el código exacto del módulo de airbag",
          "En 'Módulos' lee el módulo de bolsas de aire (SRS) para saber qué componente falla.", ["CoyoScan"], 10, "$"),
        S(FACIL, "bateria", "Revisar batería y carga",
          "Un voltaje bajo deja códigos guardados en el módulo de airbag.", ["CoyoScan"], 5, "$", check=CHK_BATTERY),
        S(FACIL, "mirar", "Mirar (sin tocar) bajo los asientos delanteros",
          "Solo observa si algún conector amarillo quedó suelto o un cable jalado (por ejemplo, por mover el asiento "
          "o algo en el piso). NO lo conectes ni lo desconectes tú.", ["Lámpara"], 5, "$",
          "No manipules conectores amarillos, bolsas, pretensores ni el clockspring. Un error puede disparar la "
          "bolsa (lesiones graves) o dejarla sin funcionar."),
        _step_workshop("taller", "Diagnóstico en taller especializado en SRS",
                       "La revisión y cambio de componentes de bolsas de aire debe hacerla un técnico con el procedimiento "
                       "del fabricante (batería desconectada y tiempo de espera).", 120, "$$$",
                       "No intentes reparar el sistema de bolsas de aire por tu cuenta."),
    ],
))

# ============================================================================ genérica
_add(Guide(
    "generica", "Falla sin guía específica", "General", MEDIA,
    "Depende del sistema. Si el auto se siente raro (pierde potencia, se calienta, frena distinto), maneja lo mínimo.",
    "No hay una guía específica para este código. Estos pasos generales ayudan a confirmar si la falla está activa y "
    "a encontrar el componente.",
    ["Conector o cableado del componente indicado", "Fusible del sistema", "Componente dañado"],
    [
        S(FACIL, "descripcion", "Leer la descripción y el freeze frame",
          "La descripción dice qué componente o circuito falla. El freeze frame (si existe) muestra en qué condiciones "
          "pasó: motor frío o caliente, velocidad, carga.", ["CoyoScan"], 5, "$"),
        _step_clear_verify(),
        S(FACIL, "fusibles", "Revisar conectores y fusibles del sistema",
          "Busca el componente que dice el código, revisa su conector y el fusible del sistema.",
          ["Lámpara", "Pinzas para fusibles"], 20, "$", SEGURIDAD_MOTOR,
          "Revisa la tapa de la caja de fusibles: el nombre del sistema suele venir impreso."),
        S(INTERMEDIO, "buscar", "Buscar el código para tu modelo",
          "Usa 'Buscar en la web' en 'Códigos de falla' con marca, modelo y año: muchos códigos tienen causas "
          "conocidas por modelo (boletines técnicos).", [], 20, "$"),
        _step_workshop("taller", "Diagnóstico en taller", "Con la información reunida, un taller puede ir directo.",
                       120, "$$"),
    ],
))

# Fallas sin código que genera el análisis
NO_CODE_FAULTS = {
    "VOLTAJE_BAJO": ("bateria", "Voltaje bajo de la batería"),
    "VOLTAJE_ALTO": ("bateria", "Voltaje de carga muy alto"),
    "SOBRECALENTAMIENTO": ("sobrecalentamiento", "Temperatura del motor alta"),
}


# ---------------------------------------------------------------------------- código -> guía
def _code_key(code: str):
    code = (code or "").upper().strip()
    if len(code) < 5 or code[0] not in "PCBU":
        return None
    try:
        return code[0], int(code[1:5], 16)
    except ValueError:
        return None


# (letra, desde, hasta, guía) — el primer rango que coincide gana
_RANGES = [
    ("P", 0x0010, 0x0015, "vvt"), ("P", 0x0016, 0x0019, "ckp_cmp"), ("P", 0x0020, 0x0025, "vvt"),
    ("P", 0x0030, 0x0064, "o2_calentador"),
    ("P", 0x0068, 0x0068, "maf"), ("P", 0x0070, 0x0074, "temp_sensores"),
    ("P", 0x0087, 0x0093, "bomba_combustible"),
    ("P", 0x0100, 0x0104, "maf"), ("P", 0x0105, 0x0109, "map"),
    ("P", 0x0110, 0x0119, "temp_sensores"), ("P", 0x0120, 0x0124, "acelerador"),
    ("P", 0x0125, 0x0125, "termostato"), ("P", 0x0128, 0x0128, "termostato"),
    ("P", 0x0135, 0x0135, "o2_calentador"), ("P", 0x0141, 0x0141, "o2_calentador"),
    ("P", 0x0155, 0x0155, "o2_calentador"), ("P", 0x0161, 0x0161, "o2_calentador"),
    ("P", 0x0130, 0x0167, "o2_senal"),
    ("P", 0x0171, 0x0171, "mezcla_pobre"), ("P", 0x0172, 0x0172, "mezcla_rica"),
    ("P", 0x0174, 0x0174, "mezcla_pobre"), ("P", 0x0175, 0x0175, "mezcla_rica"),
    ("P", 0x0200, 0x0212, "inyectores"), ("P", 0x0217, 0x0217, "sobrecalentamiento"),
    ("P", 0x0220, 0x0229, "acelerador"), ("P", 0x0230, 0x0232, "bomba_combustible"),
    ("P", 0x0261, 0x0296, "inyectores"),
    ("P", 0x0300, 0x0312, "fallas_encendido"), ("P", 0x0325, 0x0334, "detonacion"),
    ("P", 0x0335, 0x0349, "ckp_cmp"), ("P", 0x0350, 0x0362, "bobinas"), ("P", 0x0365, 0x0369, "ckp_cmp"),
    ("P", 0x0400, 0x0409, "egr"), ("P", 0x0420, 0x0434, "catalizador"),
    ("P", 0x0440, 0x0440, "evap_fuga"), ("P", 0x0442, 0x0442, "evap_fuga"),
    ("P", 0x0455, 0x0457, "evap_fuga"), ("P", 0x0441, 0x0459, "evap_circuito"),
    ("P", 0x0480, 0x0485, "ventilador"), ("P", 0x0486, 0x0489, "egr"), ("P", 0x0496, 0x0497, "evap_circuito"),
    ("P", 0x0500, 0x0503, "vss"), ("P", 0x0505, 0x0509, "ralenti"),
    ("P", 0x0520, 0x0524, "presion_aceite"),
    ("P", 0x0560, 0x0563, "bateria"), ("P", 0x0620, 0x0625, "bateria"),
    ("P", 0x0627, 0x0629, "bomba_combustible"), ("P", 0x0691, 0x0694, "ventilador"),
    ("P", 0x0700, 0x0799, "transmision"), ("P", 0x0A00, 0x0AFF, "generica"),
    ("P", 0x2096, 0x2099, "o2_senal"),
    ("P", 0x2100, 0x2119, "acelerador"), ("P", 0x2135, 0x2138, "acelerador"),
    ("P", 0x2177, 0x2177, "mezcla_pobre"), ("P", 0x2178, 0x2178, "mezcla_rica"),
    ("P", 0x2179, 0x2179, "mezcla_pobre"), ("P", 0x2180, 0x2180, "mezcla_rica"),
    ("P", 0x2187, 0x2187, "mezcla_pobre"), ("P", 0x2188, 0x2188, "mezcla_rica"),
    ("P", 0x2189, 0x2189, "mezcla_pobre"), ("P", 0x2190, 0x2190, "mezcla_rica"),
    ("P", 0x2195, 0x2199, "o2_senal"), ("P", 0x2270, 0x2273, "o2_senal"),
    ("B", 0x0000, 0x00FF, "airbag"),
]


def guide_for_code(code: str) -> Guide:
    """Guía que corresponde al código (P/C/B/U). Si no hay una específica, la genérica."""
    key = _code_key(code)
    if key is None:
        return GUIDES["generica"]
    letter, num = key
    if letter == "U":
        return GUIDES["comunicacion_u"]
    if letter == "C":
        return GUIDES["abs"]
    for lt, lo, hi, g in _RANGES:
        if lt == letter and lo <= num <= hi:
            return GUIDES[g]
    return GUIDES["generica"]


# ---------------------------------------------------------------------------- prioridad y dependencias
# Menor número = se atiende primero
PRIORITY = {
    "bateria": 0, "sobrecalentamiento": 1, "presion_aceite": 1, "comunicacion_u": 2, "ckp_cmp": 3,
    "bomba_combustible": 4, "acelerador": 4, "ventilador": 4, "maf": 5, "map": 5, "temp_sensores": 5,
    "mezcla_pobre": 6, "mezcla_rica": 6, "vvt": 6, "bobinas": 7, "inyectores": 7, "fallas_encendido": 8,
    "ralenti": 8, "o2_calentador": 9, "o2_senal": 9, "detonacion": 9, "termostato": 9, "egr": 10,
    "catalizador": 11, "evap_circuito": 12, "evap_fuga": 12, "vss": 10, "transmision": 10, "abs": 10,
    "airbag": 10, "generica": 13,
}

# guía -> guías que conviene resolver ANTES (si están presentes)
DEPENDS = {
    "comunicacion_u": ["bateria"],
    "abs": ["bateria", "comunicacion_u"],
    "airbag": ["bateria", "comunicacion_u"],
    "transmision": ["bateria", "comunicacion_u", "vss"],
    "mezcla_pobre": ["maf", "map", "bomba_combustible"],
    "mezcla_rica": ["maf", "map", "temp_sensores"],
    "fallas_encendido": ["bateria", "mezcla_pobre", "mezcla_rica", "bobinas", "inyectores", "ckp_cmp", "vvt"],
    "o2_senal": ["mezcla_pobre", "mezcla_rica", "o2_calentador"],
    "catalizador": ["fallas_encendido", "mezcla_pobre", "mezcla_rica", "o2_senal", "o2_calentador"],
    "ralenti": ["mezcla_pobre", "acelerador"],
    "termostato": ["temp_sensores"],
    "ventilador": ["temp_sensores"],
    "sobrecalentamiento": ["ventilador"],
    "detonacion": ["sobrecalentamiento"],
}
