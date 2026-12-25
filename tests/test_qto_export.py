"""test_qto_export.py — Exportación de informes QTO (v1.8.0): CSV, JSON
y XLSX generado SIN dependencias externas (zipfile + SpreadsheetML).

Verifica: contenido y columnas del CSV (separador ';', decimales '.'),
JSON canónico re-parseable, XLSX válido para Excel (Content_Types, hojas,
celdas inline con escapes) y BYTES DETERMINISTAS: el mismo informe
produce exactamente el mismo archivo (reproducibilidad §8).
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.qto_export import (  # noqa: E402
    export_csv, export_json, export_xlsx,
)
from sketchup_mcp_server.qto_engine import run_takeoff  # noqa: E402
from sketchup_mcp_server.qto_profiles import get_builtin  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_qto_engine import face, make_snapshot  # noqa: E402


def build_report():
    snap = make_snapshot([
        face(1, "m1", 13.2, 15.0, cls="wall"),
        face(2, "v1", 1.8, cls="window"),
    ])
    return run_takeoff(get_builtin("albanileria"), snap)


class TestCSV(unittest.TestCase):

    def setUp(self):
        self.report = build_report()
        self.text = export_csv(self.report)
        self.rows = list(csv.reader(io.StringIO(self.text), delimiter=";"))

    def test_columnas_y_filas(self):
        self.assertEqual(self.rows[0], [
            "partida_id", "nombre", "tipo_cantidad", "estado", "valor",
            "unidad", "base_reglas", "formula", "entidades_origen",
            "advertencias"])
        ids = [r[0] for r in self.rows[1:]]
        self.assertIn("wall_net_area", ids)
        self.assertIn("blocks_purchase", ids)

    def test_valores(self):
        row = next(r for r in self.rows[1:] if r[0] == "wall_net_area")
        self.assertEqual(row[2], "geometric_exact")
        self.assertEqual(float(row[4]), 13.2)
        self.assertEqual(row[5], "m2")
        self.assertEqual(row[8], "m1")  # persistent_id de origen

    def test_separador_es(self):
        self.assertIn(";", self.text)
        self.assertNotIn(",", self.text.splitlines()[1])

    def test_skipped_sin_valor(self):
        row = next(r for r in self.rows[1:] if r[0] == "mortar_volume")
        self.assertEqual(row[3], "skipped")
        self.assertEqual(row[4], "")
        self.assertIn("param_missing", row[9])


class TestJSON(unittest.TestCase):

    def test_roundtrip_y_canonico(self):
        report = build_report()
        text = export_json(report)
        parsed = json.loads(text)
        self.assertEqual(
            parsed["partidas"][0]["rule_id"],
            report["partidas"][0]["rule_id"])
        self.assertEqual(parsed["reproducibility"]["deterministic"], True)
        # Canónico: claves ordenadas → el mismo informe da el mismo texto.
        self.assertEqual(text, export_json(build_report()))


class TestXLSX(unittest.TestCase):

    def setUp(self):
        self.report = build_report()
        self.data = export_xlsx(self.report)

    def _open(self, data=None):
        return zipfile.ZipFile(io.BytesIO(data or self.data))

    def test_zip_valido_y_estructura(self):
        with self._open() as zf:
            names = zf.namelist()
            self.assertIn("[Content_Types].xml", names)
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet4.xml", names)
            self.assertIsNone(zf.testzip())
            workbook = zf.read("xl/workbook.xml").decode("utf-8")
            self.assertIn("hoja1", workbook)
            sheet2 = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            self.assertIn("wall_net_area", sheet2)
            self.assertIn("inlineStr", sheet2)

    def test_hoja_parametros_con_procedencia(self):
        with self._open() as zf:
            sheet3 = zf.read("xl/worksheets/sheet3.xml").decode("utf-8")
            self.assertIn("waste_factor", sheet3)
            self.assertIn("perfil_integrado_v1.8.0", sheet3)

    def test_determinista(self):
        self.assertEqual(self.data, export_xlsx(build_report()))

    def test_escaping_xml(self):
        report = build_report()
        report["partidas"][0]["name"] = 'Muro "PB" <A> & B'
        data = export_xlsx(report)
        with self._open(data) as zf:
            sheet2 = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            self.assertIn("&quot;PB&quot;", sheet2)
            self.assertIn("&lt;A&gt;", sheet2)
            self.assertIn("&amp; B", sheet2)

    def test_base64_para_el_bridge(self):
        # El transporte del bridge lleva el XLSX en base64 (binario).
        encoded = base64.b64encode(self.data)
        self.assertEqual(base64.b64decode(encoded), self.data)


if __name__ == "__main__":
    unittest.main()
