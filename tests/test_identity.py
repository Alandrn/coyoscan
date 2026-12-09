"""
Pruebas de identidad CoyoScan: migración de la carpeta de datos y logo en el reporte. Usa carpetas temporales.
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import storage
from core.report import build_report_html


class MigrationTests(unittest.TestCase):
    def test_copies_old_folder_once_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as base:
            old = os.path.join(base, "OBDScanner")
            os.makedirs(old)
            with open(os.path.join(old, "historial.db"), "wb") as fh:
                fh.write(b"datos")
            with mock.patch.dict(os.environ, {"APPDATA": base}):
                path = storage.app_data_dir()
            self.assertEqual(path, os.path.join(base, "CoyoScan"))
            with open(os.path.join(path, "historial.db"), "rb") as fh:
                self.assertEqual(fh.read(), b"datos")
            self.assertTrue(os.path.isfile(os.path.join(path, storage.MIGRATION_NOTE)))
            self.assertTrue(os.path.isfile(os.path.join(old, "historial.db")))   # respaldo intacto
            # Segunda vez: no vuelve a copiar (no pisa datos nuevos)
            with open(os.path.join(path, "historial.db"), "wb") as fh:
                fh.write(b"nuevo")
            with mock.patch.dict(os.environ, {"APPDATA": base}):
                storage.app_data_dir()
            with open(os.path.join(path, "historial.db"), "rb") as fh:
                self.assertEqual(fh.read(), b"nuevo")

    def test_fresh_install(self):
        with tempfile.TemporaryDirectory() as base, mock.patch.dict(os.environ, {"APPDATA": base}):
            self.assertEqual(storage.app_data_dir(), os.path.join(base, "CoyoScan"))
            self.assertFalse(os.path.exists(os.path.join(base, "OBDScanner")))

    def test_copy_failure_keeps_old_folder(self):
        with tempfile.TemporaryDirectory() as base:
            os.makedirs(os.path.join(base, "OBDScanner"))
            with mock.patch("shutil.copytree", side_effect=OSError("disco lleno")):
                self.assertEqual(storage.migrate_data_dir(base), os.path.join(base, "OBDScanner"))
            self.assertFalse(os.path.exists(os.path.join(base, "CoyoScan")))


class ReportLogoTests(unittest.TestCase):
    def test_logo_optional(self):
        self.assertNotIn("<img", build_report_html({}, None))
        self.assertNotIn("<img", build_report_html({}, "no_existe.png"))
        logo = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "coyoscan.png")
        self.assertIn("<img", build_report_html({}, logo))


if __name__ == "__main__":
    unittest.main()
