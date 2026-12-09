"""
Explicación del diagnóstico con Claude (API de Anthropic). Sin Qt.

- build_context(session, previous): texto con los datos del escaneo (sin el VIN completo).
- AiConversation: conversación con streaming y preguntas de seguimiento.
- save_api_key / load_api_key: la clave se guarda cifrada con DPAPI de Windows (solo la puede leer tu usuario).
"""

import base64
import ctypes
import os
import sys

from core.storage import app_data_dir

MODEL = "claude-opus-5-5"
EFFORT = "medium"
MAX_TOKENS = 16000   # tope por respuesta: limita el peor caso a ~0.33 USD
# Precios USD por millón de tokens (Claude Opus 5.5): entrada, salida, escritura y lectura de caché
PRICE_IN, PRICE_OUT, PRICE_CACHE_W, PRICE_CACHE_R = 4.0, 20.0, 5.0, 0.4

SYSTEM_PROMPT = """Eres el asistente de diagnóstico automotriz de CoyoScan, un escáner OBD-II para Windows. Hablas con el \
dueño del vehículo, que vive en México y NO es mecánico. Recibes los datos que leyó el escáner y debes explicarle qué \
pasa con su auto.

Cómo responder la primera vez (en español de México, claro y sin tecnicismos; si usas un término técnico, explícalo):
## Resumen
Una o dos frases con lo más importante.
## ¿Puedo seguir manejando?
Sí / Con precaución / No, y por qué. Sé directo.
## Causas más probables
De la más a la menos probable. Para cada una, di qué datos del escaneo la apoyan (conecta códigos, freeze frame, \
ajustes de combustible, Modo 06, pruebas, etc.). Prioriza lo barato y común antes que lo caro.
## Qué revisar primero
Pasos concretos y ordenados. Indica cuáles puede hacer él mismo y con qué herramienta, y cuáles requieren taller. \
Si una prueba de CoyoScan ayudaría a confirmar (Prueba de motor, Batería y carga, Módulos, Datos en vivo con cierto \
sensor), dilo.
## Costo aproximado
Rangos en pesos mexicanos (refacción y mano de obra) para las reparaciones probables, aclarando que varían por ciudad \
y taller.

Reglas:
- Usa solo los datos recibidos. No inventes lecturas. Si faltan datos para concluir, dilo y sugiere cómo obtenerlos.
- Considera la marca, el modelo y el año: menciona fallas conocidas de ese modelo si aplican.
- Si hay un escaneo anterior, comenta si las fallas son nuevas, persisten o se resolvieron.
- Frenos, bolsas de aire, dirección y sistema de alto voltaje (cables naranjas en eléctricos/híbridos): recomienda \
taller, no reparación casera.
- Recuerda en una línea al final que es una orientación y que conviene confirmar revisando la pieza.
- Sé conciso: la primera respuesta debe caber en una pantalla (unas 350 palabras), salvo que haya muchos problemas.
- En las preguntas de seguimiento responde directo a lo que pregunta, sin repetir toda la estructura.
- Separa lo MEDIDO de lo SUGERIDO: los datos del escáner y las "Verificaciones automáticas" son mediciones; los \
resultados de los pasos del checkout los reporta el usuario; tus hipótesis márcalas como sugerencia ("probablemente", \
"te sugiero comprobar"). No inventes mediciones ni valores de fábrica (resistencias, presiones, torques) que no \
estén en los datos: si hacen falta, di que los consulte en el manual de su modelo.
- Si hay un bloque "## Checkout de reparación", respeta su orden: atiende primero las fallas marcadas como \
"Primero resuelve", y dentro de cada falla no sugieras saltar a pasos difíciles o caros mientras queden pasos \
fáciles pendientes (salvo un riesgo de seguridad). Toma en cuenta los pasos que ya NO lo solucionaron y no los \
repitas como si fueran nuevos.
- Nunca recomiendes manipular componentes de las bolsas de aire (conectores amarillos, bolsas, pretensores, \
clockspring) ni servicios de escritura o programación de computadoras del auto (reprogramar, codificar, \
inmovilizador o llaves): eso es solo para taller especializado.
- Si te piden explicar un paso del checkout, responde solo sobre ese paso: cómo hacerlo en este vehículo, qué \
observar, cómo saber si resolvió la falla y las precauciones; sin la estructura completa de la primera respuesta."""


# ---------------------------------------------------------------------- clave API (DPAPI)
def _key_path():
    return os.path.join(app_data_dir(), "ia_clave.bin")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        return data
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("No se pudo cifrar/descifrar la clave con Windows")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def save_api_key(key: str):
    key = (key or "").strip()
    path = _key_path()
    if not key:
        if os.path.exists(path):
            os.remove(path)
        return
    with open(path, "wb") as fh:
        fh.write(base64.b64encode(_dpapi(key.encode("utf-8"), True)))


def load_api_key() -> str:
    """Clave guardada en CoyoScan o, si no hay, la variable de entorno ANTHROPIC_API_KEY."""
    path = _key_path()
    if os.path.exists(path):
        try:
            with open(path, "rb") as fh:
                return _dpapi(base64.b64decode(fh.read()), False).decode("utf-8")
        except (OSError, ValueError):
            pass
    return os.environ.get("ANTHROPIC_API_KEY", "")


def mask_key(key: str) -> str:
    return f"{key[:10]}…{key[-4:]}" if len(key) > 16 else ("configurada" if key else "")


# ---------------------------------------------------------------------- contexto
def _fmt(v, nd=1):
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def build_context(s: dict, previous: dict | None = None) -> str:
    """Texto con todo lo que leyó el escáner. Se omite el VIN completo (privacidad)."""
    L = []
    veh = s.get("vehicle") or {}
    name = " ".join(str(x) for x in (veh.get("make"), veh.get("model"), veh.get("year")) if x)
    L.append("# Datos del escáner")
    L.append(f"Vehículo: {name or 'no identificado (el usuario puede decírtelo)'}")
    eng = [f"{veh['displacement_l']:.1f} L" if veh.get("displacement_l") else "",
           f"{veh['cylinders']} cilindros" if veh.get("cylinders") else "", veh.get("engine") or "", veh.get("fuel") or ""]
    if any(eng):
        L.append("Motor: " + ", ".join(e for e in eng if e))
    if s.get("protocol"):
        L.append(f"Protocolo OBD: {s['protocol']}")
    if s.get("datetime"):
        L.append(f"Fecha del escaneo: {s['datetime']}")
    if s.get("voltage"):
        L.append(f"Voltaje en el conector OBD: {s['voltage']:.1f} V")
    for k, v in (s.get("misc") or {}).items():
        L.append(f"{k}: {v}")

    dtcs = s.get("dtcs") or []
    L.append("\n## Códigos de falla OBD")
    if dtcs:
        for d in dtcs:
            L.append(f"- {d['code']} ({d.get('kind', '')}, {d.get('ecu', '')}): {d.get('description', '')}")
    elif s.get("readiness"):
        L.append("Ninguno.")
    else:
        L.append("No se leyeron.")

    for r in s.get("readiness") or []:
        inc = [n for n, st in r["monitors"] if st == "Incompleto"]
        comp = [n for n, st in r["monitors"] if st == "Completo"]
        L.append(f"\n## Monitores ({r.get('ecu', '')})")
        L.append(f"Luz MIL: {'ENCENDIDA' if r['mil'] else 'apagada'}; encendido: {r.get('ignition', '')}")
        L.append(f"Completos: {', '.join(comp) or 'ninguno'}. Incompletos: {', '.join(inc) or 'ninguno'}.")

    fr = s.get("freeze")
    if fr and fr.get("trigger"):
        L.append(f"\n## Freeze frame (causado por {fr['trigger']})")
        for _pid, pname, val, unit, _ecu in fr.get("rows", []):
            L.append(f"- {pname}: {val} {unit}".rstrip())

    m06 = s.get("mode06") or []
    if m06:
        fails = [r for r in m06 if not r.get("passed")]
        L.append(f"\n## Modo 06: {len(m06)} pruebas, {len(fails)} fuera de límite")
        for r in fails:
            L.append(f"- FALLA {r['mid_name']} / {r['tid_name']}: {r['value']} {r.get('unit', '')} "
                     f"(límites {r['min']} a {r['max']})")

    for mod in s.get("modules") or []:
        codes = "; ".join(f"{d['code']} {d.get('description', '')}" for d in mod.get("dtcs") or [])
        L.append(f"Módulo {mod['name']}: {codes or mod.get('dtc_error') or 'sin códigos'}")

    live = s.get("live") or []
    if live:
        L.append("\n## Datos en vivo (promedio / mínimo / máximo)")
        for d in live[:45]:
            L.append(f"- {d['name']}: {_fmt(d['avg'], 2)} / {_fmt(d['min'], 2)} / {_fmt(d['max'], 2)} {d.get('unit', '')}".rstrip())

    et = s.get("engine_test")
    if et:
        L.append("\n## Prueba de motor guiada (ralentí 30 s + 2500 RPM 30 s)")
        for f in et.get("findings", []):
            L.append(f"- [{f['severity']}] {f['title']}. {f.get('detail', '')}")

    bt = s.get("battery_test")
    if bt and bt.get("steps"):
        names = {"rest": "reposo", "crank": "arranque (mínimo)", "idle": "ralentí", "load": "ralentí con consumo"}
        L.append("\n## Prueba de batería de 12 V y carga" + (" (vehículo eléctrico)" if bt.get("ev") else ""))
        for k, st in bt["steps"].items():
            v = f"{st['value']:.2f} V" if st.get("value") else "sin lectura"
            L.append(f"- {names.get(k, k)}: {v} — {st.get('text', '')}")

    ev = s.get("ev_battery")
    if ev:
        L.append("\n## Batería de alto voltaje (Nissan Leaf)")
        L.append(f"SOH {ev.get('soh')} % ({ev.get('soh_source', '')}), {ev.get('ah')} Ah, paquete {ev.get('pack_kwh')} kWh, "
                 f"SOC {ev.get('soc')} %, Hx {ev.get('hx')} %, {ev.get('pack_v')} V")
        if ev.get("cells"):
            L.append(f"Celdas: mín {ev['cell_min']:.3f} V, máx {ev['cell_max']:.3f} V, diferencia {ev['cell_spread_mv']} mV")
        if ev.get("temps"):
            L.append(f"Temperaturas: {ev['temps']} °C")

    checks = s.get("checks") or {}
    if checks:
        L.append("\n## Verificaciones automáticas (medidas por CoyoScan)")
        tone_txt = {"ok": "bien", "warn": "atención", "bad": "problema"}
        for c in checks.values():
            L.append(f"- {c.get('title', '')} [{tone_txt.get(c.get('tone'), 'info')}]: {c.get('conclusion', '')}")
            for d in c.get("details") or []:
                L.append(f"  - {d}")

    co = s.get("checkout") or []
    if co:
        L.append("\n## Checkout de reparación (pasos guiados; resultados reportados por el usuario)")
        for f in co:
            head = f"- {f.get('fault', '')} — {f.get('status', '')}"
            if not f.get("present", True):
                head += " (no apareció en el último escaneo)"
            L.append(head + f"; guía: {f.get('guide', '')}")
            if f.get("blocked_by"):
                L.append("  - Primero resuelve: " + ", ".join(f["blocked_by"]))
            for e in f.get("evidence") or []:
                L.append(f"  - Evidencia: {e}")
            for st in f.get("steps_done") or []:
                L.append(f"  - Paso {st['n']} ({st['level']}) {st['title']}: {st['result']}"
                         + (f". Notas: {st['notes']}" if st.get("notes") else ""))
            if f.get("next_step"):
                L.append(f"  - Siguiente paso: {f['next_step']}")
            if f.get("reopened"):
                L.append(f"  - Reabierta {f['reopened']} vez/veces (la falla regresó)")

    if previous:
        L.append(f"\n## Escaneo anterior del mismo vehículo ({previous.get('datetime', '')})")
        pd = previous.get("dtcs") or []
        L.append("Códigos: " + (", ".join(f"{d['code']} ({d.get('kind', '')})" for d in pd) or "ninguno"))
        if previous.get("voltage"):
            L.append(f"Voltaje: {previous['voltage']:.1f} V")
        pmil = [r["mil"] for r in previous.get("readiness") or []]
        if pmil:
            L.append(f"Luz MIL: {'ENCENDIDA' if any(pmil) else 'apagada'}")

    if s.get("notes"):
        L.append(f"\n## Notas del usuario\n{s['notes']}")
    return "\n".join(L)


# ---------------------------------------------------------------------- conversación
def friendly_error(exc) -> str:
    try:
        import anthropic
    except ImportError:
        return "Falta la librería 'anthropic'."
    msg = str(getattr(exc, "message", "") or exc)
    if isinstance(exc, anthropic.AuthenticationError):
        return "La clave de IA no es válida. Revísala en 'Clave de IA'."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return "La clave no tiene permiso para usar este modelo."
    if isinstance(exc, anthropic.RateLimitError):
        return "Demasiadas solicitudes seguidas. Espera un minuto y vuelve a intentar."
    if isinstance(exc, anthropic.BadRequestError) and "credit" in msg.lower():
        return "Saldo insuficiente en tu cuenta de Anthropic. Recarga en platform.claude.com (Billing)."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Sin conexión a internet (o el servicio no responde)."
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return "El servicio de IA tiene un problema temporal. Intenta en unos minutos."
    return f"Error de la IA: {msg}"


class AiConversation:
    def __init__(self, api_key: str, session: dict, previous: dict | None = None):
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2)
        self.messages = []                 # historial que se envía a la API (incluye los bloques completos)
        self.turns = []                    # [{"role": "user"|"assistant", "text": ...}] para mostrar/guardar
        self.context = build_context(session, previous)
        self.cost_usd = 0.0
        self.stop_requested = False

    def ask(self, question: str | None = None, on_text=None) -> str:
        """Envía la primera explicación (question=None) o una pregunta de seguimiento. Bloquea; usar en un hilo."""
        if not self.messages:
            content = self.context + "\n\nExplícame qué tiene mi auto según estos datos."
            if question:
                content = self.context + "\n\n" + question
            shown = question or "Explica este escaneo."
        else:
            content, shown = question, question
        self.messages.append({"role": "user", "content": content})
        self.turns.append({"role": "user", "text": shown})
        text = ""
        try:
            with self.client.beta.messages.stream(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                messages=self.messages,
                output_config={"effort": EFFORT},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                for event in stream:
                    if self.stop_requested:
                        break
                    if event.type == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                        text += event.delta.text
                        if on_text:
                            on_text(event.delta.text)
                if self.stop_requested:
                    final = None
                else:
                    final = stream.get_final_message()
        except Exception:
            # La pregunta no quedó respondida: quitarla para poder reintentar
            self.messages.pop()
            self.turns.pop()
            raise
        if final is None:
            text += "\n\n*(Respuesta detenida.)*"
            self.messages.append({"role": "assistant", "content": text or "(detenida)"})
        else:
            self._add_cost(final.usage)
            if final.stop_reason == "refusal":
                text = (text + "\n\n" if text else "") + "*La IA no pudo responder a esta solicitud.*"
            elif final.stop_reason == "max_tokens":
                text += "\n\n*(Respuesta cortada por longitud.)*"
            # Devolver el contenido completo (incluye bloques de razonamiento) para las preguntas siguientes
            self.messages.append({"role": "assistant", "content": final.to_dict()["content"]})
        self.turns.append({"role": "assistant", "text": text})
        return text

    def _add_cost(self, usage):
        if not usage:
            return
        g = lambda name: getattr(usage, name, 0) or 0  # noqa: E731
        self.cost_usd += (g("input_tokens") * PRICE_IN + g("output_tokens") * PRICE_OUT
                          + g("cache_creation_input_tokens") * PRICE_CACHE_W
                          + g("cache_read_input_tokens") * PRICE_CACHE_R) / 1_000_000


def turns_to_html(turns, esc) -> str:
    """Convierte la conversación (Markdown sencillo) a HTML para el reporte. esc = función de escape."""
    import re

    out = []
    for t in turns:
        if t["role"] == "user":
            out.append(f"<p><b>Pregunta:</b> {esc(t['text'])}</p>")
            continue
        in_list = False
        for line in t["text"].splitlines():
            s = line.strip()
            if not s:
                if in_list:
                    out.append("</ul>")
                    in_list = False
                continue
            numbered = re.match(r"^\d+[.)] ", s)
            plain = s[numbered.end():] if numbered else s.lstrip("#-* ").strip()
            body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(plain))
            if s.startswith("#"):
                if in_list:
                    out.append("</ul>")
                    in_list = False
                out.append(f"<h3>{body}</h3>")
            elif s.startswith(("- ", "* ")) or numbered:
                if not in_list:
                    out.append("<ul>")
                    in_list = True
                out.append(f"<li>{body}</li>")
            else:
                if in_list:
                    out.append("</ul>")
                    in_list = False
                out.append(f"<p>{body}</p>")
        if in_list:
            out.append("</ul>")
    return "".join(out)
