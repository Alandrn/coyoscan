"""
Pruebas de las funciones de la entrega 1: identificación por VIN, batería del Leaf, prueba de batería
y diagnóstico guiado.
"""

import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import battery_test as bt  # noqa: E402
from core.elm327 import ELM327  # noqa: E402
from core.insights import ALTA, MEDIA, OKS, analyze_engine_test, analyze_session, explain_dtc  # noqa: E402
from core.leaf import LeafBattery, capacity_bars, parse_group1  # noqa: E402
from core.transport import SimTransport  # noqa: E402
from core.vehicles import PACKAGES, identify, model_year  # noqa: E402

TODAY = date(2026, 11, 10)


class VinTests(unittest.TestCase):
    def test_years(self):
        self.assertEqual(model_year("1N4AZ0CP5GC300000", TODAY), 2016)
        self.assertEqual(model_year("1GNCS18W8WK100000", TODAY), 1998)   # Blazer 98 (pos. 7 numérica)
        self.assertEqual(model_year("KMHK281EXMU000000", TODAY), 2021)
        self.assertIsNone(model_year("CORTO", TODAY))

    def test_identify(self):
        leaf = identify("1N4AZ0CP5GC300000", TODAY)
        self.assertEqual((leaf.make, leaf.model, leaf.package, leaf.ev), ("Nissan", "Leaf", "leaf", True))
        self.assertEqual(identify("KMHK281EXMU000000", TODAY).package, "hyundai")
        self.assertEqual(identify("3VWDX7AJ5CM000000", TODAY).package, "vag")
        fiat = identify("3C3CFFAR2CT000000", TODAY)
        self.assertEqual((fiat.make, fiat.model, fiat.year), ("Fiat", "500", 2012))
        self.assertEqual(identify("ML3AB56J5HH000000", TODAY).package, "mitsubishi")
        self.assertEqual(identify("1SIMOBD2TEST00001", TODAY).package, "generic")
        for pkg in PACKAGES.values():
            self.assertTrue(pkg.features)


class LeafTests(unittest.TestCase):
    def test_bars(self):
        self.assertEqual(capacity_bars(90), 12)
        self.assertEqual(capacity_bars(84), 11)
        self.assertEqual(capacity_bars(78), 10)

    def test_group1_blank_soh(self):
        d = [0] * 41
        d[33:36] = [0x0B, 0xB8, 0x00]   # 76.8 Ah
        d[28:30] = [0xFF, 0xFF]
        res = parse_group1(bytes([0x61, 0x01] + d))
        self.assertEqual(res["pack_kwh"], 30)
        self.assertAlmostEqual(res["soh"], 97.2, delta=0.2)

    def test_read_from_simulator(self):
        elm = ELM327(SimTransport(latency=0))
        elm.connect()
        res = LeafBattery(elm).read()
        self.assertEqual(res["pack_kwh"], 24)
        self.assertAlmostEqual(res["soh"], 82.5, delta=0.1)
        self.assertAlmostEqual(res["ah"], 54.6, delta=0.01)
        self.assertAlmostEqual(res["pack_v"], 374.8, delta=0.01)
        self.assertEqual(len(res["cells"]), 96)
        self.assertEqual(res["temps"], [27, 28, 26])
        self.assertEqual(res["bars"], 11)
        self.assertGreater(res["cell_spread_mv"], 20)
        # tras leer la batería, el OBD normal sigue funcionando
        self.assertTrue(elm.query("0100").ok)
        elm.disconnect()


class BatteryTestTests(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(bt.rate_rest(12.7)[0], bt.OK)
        self.assertEqual(bt.rate_rest(12.1)[0], bt.BAD)
        self.assertEqual(bt.rate_crank(10.4, 12.6)[0], bt.OK)
        self.assertEqual(bt.rate_crank(9.2, 12.6)[0], bt.BAD)
        self.assertIsNone(bt.rate_crank(12.5, 12.6)[0])        # no hubo arranque
        self.assertEqual(bt.rate_charging(14.2)[0], bt.OK)
        self.assertEqual(bt.rate_charging(12.6)[0], bt.BAD)
        self.assertEqual(bt.rate_charging(13.1, ev=True)[0], bt.OK)
        self.assertEqual(bt.rate_load(13.9, 14.2)[0], bt.OK)
        self.assertEqual(bt.overall({"a": (bt.OK, ""), "b": (bt.WARN, "")})[0], bt.WARN)


class InsightTests(unittest.TestCase):
    def test_explain(self):
        self.assertEqual(explain_dtc("P0302")["severity"], ALTA)
        self.assertIn("catal", explain_dtc("P0420")["text"].lower())
        self.assertIn("tapón", " ".join(explain_dtc("P0455")["checks"]).lower())
        self.assertEqual(explain_dtc("U0100")["system"], "Comunicación entre módulos")

    def test_session(self):
        s = {
            "dtcs": [{"code": "P0301", "kind": "Almacenado", "description": "x"}],
            "readiness": [{"mil": True, "monitors": [("Catalizador", "Incompleto")]}],
            "voltage": 11.7,
            "live": [{"pid": 0x07, "avg": 14.0, "min": 12, "max": 16}],
        }
        f = analyze_session(s)
        self.assertEqual(f[0].severity, ALTA)
        titles = " ".join(x.title for x in f)
        self.assertIn("P0301", titles)
        self.assertIn("Mezcla pobre", titles)
        self.assertIn("Voltaje bajo", titles)

    def test_vacuum_leak_pattern(self):
        idle = {0x06: [6] * 10, 0x07: [12] * 10, 0x0C: [750, 760, 740, 755, 748, 752]}
        high = {0x06: [1] * 10, 0x07: [3] * 10}
        f = analyze_engine_test(idle, high)
        self.assertTrue(any("FUGA DE VACÍO" in x.detail for x in f))
        self.assertTrue(any(x.severity == OKS and "Ralentí estable" in x.title for x in f))

    def test_catalyst_pattern(self):
        up = [0.1, 0.8] * 10
        f = analyze_engine_test({}, {0x14: up, 0x15: up})
        self.assertTrue(any("Catalizador posiblemente" in x.title and x.severity == MEDIA for x in f))
        f = analyze_engine_test({}, {0x14: up, 0x15: [0.65] * 20})
        self.assertTrue(any("Catalizador trabajando" in x.title for x in f))


if __name__ == "__main__":
    unittest.main()
