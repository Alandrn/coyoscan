# CoyoScan — contexto para Claude Code

Escáner OBD-II de escritorio (Windows) en Python 3.14 + PySide6 + pyqtgraph + pyserial, para adaptadores ELM327
(el usuario tiene un **Veepeak VP11 Bluetooth**, que en Windows aparece como puerto COM "Saliente").
Interfaz y textos en **español**. El usuario habla español y no es experto en mecánica.

**El proyecto ya fue revisado, rediseñado y probado con el simulador. No hace falta volver a evaluarlo:
ir directo a la tarea que se pida** (normalmente, problemas encontrados al probar en un auto real).

## Comandos

```bat
.venv\Scripts\python main.py --sim [escenario]     :: app con vehículo simulado (escenarios: core/simulator.py)
.venv\Scripts\python -m unittest discover -s tests :: pruebas (núcleo, escenarios, VIN, checkout, verificaciones, fusibles, IA)
.venv\Scripts\python tools\capturas.py <carpeta>   :: PNG de cada página con el simulador (historial temporal)
build_exe.bat                                       :: genera dist\CoyoScan\CoyoScan.exe (PyInstaller)
.venv\Scripts\python -m ruff check .               :: análisis estático (requirements-dev.txt), debe dar 0
.venv\Scripts\python -m bandit -r core ui main.py tools -q   :: seguridad, debe dar 0
```

- El entorno virtual `.venv` ya tiene las dependencias + pyinstaller + pillow.
- En el escritorio hay un acceso directo `CoyoScan.lnk` → `dist\CoyoScan\CoyoScan.exe`. **Tras cambiar código,
  recompilar con el comando de `build_exe.bat`** para que el acceso directo use la versión nueva
  (cerrar antes la app si está abierta: el exe bloquea la carpeta `dist`).
- Errores internos: `%APPDATA%\CoyoScan\coyoscan.log` (`core/logs.py`, se configura en `main()`). Cada módulo usa
  `log = logging.getLogger(__name__)`; no usar `except Exception: pass` sin registrar.
- Para revisar la UI, usar `tools/capturas.py` y leer los PNG, en vez de pedir capturas al usuario.
- Nunca correr pruebas que guarden en el historial real (`%APPDATA%\CoyoScan\historial.db`): usar APPDATA temporal
  como hace `tools/capturas.py`.

## Arquitectura

- `core/` — sin Qt. `transport.py` (COM/TCP/simulador) → `elm327.py` (init, protocolos, CAN) → `parser.py`
  (CAN 11/29 bits, ISO-TP) → `scanner.py` (operaciones de diagnóstico). `pids.py`, `dtc.py` + `dtc_db.py`
  (descripciones en español), `mode06.py`, `uds.py` (módulos ABS/SRS/BCM por UDS/KWP), `simulator.py`,
  `storage.py` (SQLite: vehículos + sesiones), `compare.py` (comparativa entre dos sesiones), `report.py` (HTML→PDF).
  Entrega 1: `vehicles.py` (VIN → marca/modelo/año + `PACKAGES` de funciones por marca), `insights.py` (explicación
  de DTC y reglas del diagnóstico guiado), `battery_test.py` (ATRV: reposo/arranque/ralentí/consumo), `leaf.py`
  (batería HV del Leaf 2011-2017: LBC 79B/7BB, servicio 0x21 grupos 01/02/04; el simulador lo emula).
- **v2 (2.0.0)**: `nhtsa.py` (vPIC DecodeVinValues + recalls con urllib, 10 s, solo https; `parse_*` probables sin
  red) → `vehicles.merge_vehicle` (offline + NHTSA + captura manual, la manual gana). `guides.py` (31 guías, pasos
  SIEMPRE Fácil→Intermedio→Difícil, `guide_for_code`, `PRIORITY`/`DEPENDS`), `checkout.py` (reúne fallas OBD
  03/07/0A + módulos + sin código; estado por falla: pasos bloqueados, solucionada, reabrir, sin resolver; `summary()`
  para PDF/IA), `checks.py` (verificaciones por fases que corren en el hilo del ELM; `analyze_*` puras y probadas),
  `fuses.py` (copias de fotos/PDF por vehículo en `%APPDATA%\CoyoScan\fusibles`).
- SQLite v2 (`PRAGMA user_version = 2`): `vehicle_data(vin, kind, data)` con kinds `nhtsa`, `manual`, `checkout`,
  `fuses` (autos sin VIN: clave `SIN-VIN-MARCA-MODELO-AÑO` para fusibles) y `repairs` (historial de reparaciones).
- Hilos: ELM327 solo en `ui/worker.py`; internet (NHTSA) en `ui/networker.py` (un hilo por consulta, resultado por
  señal Qt); IA en su propio hilo (`ui/tab_ai.py`).
- UI v2: `ui/tab_checkout.py` (2.ª sección de Diagnóstico guiado: "Reparación paso a paso"; índices de `seg`:
  0 análisis, 1 checkout, 2 motor, 3 batería, 4 IA), `ui/check_runner.py` (ventana de verificación; con el simulador
  cambia `sim.engine_on` según la fase), `ui/fuses_dialog.py` (visor con zoom, PDF con QtPdf).
- `ELM327.connect`: si en CAN 11/500 hay "NO DATA" (bus vivo) pero nadie responde 0100, conecta igual con
  `obd_generic=False` (para eléctricos sin OBD genérico).
- `ui/worker.py` — hilo único que habla con el ELM327. La UI envía trabajos con `worker.submit(fn, on_done=…)`.
  Datos en vivo: `worker.set_live(pids)` hace polling continuo y emite `live_data`.
  **No llamar `set_live` directamente**: usar `MainWindow.update_live()`, que une los PIDs que piden
  Datos en vivo y el Tablero.
- `ui/main_window.py` — barra lateral (logo, menú, tarjeta de conexión) + encabezado con chips (VIN, voltaje,
  estado) + `QStackedWidget` (`self.tabs`). El orden de páginas está en `PAGES`
  (Resumen, Diagnóstico guiado, Tablero, Códigos, Datos en vivo, Monitores, Freeze frame, Modo 06, Módulos,
  Funciones del vehículo, Terminal, Historial). Al cambiar el orden, actualizar los índices en `tools/capturas.py`.
- `ui/tab_guided.py` (análisis del escaneo, prueba de motor ralentí+2500 RPM, batería y carga) y `ui/tab_vehicle.py`
  (vehículo por VIN o elegido a mano + `LeafPanel`). Resultados en la sesión: `insights`, `engine_test`,
  `battery_test`, `ev_battery`, `vehicle`; se guardan con `MainWindow.persist_if_connected()` y salen en el PDF.
- `ui/theme.py` — paleta (acento `ACCENT` rojo-naranja del logo), QSS global, iconos (glifos de Segoe Fluent Icons),
  `set_variant(btn, "primary"|"danger"|"ghost")`, barra de título oscura. Cambiar colores aquí, no en cada pestaña.
- `ui/common.py` — `make_table`/`style_table`, `StatCard`, `hint_label`, colores RED/GREEN/AMBER.
- `ui/tab_dashboard.py` — tablero estilo cuadro de instrumentos (ArcGauge RPM/velocidad, MetricTile con zonas).
  Solo hace polling mientras la página está visible.
- `ui/tab_history.py` — autos escaneados, escaneos por vehículo, comparativa (`core/compare.py`) o reporte.
- Sesión: cada **Escaneo completo se guarda solo** en el historial (`MainWindow._persist_session`); "Guardar"
  actualiza esa misma sesión (`session_id`) con notas y el resumen de datos en vivo (`LiveTab.snapshot()`).
- Recursos: `ui.theme.resource_path()` funciona en desarrollo y dentro del exe (`sys._MEIPASS`); `assets/` se
  empaqueta con `--add-data "assets;assets"`.

## Estado y pendientes

- Hecho: app funcionando, nombre CoyoScan + logo (`assets/coyoscan.png/.ico`), interfaz moderna, panel de historial
  con comparativa, tablero en tiempo real, ejecutable + acceso directo.
- **Siguiente paso: pruebas en el vehículo real** con el VP11. Aún no se ha probado con hardware real; lo esperable
  son problemas de conexión/protocolo o PIDs que el auto no reporta. Para diagnosticar, pedir el contenido del panel
  **Tráfico ELM327** (barra lateral) y marca/modelo/año del auto.
- **IA hecha (2026-11-11)**: `core/ai.py` + `ui/tab_ai.py` (4.ª sección de Diagnóstico guiado; botón también en
  Historial). Modelo `claude-opus-5-5` (elegido por el usuario), effort `medium`, streaming en hilo propio (no el del
  ELM), `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`), caché automática. Contexto sin VIN (solo
  marca/modelo/año) + escaneo anterior. Clave por usuario cifrada con DPAPI en `%APPDATA%\CoyoScan\ia_clave.bin`
  (nunca incrustarla en el exe). Conversación guardada en la sesión (`ai`) y en el PDF. Pruebas sin red con cliente
  simulado (`tests/test_ai.py`): nunca llamar la API real en pruebas (cuesta saldo del usuario).
- Carpeta de datos: `%APPDATA%\CoyoScan` desde la v2. Al primer arranque se COPIA `%APPDATA%\OBDScanner` (queda como
  respaldo) en `core/storage.migrate_data_dir`.
- Autos sin VIN se agrupan como `SIN-VIN` en el historial.
- **Plan acordado (2026-11-10)**: entrega 1 HECHA (ver arriba, probada solo con simulador). Entrega 2: activaciones
  del Hyundai Kona 2021 con candados de seguridad (motor apagado/0 km/h/voltaje, confirmación, apagado automático).
  Después: Attitude (Mitsubishi), Fit, Spark, March (reaprendizaje de ralentí), TPMS solo donde aplique (Kona).
  **No inventar comandos de actuadores**: solo documentados, probarlos con el usuario en su auto y marcarlos verificados.
- Autos del usuario/familia: Honda Fit 2010, Dodge Attitude 2017, Hyundai Kona 2021 gasolina, Nissan Leaf 2016,
  Nissan March 2014, Fiat 500 2012, VW Jetta 2012, Chevrolet Spark 2015, Blazer 1998 y Caravan 2006 (J1850).
- Fuera de alcance: programar llaves/inmovilizador (desaconsejado al usuario).

## Control de versiones

- Repo: https://github.com/Alandrn/coyoscan (rama `main`, etiquetas `vMAYOR.MENOR.PARCHE`).
- Cada cambio terminado y probado (`unittest` en verde) = un commit en español que explique qué y por qué, y `git push`.
- Anotar cada cambio en `CHANGELOG.md` bajo **[Sin publicar]** (Agregado / Cambiado / Corregido).
- Al cerrar una versión (cuando el usuario lo pida): mover [Sin publicar] a la nueva versión con fecha, actualizar
  los enlaces del final, commit, `git tag -a vX.Y.Z` y `git push --tags`. Fallas → PARCHE; funciones nuevas → MENOR.
- No subir `.venv/`, `build/`, `dist/` ni datos de `%APPDATA%` (ya están en `.gitignore`).
