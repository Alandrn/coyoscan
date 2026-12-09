"""Checkout y verificaciones en el PDF y en el contexto de la IA (sin red, sin llamar la API)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import ai
from core import checkout as co
from core.checks import analyze_trims
from core.report import build_report_html

SESSION = {
    "vehicle": {"make": "Nissan", "model": "March", "year": 2014, "displacement_l": 1.6, "cylinders": 4,
                "fuel": "Gasolina"},
    "vin": "3N1CK3CD8EL200001",
    "dtcs": [{"code": "P0171", "kind": "Almacenado", "description": "Sistema demasiado pobre (Banco 1)",
              "ecu": "Motor", "ftb": "", "status": ""},
             {"code": "P0420", "kind": "Almacenado", "description": "Eficiencia del catalizador", "ecu": "Motor",
              "ftb": "", "status": ""}],
}


def session_with_checkout():
    c = co.Checkout()
    c.sync(co.collect_faults(SESSION))
    c.mark_failed("P0171", "ajuste +19 % en ralentí")
    c.add_evidence("P0171", analyze_trims({1: 19.0}, {1: 4.0}).evidence())
    s = dict(SESSION)
    s["checkout"] = c.summary()
    s["checks"] = {"fuel_trims": analyze_trims({1: 19.0}, {1: 4.0}).to_dict()}
    return s, c


class AiContextTests(unittest.TestCase):
    def test_context_has_checkout_checks_and_engine_without_vin(self):
        s, _ = session_with_checkout()
        ctx = ai.build_context(s)
        self.assertIn("## Checkout de reparación", ctx)
        self.assertIn("## Verificaciones automáticas", ctx)
        self.assertIn("Primero resuelve: P0171", ctx)           # catalizador después de la mezcla
        self.assertIn("No lo solucionó. Notas: ajuste +19 %", ctx)
        self.assertIn("Motor: 1.6 L, 4 cilindros", ctx)
        self.assertNotIn(SESSION["vin"], ctx)                    # privacidad

    def test_system_prompt_rules(self):
        p = ai.SYSTEM_PROMPT
        self.assertIn("MEDIDO", p)
        self.assertIn("No inventes mediciones", p)
        self.assertIn("respeta su orden", p)
        self.assertIn("bolsas de aire", p)
        self.assertIn("programación de computadoras", p)

    def test_step_question(self):
        _s, c = session_with_checkout()
        q = c.step_question("P0171", 1)
        self.assertIn("paso 2 de", q)
        self.assertIn("Ya hice sin resultado", q)
        self.assertIn("No me adelantes", q)
        self.assertEqual(c.step_question("P0171", 99), "")


class ReportTests(unittest.TestCase):
    def test_report_sections(self):
        s, _ = session_with_checkout()
        html = build_report_html(s)
        self.assertIn("Reparación paso a paso (checkout)", html)
        self.assertIn("Verificaciones automáticas", html)
        self.assertIn("Siguiente paso", html)
        self.assertIn("ajuste +19 %", html)

    def test_report_without_checkout_unchanged(self):
        html = build_report_html(dict(SESSION))
        self.assertNotIn("checkout", html)


if __name__ == "__main__":
    unittest.main()
