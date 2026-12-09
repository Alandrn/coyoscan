# Cambios de CoyoScan

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y
[versionado semántico](https://semver.org/lang/es/): `MAYOR.MENOR.PARCHE`.

- **PARCHE** (1.0.**1**): corrección de errores, sin funciones nuevas.
- **MENOR** (1.**1**.0): funciones nuevas que no rompen lo que ya existe.
- **MAYOR** (**2**.0.0): cambios grandes que rompen compatibilidad (por ejemplo, el formato del historial).

## [Sin publicar]

## [2.0.0] - 2026-12-09

### Agregado
- Simulador con escenarios de falla elegibles desde la lista de puertos ("Simulador: …"): mezcla pobre por fuga
  de vacío, falla de encendido en un cilindro, termostato abierto, batería/alternador débil con códigos U,
  catalizador gastado, sensor del acelerador con caídas y sin fallas. Cada uno con un VIN de ejemplo válido.
  Las fallas activas vuelven como pendientes tras borrar; sensor O2 delantero (PID 14) y trasero (PID 15).
- Validación del dígito verificador del VIN (`core/vehicles.py`).
- Pantalla de inicio (splash) con el logo, y logo en el encabezado del reporte PDF. Sin el archivo del logo
  la app y el reporte funcionan igual.
- `main.py --sim <escenario>` para abrir directo un escenario del simulador.
- **Identificación por VIN con la NHTSA** (API gratuita vPIC): marca, modelo, año, cilindrada, cilindros, motor y
  combustible en español. Se consulta sola en segundo plano (hilo de red propio, separado del ELM327) y se
  guarda en caché; sin internet o si la NHTSA no conoce el VIN, se usan los datos offline (WMI + año).
- Aviso cuando el dígito verificador del VIN no coincide.
- "Capturar / corregir": escribir el VIN de autos que no lo reportan y corregir marca, modelo, año, cilindrada,
  cilindros, combustible y motor. Lo capturado tiene prioridad y se guarda por VIN.
- "Buscar recalls": llamados a revisión de la NHTSA para el modelo.
- Si la NHTSA identifica la marca, se elige sola la lista de módulos de esa marca.
- Base de datos v2: tablas `vehicle_data` (caché, correcciones, progreso) y `repairs` (historial de reparaciones).
- **Reparación paso a paso** (nueva sección de Diagnóstico guiado): "Analizar fallas" junta los códigos OBD
  (almacenados, pendientes, permanentes), los de Módulos y fallas sin código (voltaje bajo/alto, sobrecalentamiento),
  con evidencia del freeze frame y del Modo 06.
- 31 guías de reparación (batería, códigos U, mezcla pobre/rica, fallas de encendido, bobinas, inyectores, O2,
  catalizador, EVAP, EGR, MAF, MAP, temperatura, termostato, sobrecalentamiento, aceite, acelerador, ralentí, VVT,
  CKP/CMP, detonación, ventilador, velocidad, transmisión, ABS, airbag y genérica). Cada una con gravedad,
  "¿Puedo manejar?", explicación, causas y pasos de Fácil a Difícil con herramientas, tiempo, costo ($/$$/$$$),
  advertencias de seguridad y pista de fusibles/relés.
- Los pasos se desbloquean en orden con "No lo solucionó → siguiente paso"; "Esto lo solucionó", "Reabrir (la falla
  regresó)", notas por paso y recomendación de taller cuando se acaban los pasos.
- Prioridad entre fallas ("Primero resuelve X": batería antes que códigos U; mezcla y encendido antes que
  catalizador). Aviso si una falla solucionada vuelve a aparecer en un escaneo.
- El avance se guarda por VIN y cada resultado queda en el historial de reparaciones.
- **Verificaciones automáticas** (menú "Verificaciones" y botón en los pasos que las usan), guiadas fase por fase
  en el hilo del ELM327: batería y carga (motor apagado y encendido), ajustes de combustible en ralentí y a 2500 RPM
  (distingue fuga de vacío de falta de gasolina/MAF), contadores de fallas por cilindro (Modo 06), sensores de
  oxígeno delantero y trasero (catalizador), MAF contra la cilindrada, MAP contra la barométrica, curva de
  calentamiento (termostato), barrido del acelerador y **"Borrar códigos y verificar"** (Modo 04 y servicio 0x14 en
  los módulos con códigos, vuelve a leer y dice si la falla regresó). El resultado se guarda como evidencia de la
  falla y en la sesión.
- **Diagramas de fusibles** por vehículo (Funciones del vehículo y pasos que mencionan fusibles): agrega fotos de la
  tapa de la caja o el PDF del manual; se guarda una copia en la carpeta de datos y se ven con zoom (rueda del mouse,
  arrastrar, páginas del PDF). "Buscar manual en internet" abre el navegador; no se descarga nada.
- El reporte PDF incluye la **reparación paso a paso** (estado de cada falla, evidencia, pasos hechos con notas,
  siguiente paso y recomendación de taller) y las **verificaciones automáticas**.
- La IA recibe el checkout, las verificaciones y los datos del motor (cilindrada, cilindros, combustible). Nuevas
  reglas: respetar el orden de los pasos y las dependencias, separar lo medido de lo sugerido, no inventar
  mediciones ni valores de fábrica, y nunca recomendar manipular bolsas de aire ni reprogramar computadoras.
- Botón **"Explicar este paso con IA"** en el paso actual de cada falla.

### Cambiado
- Simulador: MAF y MAP coherentes con un motor de 1.6 L para que la verificación del MAF tenga sentido.
- **Carpeta de datos `%APPDATA%\CoyoScan`.** En el primer arranque se copia `%APPDATA%\OBDScanner`
  (historial, clave de IA, registros); la carpeta anterior queda intacta como respaldo. Si la copia falla,
  se sigue usando la anterior y se reintenta en el siguiente arranque.

### Corregido
- Borrar códigos (OBD y de módulo) ahora avisa claramente si hubo un error de comunicación; antes el error
  solo aparecía en la barra de estado y podía parecer que sí se borraron.
- La prueba de motor avisa y pide repetir si no se mantuvieron las ~2500 RPM el tiempo suficiente, en lugar
  de analizar con pocos datos.

## [1.0.1] - 2026-12-09

### Agregado
- Registro de errores en `%APPDATA%\OBDScanner\coyoscan.log` (rota a 1 MB, 3 copias). Antes, en el `.exe`
  los errores internos se perdían porque no hay consola; ahora sirven para diagnosticar fallas con el auto real.
- Configuración de análisis estático (`ruff.toml`) y `requirements-dev.txt` con Ruff y Bandit.

### Corregido
- Los `except Exception: pass` que ocultaban errores ahora atrapan la excepción concreta
  (`OSError`, `TransportError`, `ELMError`…) y la anotan en el registro.
- Los PID que no se pueden decodificar quedan en el registro con sus bytes crudos.
- Anotaciones de tipo (`X | None`), imports sin uso o desordenados y otros avisos de Ruff (de 64 a 0).
- Bandit: 0 avisos (los 2 de `random` en el simulador eran falsos positivos y quedaron marcados).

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

[Sin publicar]: https://github.com/Alandrn/coyoscan/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/Alandrn/coyoscan/compare/v1.0.1...v2.0.0
[1.0.1]: https://github.com/Alandrn/coyoscan/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/Alandrn/coyoscan/releases/tag/v1.0.0
