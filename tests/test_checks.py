"""Pruebas de las verificaciones automáticas: análisis con datos sintéticos y fases contra el simulador."""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import checks as ck
from core.elm327 import ELM327
from core.guides import GUIDES
from core.scanner import OBDScanner
from core.transport import SimTransport


def connect(scenario):
    t = SimTransport(latency=0, scenario=scenario)
    elm = ELM327(t)
    elm.connect()
    sc = OBDScanner(elm)
    sc.discover_pids()
    return t.simulator, sc


class AnalyzeTests(unittest.TestCase):
    def test_every_guide_check_exists(self):
        for g in GUIDES.values():
            for s in g.steps:
                if s.check:
                    self.assertIn(s.check, ck.CHECKS, (g.key, s.key))

    def test_battery(self):
        self.assertEqual(ck.analyze_battery(12.6, 14.2, 800).tone, ck.OK)
        r = ck.analyze_battery(12.5, 12.4, 780)
        self.assertEqual(r.tone, ck.BAD)
        self.assertIn("alternador", r.conclusion)
        self.assertIn("batería está baja", ck.analyze_battery(11.9, 14.1, 800).conclusion)
        self.assertTrue(any("no estaba encendido" in d for d in ck.analyze_battery(12.6, 12.6, 0).details))

    def test_trims(self):
        r = ck.analyze_trims({1: 19.0}, {1: 4.0})
        self.assertEqual(r.tone, ck.BAD)
        self.assertIn("vacío", r.conclusion)
        r = ck.analyze_trims({1: 15.0, 2: 16.0}, {1: 14.0, 2: 15.0})
        self.assertIn("gasolina", r.conclusion)
        self.assertTrue(any("Ambos bancos" in d for d in r.details))
        self.assertIn("rica", ck.analyze_trims({1: -15.0}, {1: -12.0}).conclusion)
        self.assertEqual(ck.analyze_trims({1: 3.0}, {1: 1.0}).tone, ck.OK)
        self.assertIsNone(ck.analyze_trims({}, {}).tone)

    def test_misfire(self):
        rows = [{"mid": 0xA3, "tid": 0x0B, "value": 85}, {"mid": 0xA3, "tid": 0x0C, "value": 140},
                {"mid": 0xA4, "tid": 0x0B, "value": 2}, {"mid": 0xA2, "tid": 0x0B, "value": 0}]
        r = ck.analyze_misfire(rows)
        self.assertEqual(r.tone, ck.BAD)
        self.assertEqual(r.data["worst"], 2)
        self.assertIsNone(ck.analyze_misfire([]).tone)
        self.assertEqual(ck.analyze_misfire([{"mid": 0xA2, "tid": 0x0B, "value": 0}]).tone, ck.OK)

    def test_o2(self):
        front = [0.45 + 0.4 * math.sin(i * 0.5) for i in range(100)]
        stable = [0.65 + 0.01 * math.sin(i) for i in range(100)]
        self.assertEqual(ck.analyze_o2(front, stable, 15).tone, ck.OK)
        r = ck.analyze_o2(front, front, 15)
        self.assertEqual(r.tone, ck.BAD)
        self.assertIn("catalizador", r.conclusion)
        r = ck.analyze_o2([0.1] * 50, [0.1] * 50, 15)
        self.assertIn("POBRE", r.conclusion)

    def test_maf_and_map(self):
        exp = ck.expected_maf(1.6, 750, 33, 101, 25)
        self.assertTrue(2.0 < exp < 5.0, exp)
        rows = [{0x10: exp * 0.5, 0x0C: 750, 0x0B: 33, 0x33: 101, 0x0F: 25}] * 6
        self.assertEqual(ck.analyze_maf(rows, 1.6).tone, ck.WARN)
        rows = [{0x10: exp, 0x0C: 750, 0x0B: 33, 0x33: 101, 0x0F: 25}] * 6
        self.assertEqual(ck.analyze_maf(rows, 1.6).tone, ck.OK)
        self.assertIn("cilindrada", ck.analyze_maf(rows, None).conclusion)
        self.assertEqual(ck.analyze_map({"map": 87, "baro": 87}, {"map": 35, "baro": 87}).tone, ck.OK)
        self.assertEqual(ck.analyze_map({"map": 70, "baro": 87}, {"map": 35, "baro": 87}).tone, ck.BAD)
        self.assertEqual(ck.analyze_map({"map": 87, "baro": 87}, {"map": 70, "baro": 87}).tone, ck.BAD)

    def test_warmup(self):
        ok = [(t * 30, min(90, 20 + t * 4)) for t in range(25)]
        self.assertEqual(ck.analyze_warmup(ok).tone, ck.OK)
        stuck = [(t * 30, min(66, 20 + t * 4)) for t in range(25)]
        r = ck.analyze_warmup(stuck)
        self.assertEqual(r.tone, ck.BAD)
        self.assertIn("termostato", r.conclusion)
        self.assertEqual(ck.analyze_warmup([(0, 20), (30, 25), (60, 30)]).tone, None)
        self.assertEqual(ck.analyze_warmup([(0, 90), (30, 109), (60, 110)]).tone, ck.BAD)

    def test_throttle(self):
        smooth = [i for i in range(0, 100, 2)] + [i for i in range(100, 0, -2)]
        self.assertEqual(ck.analyze_throttle(smooth).tone, ck.OK)
        glitch = smooth[:20] + [0, 0] + smooth[22:]
        self.assertEqual(ck.analyze_throttle(glitch).tone, ck.BAD)
        self.assertEqual(ck.analyze_throttle(list(range(10, 40))).tone, ck.WARN)

    def test_clear(self):
        self.assertEqual(ck.analyze_clear(["P0302"], ["P0302"]).tone, ck.BAD)
        self.assertEqual(ck.analyze_clear(["P0420"], []).tone, ck.OK)
        self.assertEqual(ck.analyze_clear(["P0420"], [], cleared_ok=False).tone, ck.WARN)


class SimulatorPhaseTests(unittest.TestCase):
    """Fases reales contra el simulador (en el hilo de la prueba, como lo haría el worker)."""

    def run_check(self, key, scenario, sim_hook=None, modules=None, vehicle=None):
        sim, sc = connect(scenario)
        ctx = ck.Ctx(sc, vehicle=vehicle, modules=modules)
        check = ck.CHECKS[key]
        results = {}
        for i, ph in enumerate(check.phases):
            if ph.engine:
                sim.engine_on = ph.engine == "on"
            if sim_hook:
                sim_hook(sim, ph)
            results[ph.key] = ck.run_phase(check, i, ctx, results)
        return check.conclude(results, vehicle or {})

    def test_misfire_cylinder_2(self):
        r = self.run_check("misfire", "falla_encendido")
        self.assertEqual(r.tone, ck.BAD)
        self.assertEqual(r.data["worst"], 2)

    def test_clear_and_verify_active_fault_returns(self):
        r = self.run_check("clear_verify", "falla_encendido")
        self.assertEqual(r.tone, ck.BAD)
        self.assertIn("P0302", r.data["returned"])
        r = self.run_check("clear_verify", "catalizador")
        self.assertEqual(r.tone, ck.OK, r.details)             # P0420 permanente no cuenta como "regresó"
        self.assertTrue(any("Permanentes: P0420" in d for d in r.details))

    def test_clear_includes_modules(self):
        mods = [{"name": "Airbag", "tx": "7E0", "rx": "7E8", "protocol": "UDS", "dtcs": [{"code": "P0301-00"}]}]
        r = self.run_check("clear_verify", "base", modules=mods)
        self.assertTrue(any("Módulo Airbag" in d for d in r.details))

    def test_map_engine_off_and_idle(self):
        r = self.run_check("map", "sin_fallas")
        self.assertEqual(r.tone, ck.OK, r.details)


if __name__ == "__main__":
    unittest.main()
