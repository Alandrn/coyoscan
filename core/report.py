"""
Generación de reporte de diagnóstico en HTML (se exporta a PDF desde la UI con QPrinter).
"""

import html
import os
from datetime import datetime


def _e(x):
    return html.escape(str(x if x is not None else ""))


def build_report_html(session: dict, logo_path: str | None = None) -> str:
    """logo_path: imagen del logo (opcional). Si no existe, el reporte sale sin logo."""
    s = session
    parts = []
    parts.append(
        """<html><head><meta charset="utf-8"><style>
        body { font-family: Arial, sans-serif; font-size: 10pt; color: #111; }
        h1 { font-size: 16pt; margin-bottom: 2px; }
        h2 { font-size: 12pt; border-bottom: 1px solid #444; margin-top: 16px; }
        table { border-collapse: collapse; width: 100%; margin-top: 4px; }
        th, td { border: 1px solid #999; padding: 3px 5px; text-align: left; vertical-align: top; }
        th { background: #e6e6e6; }
        .bad { color: #b00000; font-weight: bold; }
        .ok { color: #006000; }
        .muted { color: #666; }
        </style></head><body>"""
    )
    logo = ""
    if logo_path and os.path.isfile(logo_path):
        logo = f"<img src='{_e(logo_path.replace(os.sep, '/'))}' width='56' height='56'>&nbsp;&nbsp;"
    parts.append(f"<table style='border:none; width:auto'><tr><td style='border:none; vertical-align:middle'>{logo}</td>"
                 "<td style='border:none; vertical-align:middle'><h1>CoyoScan — Reporte de diagnóstico OBD-II</h1>"
                 "</td></tr></table>")
    parts.append(f"<div class='muted'>Generado: {_e(s.get('datetime') or datetime.now().isoformat(timespec='seconds'))}</div>")

    parts.append("<h2>Vehículo</h2><table>")
    veh = s.get("vehicle") or {}
    rows = [
        ("Vehículo", " ".join(str(x) for x in (veh.get("make"), veh.get("model"), veh.get("year")) if x) or "No identificado"),
        ("VIN", s.get("vin") or "No disponible"),
        ("Protocolo", s.get("protocol")),
        ("Adaptador", s.get("adapter")),
        ("Voltaje batería", f"{s['voltage']:.1f} V" if s.get("voltage") else "N/D"),
    ]
    for k, v in (s.get("misc") or {}).items():
        rows.append((k, v))
    info = s.get("info") or {}
    for ecu, cal in info.get("calid", []):
        rows.append((f"Calibración ({ecu})", cal))
    for ecu, cvn in info.get("cvn", []):
        rows.append((f"CVN ({ecu})", cvn))
    for ecu, name in info.get("ecu_names", []):
        rows.append((f"Nombre ECU ({ecu})", name))
    for k, v in rows:
        parts.append(f"<tr><th style='width:35%'>{_e(k)}</th><td>{_e(v)}</td></tr>")
    parts.append("</table>")

    dtcs = s.get("dtcs") or []
    parts.append(f"<h2>Códigos de falla OBD-II ({len(dtcs)})</h2>")
    if dtcs:
        parts.append("<table><tr><th>Código</th><th>Tipo</th><th>ECU</th><th>Descripción</th></tr>")
        for d in dtcs:
            parts.append(
                f"<tr><td class='bad'>{_e(d['code'])}</td><td>{_e(d['kind'])}</td><td>{_e(d['ecu'])}</td><td>{_e(d['description'])}</td></tr>"
            )
        parts.append("</table>")
    else:
        parts.append("<p class='ok'>Sin códigos de falla registrados.</p>")

    readiness = s.get("readiness") or []
    if readiness:
        parts.append("<h2>Monitores de preparación (Readiness)</h2>")
        for r in readiness:
            mil = "<span class='bad'>ENCENDIDA</span>" if r["mil"] else "<span class='ok'>Apagada</span>"
            parts.append(f"<p><b>{_e(r['ecu'])}</b> — MIL: {mil} — DTC: {r['dtc_count']} — Encendido: {_e(r['ignition'])}</p>")
            parts.append("<table><tr><th>Monitor</th><th>Estado</th></tr>")
            for name, state in r["monitors"]:
                cls = "bad" if state == "Incompleto" else ("ok" if state == "Completo" else "muted")
                parts.append(f"<tr><td>{_e(name)}</td><td class='{cls}'>{_e(state)}</td></tr>")
            parts.append("</table>")

    freeze = s.get("freeze")
    if freeze and freeze.get("trigger"):
        parts.append(f"<h2>Freeze frame (causado por {_e(freeze['trigger'])})</h2>")
        parts.append("<table><tr><th>PID</th><th>Parámetro</th><th>Valor</th><th>Unidad</th></tr>")
        for pid, name, val, unit, _ecu in freeze.get("rows", []):
            parts.append(f"<tr><td>{pid:02X}</td><td>{_e(name)}</td><td>{_e(val)}</td><td>{_e(unit)}</td></tr>")
        parts.append("</table>")

    m06 = s.get("mode06") or []
    if m06:
        fails = [r for r in m06 if not r["passed"]]
        parts.append(f"<h2>Modo 06 - Pruebas de monitores ({len(m06)} pruebas, {len(fails)} fuera de límite)</h2>")
        parts.append("<table><tr><th>Monitor</th><th>Prueba</th><th>Valor</th><th>Mín</th><th>Máx</th><th>Resultado</th></tr>")
        for r in m06:
            cls = "ok" if r["passed"] else "bad"
            parts.append(
                f"<tr><td>{_e(r['mid_name'])}</td><td>{_e(r['tid_name'])}</td><td>{_e(r['value'])} {_e(r['unit'])}</td>"
                f"<td>{_e(r['min'])}</td><td>{_e(r['max'])}</td><td class='{cls}'>{'OK' if r['passed'] else 'FALLA'}</td></tr>"
            )
        parts.append("</table>")

    modules = s.get("modules") or []
    if modules:
        parts.append(f"<h2>Módulos escaneados ({len(modules)})</h2>")
        for mod in modules:
            parts.append(f"<p><b>{_e(mod['name'])}</b> <span class='muted'>({_e(mod['tx'])} → {_e(mod['rx'])}, {_e(mod['protocol'])})</span></p>")
            ident = mod.get("identification") or {}
            if ident:
                parts.append("<table>")
                for k, v in ident.items():
                    parts.append(f"<tr><th style='width:35%'>{_e(k)}</th><td>{_e(v)}</td></tr>")
                parts.append("</table>")
            if mod.get("dtcs"):
                parts.append("<table><tr><th>Código</th><th>Descripción</th><th>Subtipo</th><th>Estado</th></tr>")
                for d in mod["dtcs"]:
                    parts.append(
                        f"<tr><td class='bad'>{_e(d['code'])}</td><td>{_e(d['description'])}</td><td>{_e(d['ftb'])}</td><td>{_e(d['status'])}</td></tr>"
                    )
                parts.append("</table>")
            elif mod.get("dtc_error"):
                parts.append(f"<p class='muted'>DTC: {_e(mod['dtc_error'])}</p>")
            else:
                parts.append("<p class='ok'>Sin códigos de falla.</p>")

    sev_names = {"alta": "Atender pronto", "media": "Revisar", "baja": "Menor", "ok": "Bien"}

    def findings_table(items):
        parts.append("<table><tr><th>Gravedad</th><th>Hallazgo</th><th>Qué revisar</th></tr>")
        for f in items:
            cls = "bad" if f["severity"] in ("alta", "media") else ("ok" if f["severity"] == "ok" else "muted")
            detail = f"<b>{_e(f['title'])}</b><br>{_e(f.get('detail', ''))}"
            parts.append(f"<tr><td class='{cls}'>{_e(sev_names.get(f['severity'], f['severity']))}</td><td>{detail}</td>"
                         f"<td>{_e(', '.join(f.get('checks') or []))}</td></tr>")
        parts.append("</table>")

    if s.get("insights"):
        parts.append("<h2>Diagnóstico guiado — análisis del escaneo</h2>")
        findings_table(s["insights"])
    if s.get("engine_test"):
        parts.append(f"<h2>Prueba de motor (ralentí + 2500 RPM) — {_e(s['engine_test'].get('datetime', ''))}</h2>")
        findings_table(s["engine_test"]["findings"])

    bat = s.get("battery_test")
    if bat and bat.get("steps"):
        names = {"rest": "En reposo", "crank": "Arranque (mínimo)", "idle": "Ralentí (carga)", "load": "Ralentí con consumo"}
        tone_cls = {"ok": "ok", "warn": "bad", "bad": "bad"}
        parts.append("<h2>Batería de 12 V y sistema de carga</h2><table><tr><th>Paso</th><th>Voltaje</th><th>Resultado</th></tr>")
        for k in ("rest", "crank", "idle", "load"):
            st = bat["steps"].get(k)
            if not st:
                continue
            v = f"{st['value']:.2f} V" if st.get("value") else "—"
            parts.append(f"<tr><td>{names[k]}</td><td>{v}</td><td class='{tone_cls.get(st.get('tone'), 'muted')}'>{_e(st.get('text'))}</td></tr>")
        parts.append("</table>")
        if bat.get("overall"):
            parts.append(f"<p><b>Conclusión:</b> {_e(bat['overall'].get('text'))}</p>")

    ev = s.get("ev_battery")
    if ev:
        parts.append("<h2>Batería de alto voltaje (Nissan Leaf)</h2><table>")
        rows = [
            ("Salud (SOH)", f"{ev['soh']:.1f} % ({ev.get('soh_source', '')})" if ev.get("soh") is not None else "N/D"),
            ("Barras de capacidad (aprox.)", f"{ev['bars']} de 12" if ev.get("bars") is not None else "N/D"),
            ("Capacidad", f"{ev['ah']:.1f} Ah (paquete {ev.get('pack_kwh')} kWh)"),
            ("Carga (SOC)", f"{ev['soc']:.1f} %"),
            ("Voltaje del paquete", f"{ev['pack_v']:.1f} V"),
            ("Hx", f"{ev['hx']:.1f} %"),
        ]
        if ev.get("cells"):
            rows.append(("Celdas (mín / máx / diferencia)",
                         f"{ev['cell_min']:.3f} V / {ev['cell_max']:.3f} V / {ev['cell_spread_mv']} mV"))
        if ev.get("temps"):
            rows.append(("Temperaturas", " / ".join(f"{t} °C" for t in ev["temps"])))
        for k, v in rows:
            parts.append(f"<tr><th style='width:35%'>{_e(k)}</th><td>{_e(v)}</td></tr>")
        parts.append("</table>")
        for tone, text in ev.get("findings") or []:
            parts.append(f"<p class='{'bad' if tone in ('bad', 'warn') else 'ok'}'>• {_e(text)}</p>")

    checks = s.get("checks") or {}
    if checks:
        tone_names = {"ok": ("Bien", "ok"), "warn": ("Atención", "bad"), "bad": ("Problema", "bad")}
        parts.append("<h2>Verificaciones automáticas (medidas por CoyoScan)</h2>")
        parts.append("<table><tr><th>Verificación</th><th>Resultado</th><th>Detalle</th></tr>")
        for c in checks.values():
            word, cls = tone_names.get(c.get("tone"), ("Información", "muted"))
            detail = "<br>".join(_e(d) for d in c.get("details") or [])
            parts.append(f"<tr><td>{_e(c.get('title'))}</td><td class='{cls}'><b>{word}:</b> {_e(c.get('conclusion'))}"
                         f"</td><td>{detail}</td></tr>")
        parts.append("</table>")

    co = s.get("checkout") or []
    if co:
        parts.append("<h2>Reparación paso a paso (checkout)</h2>")
        parts.append("<p class='muted'>Los resultados de cada paso los marcó el usuario. Lleva esta hoja al taller para "
                     "no repetir lo que ya se revisó.</p>")
        status_cls = {"Solucionada": "ok", "Sin resolver": "bad"}
        for f in co:
            parts.append(f"<h3>{_e(f.get('fault'))} — <span class='{status_cls.get(f.get('status'), '')}'>"
                         f"{_e(f.get('status'))}</span></h3>")
            meta = [f"Guía: {_e(f.get('guide'))}"]
            if f.get("sources"):
                meta.append("Detectada en: " + _e(", ".join(f["sources"])))
            if not f.get("present", True):
                meta.append("No apareció en el último escaneo")
            if f.get("reopened"):
                meta.append(f"Reabierta {f['reopened']} vez/veces")
            parts.append(f"<p class='muted'>{' · '.join(meta)}</p>")
            if f.get("blocked_by"):
                parts.append(f"<p class='bad'>Primero resuelve: {_e(', '.join(f['blocked_by']))}</p>")
            for e in f.get("evidence") or []:
                parts.append(f"<p>• {_e(e)}</p>")
            if f.get("steps_done"):
                parts.append("<table><tr><th>Paso</th><th>Nivel</th><th>Resultado</th><th>Notas</th></tr>")
                for st in f["steps_done"]:
                    cls = "ok" if st["result"] == "Lo solucionó" else ""
                    parts.append(f"<tr><td>{st['n']}. {_e(st['title'])}</td><td>{_e(st['level'])}</td>"
                                 f"<td class='{cls}'>{_e(st['result'])}</td><td>{_e(st.get('notes', ''))}</td></tr>")
                parts.append("</table>")
            if f.get("next_step"):
                parts.append(f"<p><b>Siguiente paso:</b> {_e(f['next_step'])}</p>")
            if f.get("workshop"):
                parts.append(f"<p class='bad'>{_e(f['workshop'])}</p>")

    if s.get("ai"):
        from core.ai import turns_to_html

        parts.append("<h2>Explicación con IA (Claude)</h2>")
        parts.append(turns_to_html(s["ai"], _e))
        parts.append("<p class='muted'>Orientación generada por IA: confirmar revisando las piezas.</p>")

    notes = s.get("notes")
    if notes:
        parts.append(f"<h2>Notas</h2><p>{_e(notes)}</p>")

    parts.append("</body></html>")
    return "".join(parts)
