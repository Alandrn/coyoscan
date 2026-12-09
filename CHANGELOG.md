# Cambios de CoyoScan

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y
[versionado semántico](https://semver.org/lang/es/): `MAYOR.MENOR.PARCHE`.

- **PARCHE** (1.0.**1**): corrección de errores, sin funciones nuevas.
- **MENOR** (1.**1**.0): funciones nuevas que no rompen lo que ya existe.
- **MAYOR** (**2**.0.0): cambios grandes que rompen compatibilidad (por ejemplo, el formato del historial).

## [Sin publicar]

## [1.0.0] - 2026-12-09

Primera versión en GitHub.

### Incluye
- Conexión con ELM327 / Veepeak VP11 (COM Bluetooth, TCP o simulador).
- Resumen, Diagnóstico guiado, Tablero en tiempo real, Códigos de falla (modos 03/07/0A y borrado),
  Datos en vivo, Monitores, Freeze frame, Modo 06, Módulos (UDS/KWP), Funciones del vehículo, Terminal e Historial.
- Identificación del vehículo por VIN, prueba de batería y de motor, batería HV del Nissan Leaf.
- Historial en SQLite con comparativa entre escaneos y reporte PDF.
- Asistente de diagnóstico con IA (Claude), con clave por usuario cifrada con DPAPI.
- Ejecutable para Windows con PyInstaller.

[Sin publicar]: https://github.com/Alandrn/coyoscan/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/Alandrn/coyoscan/releases/tag/v1.0.0
