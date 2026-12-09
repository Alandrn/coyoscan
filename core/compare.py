"""
Comparativa entre dos sesiones guardadas del mismo vehículo.

compare_sessions(anterior, actual) -> dict con las diferencias relevantes:
códigos nuevos / resueltos, cambios de MIL, voltaje, monitores, Modo 06 y datos en vivo.
"""

import html
import re
from datetime import datetime

# Diferencia mínima (en %) para considerar que un promedio de datos en vivo cambió
LIVE_CHANGE_PCT = 10.0


def _num(text):
    """Extrae el primer número de un texto ('1250 km' -> 1250.0)."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(text))
    return float(m.group(0).replace(",", ".")) if m else None


def _parse_dt(s):
    try:
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _mil(session):
    rd = session.get("readiness") or []
    if not rd:
        return None
    return any(r.get("mil") for r in rd)


def _dtc_key(d):
    return (d.get("code"), d.get("ecu"))


def compare_sessions(old, new):
    out = {
        "old_date": old.get("datetime"),
        "new_date": new.get("datetime"),
        "days": None,
        "mil": (_mil(old), _mil(new)),
        "voltage": (old.get("voltage"), new.get("voltage")),
        "dtc_new": [],
        "dtc_resolved": [],
        "dtc_persisting": [],
        "dtc_changed": [],
        "misc": [],
        "readiness": [],
        "mode06": [],
        "live": [],
        "has_dtc_data": "dtcs" in old and "dtcs" in new,
    }
    d0, d1 = _parse_dt(old.get("datetime")), _parse_dt(new.get("datetime"))
    if d0 and d1:
        out["days"] = (d1 - d0).total_seconds() / 86400

    # ---------------- códigos de falla
    if out["has_dtc_data"]:
        old_d = {}
        for d in old.get("dtcs") or []:
            old_d.setdefault(_dtc_key(d), []).append(d)
        new_d = {}
        for d in new.get("dtcs") or []:
            new_d.setdefault(_dtc_key(d), []).append(d)
        for key, items in new_d.items():
            if key not in old_d:
                out["dtc_new"].append(items[0])
                continue
            kinds_old = {d.get("kind") for d in old_d[key]}
            kinds_new = {d.get("kind") for d in items}
            out["dtc_persisting"].append(items[0])
            if kinds_old != kinds_new:
                out["dtc_changed"].append((items[0], sorted(kinds_old), sorted(kinds_new)))
        for key, items in old_d.items():
            if key not in new_d:
                out["dtc_resolved"].append(items[0])

    # ---------------- datos generales (distancias, odómetro...)
    m0, m1 = old.get("misc") or {}, new.get("misc") or {}
    for k in m1:
        if k in m0 and m0[k] != m1[k]:
            a, b = _num(m0[k]), _num(m1[k])
            out["misc"].append((k, m0[k], m1[k], (b - a) if a is not None and b is not None else None))

    # ---------------- monitores
    def monitors(s):
        res = {}
        for r in s.get("readiness") or []:
            for name, state in r.get("monitors") or []:
                res[(r.get("ecu"), name)] = state
        return res

    r0, r1 = monitors(old), monitors(new)
    for key, state in r1.items():
        if key in r0 and r0[key] != state:
            out["readiness"].append((key[0], key[1], r0[key], state))

    # ---------------- Modo 06
    def tests(s):
        return {(t.get("ecu"), t.get("mid"), t.get("tid")): t for t in s.get("mode06") or []}

    t0, t1 = tests(old), tests(new)
    for key, t in t1.items():
        if key not in t0:
            continue
        a = t0[key]
        va, vb = _num(a.get("value")), _num(t.get("value"))
        lo, hi = _num(t.get("min")), _num(t.get("max"))
        status_changed = bool(a.get("passed")) != bool(t.get("passed"))
        # margen hasta el límite más cercano, en % del rango
        margin_old = margin_new = None
        if va is not None and vb is not None and lo is not None and hi is not None and hi > lo:
            span = hi - lo
            margin_old = min(va - lo, hi - va) / span * 100
            margin_new = min(vb - lo, hi - vb) / span * 100
        approaching = margin_old is not None and margin_new is not None and margin_new < margin_old - 10
        if status_changed or approaching:
            out["mode06"].append({
                "name": f"{t.get('mid_name', '')} — {t.get('tid_name', '')}",
                "old": a.get("value"), "new": t.get("value"),
                "min": t.get("min"), "max": t.get("max"), "unit": t.get("unit", ""),
                "old_passed": a.get("passed"), "new_passed": t.get("passed"),
                "approaching": approaching,
            })

    # ---------------- datos en vivo (promedios)
    l0 = {p.get("pid"): p for p in old.get("live") or []}
    for p in new.get("live") or []:
        a = l0.get(p.get("pid"))
        if not a or a.get("avg") is None or p.get("avg") is None:
            continue
        va, vb = float(a["avg"]), float(p["avg"])
        base = max(abs(va), 1e-6)
        pct = (vb - va) / base * 100
        out["live"].append({
            "name": p.get("name"), "unit": p.get("unit", ""),
            "old": va, "new": vb, "pct": pct, "changed": abs(pct) >= LIVE_CHANGE_PCT,
        })
    return out


def comparison_summary(cmp):
    """Resumen en una línea de la comparativa."""
    parts = []
    if cmp["dtc_new"]:
        parts.append(f"{len(cmp['dtc_new'])} código(s) nuevo(s)")
    if cmp["dtc_resolved"]:
        parts.append(f"{len(cmp['dtc_resolved'])} resuelto(s)")
    if cmp["dtc_persisting"]:
        parts.append(f"{len(cmp['dtc_persisting'])} persiste(n)")
    m0, m1 = cmp["mil"]
    if m0 is not None and m1 is not None and m0 != m1:
        parts.append("MIL se encendió" if m1 else "MIL se apagó")
    if any(t["new_passed"] is False and t["old_passed"] for t in cmp["mode06"]):
        parts.append("pruebas Modo 06 ahora fallan")
    return ", ".join(parts) or "Sin cambios relevantes"


# ====================================================================== HTML
_CSS = """
<style>
body { font-family: 'Segoe UI', sans-serif; font-size: 10pt; color: #eceef1; }
.sec { font-size: 9pt; font-weight: 700; color: #8d939e; margin-top: 18px; margin-bottom: 4px; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 6px 8px; text-align: left; border-bottom: 1px solid #2b2f37; }
th { color: #8d939e; font-weight: 600; }
.new { color: #f87171; font-weight: 600; }
.ok { color: #34d399; font-weight: 600; }
.warn { color: #fbbf24; font-weight: 600; }
.muted { color: #8d939e; }
.big { font-size: 12pt; font-weight: 700; }
</style>
"""


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _fmt_date(s):
    d = _parse_dt(s)
    return d.strftime("%d/%m/%Y %H:%M") if d else _e(s)


def _fmt(v):
    if v is None:
        return "—"
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.2f}".rstrip("0").rstrip(".")


def comparison_html(cmp):
    p = [_CSS]
    days = cmp.get("days")
    span = ""
    if days is not None:
        span = f" · {days:.0f} día(s) después" if days >= 1 else f" · {days * 24:.0f} hora(s) después"
    p.append(
        f"<div class='big'>{_e(comparison_summary(cmp))}</div>"
        f"<div class='muted'>{_fmt_date(cmp['old_date'])} → {_fmt_date(cmp['new_date'])}{span}</div>"
    )

    # --- estado general
    p.append("<p class='sec'>ESTADO GENERAL</p><table>")
    m0, m1 = cmp["mil"]

    def mil_txt(m):
        if m is None:
            return "<span class='muted'>—</span>"
        return "<span class='new'>Encendida</span>" if m else "<span class='ok'>Apagada</span>"

    p.append(f"<tr><td>Luz Check Engine</td><td>{mil_txt(m0)}</td><td>→</td><td>{mil_txt(m1)}</td></tr>")
    v0, v1 = cmp["voltage"]
    if v0 or v1:
        cls = "warn" if v0 and v1 and v1 < v0 - 0.3 else ""
        p.append(
            f"<tr><td>Batería</td><td>{f'{v0:.1f} V' if v0 else '—'}</td><td>→</td><td class='{cls}'>{f'{v1:.1f} V' if v1 else '—'}</td></tr>"
        )
    for k, a, b, delta in cmp["misc"]:
        d = f" <span class='muted'>({delta:+.0f})</span>" if delta is not None else ""
        p.append(f"<tr><td>{_e(k)}</td><td>{_e(a)}</td><td>→</td><td>{_e(b)}{d}</td></tr>")
    p.append("</table>")

    # --- DTC
    if cmp["has_dtc_data"]:
        p.append("<p class='sec'>CÓDIGOS DE FALLA</p><table>")
        rows = 0
        for d in cmp["dtc_new"]:
            p.append(f"<tr><td class='new'>NUEVO</td><td class='new'>{_e(d['code'])}</td><td>{_e(d.get('kind'))}</td><td>{_e(d.get('description'))}</td></tr>")
            rows += 1
        for d, ko, kn in cmp["dtc_changed"]:
            p.append(f"<tr><td class='warn'>CAMBIÓ</td><td class='warn'>{_e(d['code'])}</td><td>{_e(', '.join(ko))} → {_e(', '.join(kn))}</td><td>{_e(d.get('description'))}</td></tr>")
            rows += 1
        changed = {d['code'] for d, _, _ in cmp["dtc_changed"]}
        for d in cmp["dtc_persisting"]:
            if d["code"] in changed:
                continue
            p.append(f"<tr><td class='muted'>SIGUE</td><td>{_e(d['code'])}</td><td>{_e(d.get('kind'))}</td><td>{_e(d.get('description'))}</td></tr>")
            rows += 1
        for d in cmp["dtc_resolved"]:
            p.append(f"<tr><td class='ok'>RESUELTO</td><td class='ok'>{_e(d['code'])}</td><td>{_e(d.get('kind'))}</td><td>{_e(d.get('description'))}</td></tr>")
            rows += 1
        if not rows:
            p.append("<tr><td class='ok'>Sin códigos en ninguna de las dos lecturas</td></tr>")
        p.append("</table>")

    # --- monitores
    if cmp["readiness"]:
        p.append("<p class='sec'>MONITORES QUE CAMBIARON</p><table>")
        for ecu, name, a, b in cmp["readiness"]:
            cls = "ok" if b == "Completo" else ("new" if b == "Incompleto" else "muted")
            p.append(f"<tr><td>{_e(name)}</td><td class='muted'>{_e(ecu)}</td><td>{_e(a)}</td><td>→</td><td class='{cls}'>{_e(b)}</td></tr>")
        p.append("</table>")

    # --- Modo 06
    if cmp["mode06"]:
        p.append("<p class='sec'>PRUEBAS MODO 06 A VIGILAR</p><table><tr><th>Prueba</th><th>Antes</th><th>Ahora</th><th>Límites</th><th></th></tr>")
        for t in cmp["mode06"]:
            if t["new_passed"] is False:
                tag = "<span class='new'>FALLA</span>"
            elif t["approaching"]:
                tag = "<span class='warn'>se acerca al límite</span>"
            else:
                tag = "<span class='ok'>OK</span>"
            p.append(
                f"<tr><td>{_e(t['name'])}</td><td>{_e(t['old'])}</td><td>{_e(t['new'])} {_e(t['unit'])}</td>"
                f"<td class='muted'>{_e(t['min'])} – {_e(t['max'])}</td><td>{tag}</td></tr>"
            )
        p.append("</table>")

    # --- datos en vivo
    if cmp["live"]:
        p.append("<p class='sec'>DATOS EN VIVO (PROMEDIOS)</p><table><tr><th>Parámetro</th><th>Antes</th><th>Ahora</th><th>Cambio</th></tr>")
        for x in sorted(cmp["live"], key=lambda x: -abs(x["pct"])):
            cls = "warn" if x["changed"] else "muted"
            p.append(
                f"<tr><td>{_e(x['name'])}</td><td>{_fmt(x['old'])} {_e(x['unit'])}</td>"
                f"<td>{_fmt(x['new'])} {_e(x['unit'])}</td><td class='{cls}'>{x['pct']:+.0f}%</td></tr>"
            )
        p.append("</table>")
    elif not cmp["mode06"] and not cmp["readiness"]:
        p.append(
            "<p class='muted'>Consejo: para comparar sensores, abre <b>Datos en vivo</b> unos minutos con el motor en ralentí "
            "antes de guardar la sesión; así se registran los promedios.</p>"
        )
    return "".join(p)
