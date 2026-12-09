"""Pruebas de las guías de reparación y del checkout paso a paso (sin Qt, sin red)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import checkout as co
from core.guides import DEPENDS, GUIDES, LEVEL_ORDER, PRIORITY, guide_for_code


class GuideTests(unittest.TestCase):
    def test_about_thirty_families_complete(self):
        self.assertGreaterEqual(len(GUIDES), 30)
        for g in GUIDES.values():
            self.assertIn(g.severity, ("alta", "media", "baja"), g.key)
            self.assertTrue(g.can_drive and g.explanation and g.causes, g.key)
            self.assertGreaterEqual(len(g.steps), 3, g.key)
            self.assertIn(g.key, PRIORITY)
            for s in g.steps:
                self.assertIn(s.cost, ("$", "$$", "$$$"), (g.key, s.key))
                self.assertTrue(s.title and (s.instructions or s.check or s.level == "Difícil"), (g.key, s.key))

    def test_steps_always_easy_to_hard(self):
        for g in GUIDES.values():
            levels = [LEVEL_ORDER[s.level] for s in g.steps]
            self.assertEqual(levels, sorted(levels), g.key)
            self.assertEqual(len({s.key for s in g.steps}), len(g.steps), g.key)

    def test_dependencies_exist(self):
        for k, deps in DEPENDS.items():
            self.assertIn(k, GUIDES)
            for d in deps:
                self.assertIn(d, GUIDES)

    def test_code_mapping(self):
        cases = {"P0171": "mezcla_pobre", "P0174": "mezcla_pobre", "P0172": "mezcla_rica", "P0300": "fallas_encendido",
                 "P0304": "fallas_encendido", "P0420": "catalizador", "P0455": "evap_fuga", "P0128": "termostato",
                 "P0135": "o2_calentador", "P0133": "o2_senal", "P2135": "acelerador", "P0700": "transmision",
                 "U0100": "comunicacion_u", "C0035": "abs", "B0001": "airbag", "P1234": "generica", "XYZ": "generica"}
        for code, key in cases.items():
            self.assertEqual(guide_for_code(code).key, key, code)

    def test_airbag_guide_never_manipulates_components(self):
        g = GUIDES["airbag"]
        self.assertEqual(g.steps[-1].level, "Difícil")
        self.assertTrue(any("No manipules" in s.safety for s in g.steps))


SESSION = {
    "dtcs": [
        {"code": "P0420", "kind": "Almacenado", "description": "Eficiencia del catalizador"},
        {"code": "P0171", "kind": "Almacenado", "description": "Mezcla pobre banco 1"},
        {"code": "P0171", "kind": "Pendiente", "description": "Mezcla pobre banco 1"},
        {"code": "P0300", "kind": "Permanente", "description": "Falla de encendido aleatoria"},
    ],
    "modules": [{"name": "ABS", "dtcs": [{"code": "U0100-00", "description": "Sin comunicación con ECM",
                                          "status": "confirmado"}]}],
    "voltage": 11.6,
    "live": [{"pid": 0x05, "name": "Temp", "avg": 95, "min": 80, "max": 112}],
    "freeze": {"trigger": "P0171", "rows": [(0x0C, "RPM", "780", "rpm", "7E8")]},
}


class CollectTests(unittest.TestCase):
    def test_collect_dedupes_and_orders(self):
        faults = co.collect_faults(SESSION)
        fids = [f.fid for f in faults]
        self.assertEqual(fids.count("P0171"), 1)
        p171 = next(f for f in faults if f.fid == "P0171")
        self.assertEqual(len(p171.sources), 2)
        self.assertTrue(any("Freeze frame" in e for e in p171.evidence))
        self.assertIn("U0100", fids)                         # código del módulo, sin el byte de falla
        self.assertIn("VOLTAJE_BAJO", fids)                  # fallas sin código
        self.assertIn("SOBRECALENTAMIENTO", fids)
        self.assertEqual(fids[0], "VOLTAJE_BAJO")            # batería primero
        self.assertLess(fids.index("P0171"), fids.index("P0300"))
        self.assertLess(fids.index("P0300"), fids.index("P0420"))

    def test_no_faults(self):
        self.assertEqual(co.collect_faults({"voltage": 14.1}), [])


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.c = co.Checkout()
        self.c.sync(co.collect_faults(SESSION))

    def test_dependencies_block(self):
        self.assertEqual(set(self.c.blocked_by("P0420")), {"P0171", "P0300"})
        self.assertIn("VOLTAJE_BAJO", self.c.blocked_by("U0100"))
        self.c.mark_solved("VOLTAJE_BAJO")
        self.assertNotIn("VOLTAJE_BAJO", self.c.blocked_by("U0100"))

    def test_steps_locked_until_failed(self):
        self.assertEqual(self.c.step_state("P0171", 0), "actual")
        self.assertEqual(self.c.step_state("P0171", 1), "bloqueado")
        self.c.mark_failed("P0171", "ajustes +18 % en ralentí")
        self.assertEqual(self.c.step_state("P0171", 0), "hecho")
        self.assertEqual(self.c.step_state("P0171", 1), "actual")
        self.assertEqual(self.c.note("P0171", GUIDES["mezcla_pobre"].steps[0].key), "ajustes +18 % en ralentí")

    def test_solve_and_reopen_continue_next_step(self):
        self.c.mark_failed("P0171")
        self.c.mark_solved("P0171", "manguera rota")
        self.assertEqual(self.c.faults["P0171"]["status"], co.SOLVED)
        self.assertIsNone(self.c.current_step("P0171"))
        self.c.reopen("P0171", "volvió a los 3 días")
        it = self.c.faults["P0171"]
        self.assertEqual(it["status"], co.OPEN)
        self.assertEqual(it["step"], 2)
        self.assertEqual(it["steps"][GUIDES["mezcla_pobre"].steps[1].key]["result"], co.R_RETURNED)

    def test_runs_out_of_steps(self):
        n = len(GUIDES["catalizador"].steps)
        for _ in range(n):
            self.c.mark_failed("P0420")
        self.assertEqual(self.c.faults["P0420"]["status"], co.UNRESOLVED)
        s = next(x for x in self.c.summary() if x["code"] == "P0420")
        self.assertIn("taller", s["workshop"])
        self.assertEqual(len(s["steps_done"]), n)

    def test_returned_hint_and_persistence(self):
        self.c.mark_solved("P0300")
        self.c.sync([])                                        # escaneo limpio
        self.assertFalse(self.c.faults["P0300"]["present"])
        back = self.c.sync(co.collect_faults(SESSION))         # vuelve a aparecer
        self.assertEqual(back, ["P0300"])
        data = json.loads(json.dumps(self.c.to_dict()))
        c2 = co.Checkout(data)
        self.assertTrue(c2.faults["P0300"]["returned_hint"])
        self.assertEqual(c2.ordered()[-1], "P0300")             # las solucionadas al final


if __name__ == "__main__":
    unittest.main()
