"""
Pruebas del núcleo contra el simulador y tramas reales de ejemplo.
Ejecutar desde la carpeta del proyecto:  python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dtc import decode_dtc, describe, parse_obd_dtcs, parse_uds_dtcs  # noqa: E402
from core.elm327 import ELM327  # noqa: E402
from core.parser import parse_response, protocol_kind  # noqa: E402
from core.scanner import OBDScanner, decode_readiness  # noqa: E402
from core.transport import SimTransport  # noqa: E402
from core.uds import PRESETS, ModuleScanner  # noqa: E402


class ParserTests(unittest.TestCase):
    def test_protocol_kind(self):
        self.assertEqual(protocol_kind("A6"), "can11")
        self.assertEqual(protocol_kind("7"), "can29")
        self.assertEqual(protocol_kind("A3"), "legacy")
        self.assertEqual(protocol_kind("A"), "can29")

    def test_can11_single(self):
        r = parse_response("7E8 06 41 00 BE 3F A8 13\r7E9 06 41 00 80 08 00 10\r\r", "can11")
        self.assertEqual(r.ecus(), ["7E8", "7E9"])
        self.assertEqual(r.messages[0].data, bytes([0x41, 0x00, 0xBE, 0x3F, 0xA8, 0x13]))

    def test_can11_padding(self):
        r = parse_response("7E8 03 41 0D 32 AA AA AA AA", "can11")
        self.assertEqual(r.messages[0].data, bytes([0x41, 0x0D, 0x32]))

    def test_can11_multiframe_vin(self):
        raw = (
            "7E8 10 14 49 02 01 31 47 31\r"
            "7E8 21 4A 43 35 34 34 34 52\r"
            "7E8 22 37 32 35 32 33 36 37\r\r>"
        )
        r = parse_response(raw, "can11")
        self.assertEqual(len(r.messages), 1)
        self.assertEqual(r.messages[0].data[3:].decode(), "1G1JC5444R7252367")

    def test_can29(self):
        r = parse_response("18 DA F1 10 06 41 00 BE 3F A8 13", "can29")
        self.assertEqual(r.messages[0].ecu, "18DAF110")
        self.assertEqual(r.messages[0].data[0], 0x41)

    def test_legacy(self):
        r = parse_response("SEARCHING...\r48 6B 10 41 00 BE 3F A8 13 C4\r", "legacy")
        self.assertEqual(r.messages[0].ecu, "10")
        self.assertEqual(r.messages[0].data, bytes([0x41, 0x00, 0xBE, 0x3F, 0xA8, 0x13]))

    def test_errors(self):
        r = parse_response("NO DATA\r\r>", "can11")
        self.assertFalse(r.ok)
        self.assertEqual(r.errors, ["NO DATA"])


class DtcTests(unittest.TestCase):
    def test_decode(self):
        self.assertEqual(decode_dtc(0x01, 0x33), "P0133")
        self.assertEqual(decode_dtc(0x41, 0x23), "C0123")
        self.assertEqual(decode_dtc(0x92, 0x34), "B1234")
        self.assertEqual(decode_dtc(0xC1, 0x00), "U0100")
        self.assertEqual(decode_dtc(0x24, 0x2F), "P242F")
        self.assertEqual(decode_dtc(0, 0), "")

    def test_parse_can_and_legacy(self):
        self.assertEqual(parse_obd_dtcs(bytes([0x43, 0x02, 0x03, 0x01, 0x04, 0x20]), True), ["P0301", "P0420"])
        self.assertEqual(parse_obd_dtcs(bytes([0x43, 0x01, 0x33, 0x00, 0x00, 0x00, 0x00]), False), ["P0133"])

    def test_uds(self):
        out = parse_uds_dtcs(bytes([0x59, 0x02, 0xFF, 0x40, 0x35, 0x31, 0x09]))
        self.assertEqual(out, [("C0035", 0x31, 0x09)])

    def test_describe(self):
        self.assertIn("catalizador", describe("P0420").lower())
        self.assertIn("fabricante", describe("P1234").lower())

    def test_readiness(self):
        r = decode_readiness("Motor", bytes([0x82, 0x07, 0x65, 0x04]))
        self.assertTrue(r.mil)
        self.assertEqual(r.dtc_count, 2)
        states = dict(r.monitors)
        self.assertEqual(states["Catalizador"], "Completo")
        self.assertEqual(states["Sistema evaporativo (EVAP)"], "Incompleto")
        self.assertEqual(states["Aire secundario"], "No soportado")


class SimulatorIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elm = ELM327(SimTransport(latency=0))
        cls.info = cls.elm.connect()
        cls.scanner = OBDScanner(cls.elm)

    def test_01_connect(self):
        self.assertEqual(self.info["kind"], "can11")
        self.assertTrue(self.elm.connected)

    def test_02_pids(self):
        sup = self.scanner.discover_pids()
        self.assertIn("7E8", sup)
        self.assertIn(0x0C, self.scanner.all_supported)
        self.assertIn(0x5C, self.scanner.all_supported)
        vals = self.scanner.read_pids([0x0C, 0x0D, 0x05, 0x42, 0x24, 0x10, 0x11, 0x2F])
        for p in (0x0C, 0x0D, 0x05, 0x42, 0x24, 0x10, 0x11, 0x2F):
            self.assertIn(p, vals)
        self.assertTrue(500 < vals[0x0C][0] < 3000)
        self.assertEqual(vals[0x0C][2], "7E8")

    def test_03_info(self):
        info = self.scanner.vehicle_info()
        self.assertEqual(info["vin"], "1SIMOBD2TEST00001")
        self.assertTrue(info["calid"])
        self.assertTrue(info["cvn"])

    def test_04_dtcs(self):
        dtcs = self.scanner.read_dtcs()
        codes = {(d.code, d.kind) for d in dtcs}
        self.assertIn(("P0301", "Almacenado"), codes)
        self.assertIn(("P0700", "Almacenado"), codes)
        self.assertIn(("P0171", "Pendiente"), codes)
        self.assertIn(("P0420", "Permanente"), codes)

    def test_05_readiness_freeze_mode06(self):
        rd = self.scanner.readiness()
        self.assertTrue(rd[0].mil)
        trig, rows = self.scanner.freeze_frame()
        self.assertEqual(trig, "P0301")
        self.assertTrue(any(r[0] == 0x0C for r in rows))
        res = self.scanner.mode06()
        self.assertTrue(any(r.mid == 0xA1 for r in res))
        self.assertTrue(any(not r.passed for r in res))

    def test_06_modules(self):
        ms = ModuleScanner(self.elm)
        found = ms.scan(PRESETS["Ford / Mazda / Lincoln"], timeout_ms=50)
        txs = [m.tx for m in found]
        self.assertEqual(txs, ["7E0", "7E1", "760", "737", "726"])
        abs_mod = ms.read_module(found[2])
        self.assertEqual(abs_mod.identification.get("VIN"), "1SIMOBD2TEST00001")
        self.assertEqual(abs_mod.dtcs[0].full_code, "C0035-31")
        tcm = ms.read_module(found[1])
        self.assertEqual(tcm.protocol, "KWP2000")
        self.assertEqual(tcm.dtcs[0].code, "P0700")
        ok, msg = ms.clear_module(abs_mod)
        self.assertTrue(ok, msg)
        # tras el escaneo el direccionamiento OBD funcional debe seguir funcionando
        vals = self.scanner.read_pids([0x0D])
        self.assertIn(0x0D, vals)

    def test_07_clear(self):
        ok, _ = self.scanner.clear_dtcs()
        self.assertTrue(ok)
        dtcs = self.scanner.read_dtcs()
        self.assertFalse([d for d in dtcs if d.kind == "Almacenado"])


class CompareTests(unittest.TestCase):
    def _session(self, dt, dtcs, mil, monitors, misc=None, live=None, mode06=None, voltage=12.6):
        return {
            "datetime": dt, "voltage": voltage, "misc": misc or {},
            "dtcs": [{"code": c, "kind": k, "ecu": "Motor (ECM)", "description": c} for c, k in dtcs],
            "readiness": [{"ecu": "Motor (ECM)", "mil": mil, "monitors": monitors}],
            "live": live or [], "mode06": mode06 or [],
        }

    def test_compare(self):
        from core.compare import comparison_html, comparison_summary, compare_sessions

        old = self._session(
            "2026-11-01T10:00:00", [("P0301", "Almacenado"), ("P0171", "Pendiente")], True,
            [["Catalizador", "Incompleto"], ["EVAP", "Completo"]],
            misc={"Distancia desde borrado DTC": "100 km"},
            live=[{"pid": 0x0C, "name": "RPM", "unit": "rpm", "avg": 800.0}, {"pid": 0x06, "name": "STFT", "unit": "%", "avg": 2.0}],
            mode06=[{"ecu": "E", "mid": 1, "tid": 1, "mid_name": "O2", "tid_name": "t", "value": "50", "min": "0", "max": "100", "passed": True}],
        )
        new = self._session(
            "2026-11-08T10:00:00", [("P0171", "Almacenado"), ("P0420", "Almacenado")], False,
            [["Catalizador", "Completo"], ["EVAP", "Completo"]],
            misc={"Distancia desde borrado DTC": "350 km"},
            live=[{"pid": 0x0C, "name": "RPM", "unit": "rpm", "avg": 820.0}, {"pid": 0x06, "name": "STFT", "unit": "%", "avg": 9.0}],
            mode06=[{"ecu": "E", "mid": 1, "tid": 1, "mid_name": "O2", "tid_name": "t", "value": "95", "min": "0", "max": "100", "passed": True}],
        )
        c = compare_sessions(old, new)
        self.assertEqual([d["code"] for d in c["dtc_new"]], ["P0420"])
        self.assertEqual([d["code"] for d in c["dtc_resolved"]], ["P0301"])
        self.assertEqual([d["code"] for d, _, _ in c["dtc_changed"]], ["P0171"])
        self.assertEqual(c["mil"], (True, False))
        self.assertAlmostEqual(c["days"], 7.0)
        self.assertEqual(c["readiness"], [("Motor (ECM)", "Catalizador", "Incompleto", "Completo")])
        self.assertEqual(c["misc"][0][3], 250)
        self.assertTrue(c["mode06"][0]["approaching"])
        live = {x["name"]: x for x in c["live"]}
        self.assertFalse(live["RPM"]["changed"])
        self.assertTrue(live["STFT"]["changed"])
        s = comparison_summary(c)
        self.assertIn("1 código(s) nuevo(s)", s)
        self.assertIn("MIL se apagó", s)
        self.assertIn("P0420", comparison_html(c))

    def test_history_storage(self):
        import tempfile

        from core.storage import History

        with tempfile.TemporaryDirectory() as d:
            h = History(os.path.join(d, "h.db"))
            h.upsert_vehicle("VIN1", "CAN")
            a = h.save_session("VIN1", "uno", {"x": 1})
            b = h.save_session("VIN1", "dos", {"x": 2})
            h.update_session(b, "dos-b", {"x": 3})
            self.assertEqual(h.previous_session("VIN1", b), a)
            self.assertIsNone(h.previous_session("VIN1", a))
            self.assertEqual(h.session_data(b), {"x": 3})
            stats = h.vehicle_stats()
            self.assertEqual(stats[0][5], 2)
            self.assertEqual(stats[0][6], "dos-b")
            h.conn.close()


if __name__ == "__main__":
    unittest.main()
