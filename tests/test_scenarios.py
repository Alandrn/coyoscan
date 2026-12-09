"""
Pruebas de los escenarios de falla del simulador y del dígito verificador del VIN.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.elm327 import ELM327
from core.scanner import OBDScanner
from core.simulator import SCENARIOS
from core.transport import SimTransport
from core.vehicles import check_digit_ok, vin_check_digit, with_check_digit


def connect(scenario):
    t = SimTransport(latency=0, scenario=scenario)
    elm = ELM327(t)
    elm.connect()
    return t.simulator, elm, OBDScanner(elm)


class CheckDigitTests(unittest.TestCase):
    def test_known_vins(self):
        # Ejemplos clásicos de la norma: dígito 'X' y un VIN de unos
        self.assertEqual(vin_check_digit("1M8GDM9AXKP042788"), "X")
        self.assertTrue(check_digit_ok("1M8GDM9AXKP042788"))
        self.assertTrue(check_digit_ok("11111111111111111"))
        self.assertFalse(check_digit_ok("1M8GDM9A1KP042788"))
        self.assertIsNone(check_digit_ok("CORTO"))

    def test_with_check_digit(self):
        v = with_check_digit("3N1CK3CD0EL200001")
        self.assertTrue(check_digit_ok(v))
        for sc in SCENARIOS.values():
            if sc["vin"] != "1SIMOBD2TEST00001":
                self.assertTrue(check_digit_ok(sc["vin"]), sc["vin"])


class ScenarioTests(unittest.TestCase):
    def test_all_scenarios_connect_and_report_vin(self):
        for key, sc in SCENARIOS.items():
            _sim, _elm, scanner = connect(key)
            self.assertEqual(scanner.vehicle_info()["vin"], sc["vin"], key)
            codes = {d.code for d in scanner.read_dtcs() if d.kind == "Almacenado" and d.code != "P0700"}
            self.assertEqual(codes, set(sc["stored"]), key)

    def test_lean_trims_drop_with_rpm(self):
        # Fuga de vacío: el ajuste largo plazo es alto en ralentí y baja a 2500 RPM
        sim, _elm, scanner = connect("mezcla_pobre")
        lo, hi = sim.sc["trims"]
        self.assertGreater(scanner.read_pids([0x07])[0x07][0], 3)
        self.assertGreater(lo, 10)
        self.assertLess(hi, lo - 5)

    def test_misfire_counters(self):
        _sim, _elm, scanner = connect("falla_encendido")
        res = scanner.mode06()
        cyl2 = [r for r in res if r.mid == 0xA3 and r.tid == 0x0C]
        self.assertTrue(cyl2)
        self.assertGreater(cyl2[0].value, 100)

    def test_rear_o2_stable_when_cat_ok(self):
        _sim, _elm, scanner = connect("termostato")
        vals = [scanner.read_pids([0x15])[0x15][0] for _ in range(5)]
        self.assertLess(max(vals) - min(vals), 0.1)

    def test_active_fault_returns_after_clear(self):
        _sim, _elm, scanner = connect("falla_encendido")
        ok, _ = scanner.clear_dtcs()
        self.assertTrue(ok)
        dtcs = scanner.read_dtcs()
        self.assertFalse([d for d in dtcs if d.kind == "Almacenado" and d.code != "P0700"])
        self.assertIn("P0302", {d.code for d in dtcs if d.kind == "Pendiente"})

    def test_engine_off_voltage(self):
        sim, elm, _sc = connect("bateria")
        self.assertLess(elm.read_voltage(), 13.0)        # carga débil con motor encendido
        sim.engine_on = False
        self.assertLess(elm.read_voltage(), 12.3)        # batería baja en reposo


if __name__ == "__main__":
    unittest.main()
