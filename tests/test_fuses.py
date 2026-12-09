"""Pruebas de los diagramas de fusibles (copias por vehículo, sin red)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import fuses


class FuseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.tmp.name, "datos")
        self.src = os.path.join(self.tmp.name, "tapa caja.jpg")
        with open(self.src, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0fake")

    def tearDown(self):
        self.tmp.cleanup()

    def test_vehicle_key(self):
        self.assertEqual(fuses.vehicle_key("3n1ck3cd8el200001"), "3N1CK3CD8EL200001")
        self.assertEqual(fuses.vehicle_key("", "Nissan", "March", 2014), "SIN-VIN-NISSAN-MARCH-2014")
        self.assertEqual(fuses.vehicle_key(), "")

    def test_copy_with_unique_names_and_remove(self):
        entries = []
        e1 = fuses.add_file(self.base, "VIN1", self.src, entries)
        entries.append(e1)
        e2 = fuses.add_file(self.base, "VIN1", self.src, entries)
        self.assertNotEqual(e1["file"], e2["file"])
        self.assertEqual(e1["kind"], "image")
        p = fuses.path_of(self.base, "VIN1", e1)
        self.assertTrue(os.path.isfile(p))
        fuses.remove_file(self.base, "VIN1", e1)
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(self.src))          # el original nunca se toca

    def test_rejects_bad_files(self):
        bad = os.path.join(self.tmp.name, "virus.exe")
        with open(bad, "wb") as f:
            f.write(b"MZ")
        with self.assertRaises(fuses.FuseError):
            fuses.add_file(self.base, "VIN1", bad, [])
        with self.assertRaises(fuses.FuseError):
            fuses.add_file(self.base, "", self.src, [])
        with self.assertRaises(fuses.FuseError):
            fuses.add_file(self.base, "VIN1", os.path.join(self.tmp.name, "no_existe.pdf"), [])

    def test_folder_name_is_safe(self):
        d = fuses.folder(self.base, "..\\..\\Windows")
        self.assertTrue(os.path.abspath(d).startswith(os.path.abspath(os.path.join(self.base, fuses.FUSES_DIR))))

    def test_search_url(self):
        url = fuses.search_url("Nissan", "March", 2014)
        self.assertTrue(url.startswith("https://www.google.com/search?q="))
        self.assertIn("Nissan+March+2014", url)


if __name__ == "__main__":
    unittest.main()
