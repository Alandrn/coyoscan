# CoyoScan (ELM327 / Veepeak VP11)

Escáner OBD-II de escritorio para Windows en Python + PySide6.

## Instalación

```bat
cd obd_scanner
python -m pip install -r requirements.txt
python main.py
```

Probar sin coche: `python main.py --sim` (o elige "Simulador" en el combo de puertos).

Ejecutable: `build_exe.bat` (PyInstaller) → `dist\CoyoScan\CoyoScan.exe`.

## Conectar el Veepeak VP11 en Windows

1. Conecta el VP11 al puerto OBD y pon el encendido en ON.
2. Windows → Configuración → Bluetooth → Agregar dispositivo → `VEEPEAK` (PIN `1234` o `0000`).
3. Configuración → Bluetooth → Más opciones de Bluetooth → pestaña **Puertos COM**: anota el puerto **Saliente** (Outgoing), p. ej. `COM5`.
4. En la app elige ese COM y presiona **Conectar**. Protocolo "0 - Automático" (si falla, la app prueba todos uno por uno).

## Funciones

| Pestaña | Qué hace |
|---|---|
| Resumen | VIN, protocolo, voltaje, norma OBD, combustible, calibraciones (CALID/CVN), MIL, DTC y readiness en un clic |
| Tablero | RPM, velocidad, temperaturas, combustible, batería, carga, acelerador y MAF en tiempo real, estilo cuadro de instrumentos |
| Códigos de falla | Modos 03 / 07 / 0A (almacenados, pendientes, permanentes), borrado (Modo 04), búsqueda web del código |
| Datos en vivo | Todos los PIDs soportados, mín/máx, hasta 6 gráficas simultáneas, grabación CSV. En CAN agrupa hasta 6 PIDs por petición |
| Monitores | Readiness (gasolina y diésel) por ECU |
| Freeze frame | Instantánea del Modo 02 del DTC que la generó |
| Modo 06 | Resultados de pruebas de monitores con escalado UAS y PASA/FALLA |
| Módulos | Escaneo UDS/KWP2000 de ECUs (ABS, Airbag, BCM, TCM...) con presets por marca, barrido 11/29 bits, identificación (DIDs F1xx), DTC con subtipo FTB y estado, borrado por módulo |
| Terminal | Comandos AT / hex crudos con confirmación para servicios que escriben en la ECU |
| Historial | Autos escaneados, cada escaneo guardado automáticamente, comparativa con lecturas anteriores, exportación PDF |

Datos de la app (historial, logs, clave de IA): `%APPDATA%\CoyoScan` (desde la v2; la carpeta anterior `%APPDATA%\OBDScanner` se copia sola la primera vez y queda como respaldo).

Descripciones de códigos de marca: agrega líneas `CODIGO;Descripción` a `dtc_extra.csv`.

## Limitaciones (honestas)

- **ELM327 + OBD genérico** cubre lo que exige la norma: motor/emisiones. Lo "profesional" (ABS, airbag, carrocería) depende de direcciones y DIDs de cada fabricante; el tab Módulos lo intenta con UDS estándar y funciona en muchos CAN 2008+, pero no en todos.
- Vehículos no CAN (J1850 / ISO 9141 / KWP en línea K) solo tienen OBD genérico en esta app.
- Funciones bidireccionales (pruebas de actuadores, codificación, reprogramación) **no** se incluyen: requieren protocolos y accesos de seguridad propietarios y pueden dañar módulos.
- El VP11 es Bluetooth clásico (SPP): no funciona en iPhone; en PC funciona como puerto COM.

## Estructura

```
core/transport.py   COM, TCP y simulador
core/elm327.py      Inicialización, envío de comandos, direccionamiento CAN, control de flujo
core/parser.py      Parser CAN 11/29 bits, ISO-TP multi-trama y protocolos anteriores
core/pids.py        Definiciones y decodificación de PIDs (Modo 01/02)
core/dtc.py         Decodificación de DTC OBD/UDS/KWP; core/dtc_db.py base en español
core/mode06.py      Modo 06 (MID/TID/UAS)
core/uds.py         Escaneo de módulos UDS/KWP2000
core/scanner.py     Operaciones de diagnóstico de alto nivel
core/simulator.py   Vehículo simulado (motor, TCM, ABS, airbag, BCM)
core/storage.py     Historial SQLite (vehículos y escaneos)
core/compare.py     Comparativa entre dos escaneos del mismo vehículo
ui/                 Interfaz PySide6 (hilo de trabajo + páginas); ui/theme.py = colores y estilos
tools/capturas.py   Capturas de cada página con el simulador
tests/test_core.py  python -m unittest discover -s tests -v
```
