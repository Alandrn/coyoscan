"""
Pruebas de identificación por VIN (v2): lectura de respuestas grabadas de la NHTSA (sin red), combinación
offline + NHTSA + captura manual y caché en SQLite.
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import nhtsa
from core.storage import History
from core.vehicles import identify, merge_vehicle, with_check_digit

VPIC_SAMPLE = {
    "Count": 1,
    "Results": [{
        "Make": "NISSAN", "Model": "Versa", "ModelYear": "2014", "Trim": "S", "DisplacementL": "1.598000",
        "EngineCylinders": "4", "EngineModel": "HR16DE", "EngineConfiguration": "In-Line",
        "FuelTypePrimary": "Gasoline", "BodyClass": "Sedan/Saloon", "PlantCountry": "MEXICO",
        "ErrorCode": "0", "ErrorText": "0 - VIN decoded clean.",
    }],
}
VPIC_EMPTY = {"Count": 1, "Results": [{"Make": "", "Model": "", "ModelYear": "", "ErrorCode": "11",
                                       "ErrorText": "11 - Incorrect Model Year"}]}
RECALLS_SAMPLE = {
    "Count": 2,
    "results": [
        {"NHTSACampaignNumber": "15V001000", "ReportReceivedDate": "02/01/2015", "Component": "AIR BAGS",
         "Summary": "Passenger air bag may not deploy.", "Consequence": "Increased risk of injury.",
         "Remedy": "Dealers will replace the sensor."},
        {"NHTSACampaignNumber": "18V002000", "ReportReceivedDate": "03/05/2018", "Component": "FUEL SYSTEM",
         "Summary": "Fuel pump may fail.", "Consequence": "Engine stall.", "Remedy": "Replace pump."},
    ],
}


class NhtsaParseTests(unittest.TestCase):
    def test_parse_vpic(self):
        d = nhtsa.parse_vpic(VPIC_SAMPLE)
        self.assertTrue(d["ok"])
        self.assertEqual((d["make"], d["model"], d["year"]), ("Nissan", "Versa", 2014))
        self.assertEqual(d["displacement_l"], 1.6)
        self.assertEqual(d["cylinders"], 4)
        self.assertEqual(d["fuel"], "Gasolina")
        self.assertEqual(d["body"], "Sedán")
        self.assertIn("HR16DE", d["engine"])

    def test_parse_vpic_unknown(self):
        d = nhtsa.parse_vpic(VPIC_EMPTY)
        self.assertFalse(d["ok"])
        self.assertIsNone(d["year"])
        self.assertFalse(nhtsa.parse_vpic({})["ok"])

    def test_parse_recalls(self):
        items = nhtsa.parse_recalls(RECALLS_SAMPLE)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["component"], "FUEL SYSTEM")     # 2018 antes que 2015
        self.assertEqual(nhtsa.parse_recalls({}), [])

    def test_decode_uses_https_and_handles_offline(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")), self.assertRaises(nhtsa.NhtsaError):
            nhtsa.decode_vin("3N1CK3CD5EL200001")
        with self.assertRaises(nhtsa.NhtsaError):
            nhtsa.recalls("", "Versa", 2014)


class MergeTests(unittest.TestCase):
    def test_nhtsa_fills_engine_and_manual_wins(self):
        vin = with_check_digit("3N1CK3CD0EL200001")
        base = identify(vin)
        self.assertEqual(base.make, "Nissan")
        self.assertTrue(base.check_ok)
        v = merge_vehicle(base, nhtsa.parse_vpic(VPIC_SAMPLE))
        self.assertEqual((v.model, v.displacement_l, v.cylinders, v.source), ("Versa", 1.6, 4, "nhtsa"))
        v2 = merge_vehicle(base, nhtsa.parse_vpic(VPIC_SAMPLE), {"model": "March", "displacement_l": 1.6})
        self.assertEqual((v2.model, v2.source), ("March", "manual"))
        self.assertIn("1.6 L", v2.engine_text)

    def test_unknown_wmi_gets_package_from_nhtsa_make(self):
        base = identify("1SIMOBD2TEST00001")          # VIN inválido: sin datos offline
        self.assertEqual(base.package, "generic")
        v = merge_vehicle(base, None, {"make": "Honda", "model": "Fit", "year": 2010})
        self.assertEqual(v.package, "honda")
        self.assertEqual(v.to_session()["make"], "Honda")
        self.assertNotIn("vin", v.to_session())         # la sesión de IA no lleva el VIN

    def test_bad_check_digit_flagged(self):
        good = with_check_digit("3N1CK3CD0EL200001")
        bad = good[:8] + ("1" if good[8] != "1" else "2") + good[9:]
        self.assertFalse(identify(bad).check_ok)


class VehicleDataStorageTests(unittest.TestCase):
    def test_cache_and_manual_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            h = History(os.path.join(d, "h.db"))
            self.assertIsNone(h.get_vehicle_data("VIN1", "nhtsa"))
            h.set_vehicle_data("VIN1", "nhtsa", {"make": "Nissan", "ok": True})
            h.set_vehicle_data("VIN1", "manual", {"model": "March"})
            self.assertEqual(h.get_vehicle_data("VIN1", "nhtsa")["make"], "Nissan")
            h.set_vehicle_data("VIN1", "nhtsa", {"make": "Nissan", "model": "Versa", "ok": True})
            self.assertEqual(h.get_vehicle_data("VIN1", "nhtsa")["model"], "Versa")
            h.delete_vehicle_data("VIN1", "manual")
            self.assertIsNone(h.get_vehicle_data("VIN1", "manual"))
            h.add_repair("VIN1", "P0171", "Revisar mangueras", "solucionado", "manguera PCV rota")
            self.assertEqual(h.repairs("VIN1")[0][1], "P0171")
            h.conn.close()


if __name__ == "__main__":
    unittest.main()
