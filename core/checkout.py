"""
Checkout de reparación: reúne las fallas del vehículo (códigos OBD 03/07/0A, códigos de módulos UDS/KWP y fallas
sin código detectadas en el escaneo) y lleva el avance paso a paso de cada guía (core/guides.py). Sin Qt.

Reglas:
- Los pasos se siguen en orden; el siguiente queda bloqueado hasta marcar "No lo solucionó".
- "Esto lo solucionó" cierra la falla. "Reabrir (la falla regresó)" la reabre y continúa con el paso siguiente
  al que parecía haberla resuelto.
- Si se acaban los pasos, la falla queda "Sin resolver" con recomendación de taller.
- Prioridad y dependencias: una falla puede indicar "Primero resuelve X" (por ejemplo, batería antes que códigos U;
  mezcla pobre y fallas de encendido antes que el catalizador).

El estado es un dict JSON (se guarda por VIN en vehicle_data, kind 'checkout').
"""

from dataclasses import dataclass, field
from datetime import datetime

from core.guides import DEPENDS, GUIDES, NO_CODE_FAULTS, PRIORITY, guide_for_code

OPEN, SOLVED, UNRESOLVED = "abierta", "solucionada", "sin_resolver"
R_FAILED, R_SOLVED, R_RETURNED = "no_soluciono", "soluciono", "regreso"

STATUS_TEXT = {OPEN: "En proceso", SOLVED: "Solucionada", UNRESOLVED: "Sin resolver"}
RESULT_TEXT = {R_FAILED: "No lo solucionó", R_SOLVED: "Lo solucionó", R_RETURNED: "Lo solucionó, pero la falla regresó"}

VOLT_LOW, VOLT_HIGH, COOLANT_HOT = 12.0, 15.2, 108


def _now():
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Fault:
    fid: str                     # código ("P0171") o clave de falla sin código ("VOLTAJE_BAJO")
    code: str                    # "" si no hay código
    title: str
    guide_key: str
    sources: list = field(default_factory=list)
    evidence: list = field(default_factory=list)


# ---------------------------------------------------------------------------- reunir fallas
def collect_faults(session: dict) -> list:
    """Fallas de la sesión: DTC OBD (almacenados, pendientes, permanentes), DTC de módulos y fallas sin código."""
    faults = {}

    def add(fid, code, title, guide_key, source, evidence=None):
        f = faults.get(fid)
        if f is None:
            f = faults[fid] = Fault(fid, code, title, guide_key)
        if source and source not in f.sources:
            f.sources.append(source)
        for e in evidence or []:
            if e not in f.evidence:
                f.evidence.append(e)

    for d in session.get("dtcs") or []:
        code = (d.get("code") or "").upper()
        if not code:
            continue
        base = code[:5]
        kind = d.get("kind") or "Almacenado"
        add(base, base, d.get("description") or base, guide_for_code(base).key, f"OBD ({kind.lower()})")

    for m in session.get("modules") or []:
        name = m.get("name") or m.get("tx") or "Módulo"
        for d in m.get("dtcs") or []:
            code = (d.get("code") or "").upper()
            if not code:
                continue
            base = code[:5]
            ev = [f"{name}: estado {d['status']}"] if d.get("status") else []
            add(base, base, d.get("description") or base, guide_for_code(base).key, f"Módulo {name}", ev)

    # evidencia del freeze frame (condiciones en que se registró el código)
    fr = session.get("freeze") or {}
    trig = (fr.get("trigger") or "").upper()[:5]
    if trig in faults and fr.get("rows"):
        parts = []
        for r in fr["rows"][:6]:
            if isinstance(r, list | tuple) and len(r) >= 4:          # (pid, nombre, valor, unidad, ecu)
                parts.append(f"{r[1]}: {r[2]} {r[3]}".strip())
        if parts:
            faults[trig].evidence.append("Freeze frame: " + "; ".join(parts))

    # pruebas internas fuera de límite (Modo 06) como evidencia de fallas de encendido / catalizador / O2
    fails = [r for r in session.get("mode06") or [] if not r.get("passed")]
    for f in faults.values():
        rel = [r.get("mid_name", "") for r in fails
               if any(w in (r.get("mid_name") or "").lower() for w in _MODE06_WORDS.get(f.guide_key, ()))]
        if rel:
            f.evidence.append("Modo 06 fuera de límite: " + ", ".join(sorted(set(rel))))

    # fallas sin código
    v = session.get("voltage")
    if v and v < VOLT_LOW:
        key = "VOLTAJE_BAJO"
        add(key, "", NO_CODE_FAULTS[key][1], NO_CODE_FAULTS[key][0], "Escaneo (voltaje)", [f"Voltaje en el OBD: {v:.1f} V"])
    elif v and v > VOLT_HIGH:
        key = "VOLTAJE_ALTO"
        add(key, "", NO_CODE_FAULTS[key][1], NO_CODE_FAULTS[key][0], "Escaneo (voltaje)", [f"Voltaje en el OBD: {v:.1f} V"])
    live = {d["pid"]: d for d in session.get("live") or [] if "pid" in d}
    if 0x05 in live and (live[0x05].get("max") or 0) >= COOLANT_HOT:
        key = "SOBRECALENTAMIENTO"
        add(key, "", NO_CODE_FAULTS[key][1], NO_CODE_FAULTS[key][0], "Datos en vivo",
            [f"Temperatura máxima del refrigerante: {live[0x05]['max']:.0f} °C"])
    return sort_faults(list(faults.values()))


_MODE06_WORDS = {
    "fallas_encendido": ("misfire", "encendido"),
    "catalizador": ("catal",),
    "o2_senal": ("o2", "oxíg", "oxig"),
    "o2_calentador": ("o2", "oxíg", "oxig"),
    "evap_fuga": ("evap",),
    "egr": ("egr",),
}


def sort_faults(faults):
    return sorted(faults, key=lambda f: (PRIORITY.get(f.guide_key, 99), f.code or "~", f.fid))


def workshop_text(guide_key: str) -> str:
    g = GUIDES.get(guide_key, GUIDES["generica"])
    return (f"Se terminaron los pasos que se pueden hacer sin taller. Lleva el auto a un taller con experiencia en "
            f"{g.system.lower()}. Lleva el reporte PDF de CoyoScan: incluye los pasos que ya hiciste y tus notas, así no "
            f"te cobran por repetirlos.")


# ---------------------------------------------------------------------------- estado del checkout
class Checkout:
    """Avance de reparación de todas las fallas de un vehículo."""

    def __init__(self, data: dict | None = None):
        data = data or {}
        self.faults = dict(data.get("faults") or {})

    # ---------------------------------------------------------------- sincronizar con el escaneo
    def sync(self, faults: list) -> list:
        """Agrega fallas nuevas y marca cuáles aparecen en el escaneo actual.
        Devuelve los fid de fallas solucionadas que volvieron a aparecer (sugerir 'Reabrir')."""
        present = {f.fid for f in faults}
        returned = []
        for f in faults:
            item = self.faults.get(f.fid)
            if item is None:
                self.faults[f.fid] = {
                    "code": f.code, "title": f.title, "guide": f.guide_key, "status": OPEN, "step": 0,
                    "steps": {}, "history": [], "reopened": 0, "first_seen": _now(), "solved_step": None,
                    "sources": list(f.sources), "evidence": list(f.evidence), "present": True,
                }
                self._log(f.fid, "detectada", None, ", ".join(f.sources))
            else:
                item["title"] = f.title or item.get("title", "")
                item["sources"] = list(f.sources)
                for e in f.evidence:
                    if e not in item.setdefault("evidence", []):
                        item["evidence"].append(e)
                if item["status"] == SOLVED and not item.get("present"):
                    returned.append(f.fid)
        for fid, item in self.faults.items():
            item["present"] = fid in present
        for fid in returned:
            self.faults[fid]["returned_hint"] = True
        return returned

    # ---------------------------------------------------------------- consultas
    def guide(self, fid):
        return GUIDES.get(self.faults[fid]["guide"], GUIDES["generica"])

    def ordered(self) -> list:
        """fid en el orden en que conviene atenderlos: abiertas primero, por prioridad."""
        rank = {OPEN: 0, UNRESOLVED: 1, SOLVED: 2}

        def key(fid):
            it = self.faults[fid]
            return (rank.get(it["status"], 3), PRIORITY.get(it["guide"], 99), it.get("code") or "~", fid)

        return sorted(self.faults, key=key)

    def current_index(self, fid) -> int:
        return self.faults[fid]["step"]

    def current_step(self, fid):
        it = self.faults[fid]
        if it["status"] != OPEN:
            return None
        return self.guide(fid).step(it["step"])

    def step_state(self, fid, i) -> str:
        """'hecho' (con su resultado), 'actual' o 'bloqueado'."""
        it = self.faults[fid]
        step = self.guide(fid).step(i)
        if step is None:
            return "bloqueado"
        if step.key in it["steps"] and it["steps"][step.key].get("result"):
            return "hecho"
        if it["status"] == OPEN and i == it["step"]:
            return "actual"
        return "bloqueado"

    def blocked_by(self, fid) -> list:
        """Fallas pendientes que conviene resolver ANTES de esta ("Primero resuelve X")."""
        it = self.faults[fid]
        if it["status"] == SOLVED:
            return []
        deps = DEPENDS.get(it["guide"], [])
        out = []
        for other, o in self.faults.items():
            if other != fid and o["guide"] in deps and o["status"] != SOLVED and o.get("present", True):
                if o["guide"] == it["guide"]:
                    continue
                out.append(other)
        return sorted(out, key=lambda x: PRIORITY.get(self.faults[x]["guide"], 99))

    def label(self, fid) -> str:
        it = self.faults[fid]
        return f"{it['code']} · {it['title']}" if it.get("code") else it["title"]

    # ---------------------------------------------------------------- acciones
    def mark_failed(self, fid, notes=""):
        """'No lo solucionó → siguiente paso'."""
        it = self.faults[fid]
        step = self.current_step(fid)
        if step is None:
            return
        it["steps"][step.key] = {"result": R_FAILED, "notes": notes or it["steps"].get(step.key, {}).get("notes", ""),
                                 "ts": _now()}
        self._log(fid, "no_soluciono", step.key, notes)
        it["step"] += 1
        if it["step"] >= len(self.guide(fid).steps):
            it["status"] = UNRESOLVED
            self._log(fid, "sin_resolver", None, "")

    def mark_solved(self, fid, notes=""):
        """'Esto lo solucionó'."""
        it = self.faults[fid]
        step = self.current_step(fid)
        if step is None:
            return
        it["steps"][step.key] = {"result": R_SOLVED, "notes": notes or it["steps"].get(step.key, {}).get("notes", ""),
                                 "ts": _now()}
        it["status"] = SOLVED
        it["solved_step"] = it["step"]
        it.pop("returned_hint", None)
        self._log(fid, "soluciono", step.key, notes)

    def reopen(self, fid, notes=""):
        """'Reabrir (la falla regresó)': sigue con el paso siguiente al que parecía resolverla."""
        it = self.faults[fid]
        if it["status"] == OPEN:
            return
        guide = self.guide(fid)
        if it["status"] == SOLVED and it.get("solved_step") is not None:
            step = guide.step(it["solved_step"])
            if step is not None:
                rec = it["steps"].setdefault(step.key, {})
                rec["result"] = R_RETURNED
                if notes:
                    rec["notes"] = (rec.get("notes", "") + "\n" + notes).strip()
            it["step"] = it["solved_step"] + 1
        it["reopened"] = it.get("reopened", 0) + 1
        it.pop("returned_hint", None)
        it["solved_step"] = None
        if it["step"] >= len(guide.steps):
            it["status"] = UNRESOLVED
        else:
            it["status"] = OPEN
        self._log(fid, "reabierta", None, notes)

    def restart(self, fid):
        """Empezar los pasos desde el principio (conserva el historial)."""
        it = self.faults[fid]
        it["status"], it["step"], it["solved_step"] = OPEN, 0, None
        it["steps"] = {}
        self._log(fid, "reiniciada", None, "")

    def set_note(self, fid, step_key, notes):
        it = self.faults[fid]
        rec = it["steps"].setdefault(step_key, {})
        rec["notes"] = notes

    def note(self, fid, step_key) -> str:
        return self.faults[fid]["steps"].get(step_key, {}).get("notes", "")

    def add_evidence(self, fid, text):
        ev = self.faults[fid].setdefault("evidence", [])
        if text not in ev:
            ev.append(text)

    def remove(self, fid):
        self.faults.pop(fid, None)

    def _log(self, fid, event, step_key, notes):
        self.faults[fid].setdefault("history", []).append(
            {"ts": _now(), "event": event, "step": step_key, "notes": notes or ""})

    def step_question(self, fid, i) -> str:
        """Pregunta para 'Explicar este paso con IA' (incluye lo que dice la guía, para que no invente otro paso)."""
        g = self.guide(fid)
        s = g.step(i)
        if s is None:
            return ""
        lines = [(f'Explícame el paso {i + 1} de {len(g.steps)} ({s.level}) de la guía "{g.title}" para la falla '
                 f'{self.label(fid)}: "{s.title}".'),
                 f"Lo que dice la guía de CoyoScan: {s.instructions}"]
        if s.tools:
            lines.append("Herramientas: " + ", ".join(s.tools))
        if s.safety:
            lines.append(f"Seguridad: {s.safety}")
        if s.fuses:
            lines.append(f"Fusibles/relés: {s.fuses}")
        done = [g.steps[j].title for j in range(i)
                if self.faults[fid]["steps"].get(g.steps[j].key, {}).get("result") == R_FAILED]
        if done:
            lines.append("Ya hice sin resultado: " + "; ".join(done) + ".")
        lines.append("Dime cómo hacerlo en mi vehículo, qué observar y cómo saber si con esto se resolvió. "
                     "No me adelantes los pasos siguientes.")
        return "\n".join(lines)

    # ---------------------------------------------------------------- salida
    def to_dict(self) -> dict:
        return {"faults": self.faults}

    def summary(self) -> list:
        """Resumen por falla para el PDF y la IA (en orden de atención)."""
        out = []
        for fid in self.ordered():
            it = self.faults[fid]
            guide = self.guide(fid)
            steps = []
            for i, s in enumerate(guide.steps):
                rec = it["steps"].get(s.key, {})
                if rec.get("result") or rec.get("notes"):
                    steps.append({"n": i + 1, "level": s.level, "title": s.title,
                                  "result": RESULT_TEXT.get(rec.get("result"), "Pendiente"),
                                  "notes": rec.get("notes", "")})
            cur = self.current_step(fid)
            out.append({
                "fault": self.label(fid), "code": it.get("code", ""), "guide": guide.title, "severity": guide.severity,
                "status": STATUS_TEXT.get(it["status"], it["status"]), "present": it.get("present", True),
                "sources": it.get("sources", []), "evidence": it.get("evidence", []),
                "next_step": f"{it['step'] + 1}. {cur.title} ({cur.level})" if cur else "",
                "blocked_by": [self.label(b) for b in self.blocked_by(fid)],
                "steps_done": steps, "reopened": it.get("reopened", 0),
                "workshop": workshop_text(it["guide"]) if it["status"] == UNRESOLVED else "",
            })
        return out
