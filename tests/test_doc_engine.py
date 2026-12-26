"""test_doc_engine.py — Tests del asistente de documentación (v1.10.0).

`assemble_documentation` es pura: alimentada con partes sintéticas
debe producir un informe Markdown con TODAS las secciones, citando
fuentes y declarando «No disponible» lo que falte. Regla cardinal bajo
test: NADA SE INVENTA (ni números ni secciones).
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.doc_engine import assemble_documentation  # noqa: E402


def sample_parts(**overrides):
    parts = {
        "title": "Vivienda Los Olivos",
        "author": "Estudio ARQ",
        "date": "2026-12-26T10:00:00Z",
        "description": "Sobante para el cliente.",
        "model": {"title": "Vivienda Los Olivos", "entities": 210,
                  "layers": 8, "selection": 3, "modified": True},
        "measurements": {
            "totals": {"area_net": 20.5, "volume": 3.25},
            "counts": {"groups": 12},
            "by_classification": {"wall": 18.0, "floor": 2.5},
            "warnings": ["entidad oculta excluida"],
            "provenance": {"plugin": "1.10.0"},
        },
        "qto_report": {
            "profile": {"profile_id": "albanileria", "version": "1.8.0"},
            "partidas": [
                {"rule_id": "muro_area", "name": "Muros área",
                 "value": 18.0, "unit": "m2", "quantity_type": "derived",
                 "omitted": False, "warnings": []},
                {"rule_id": "bloque_u", "name": "Unidades de bloque",
                 "value": None, "unit": "count",
                 "quantity_type": "estimated", "omitted": True,
                 "warnings": ["param_missing: formato_bloque"]},
            ],
            "summary": {"by_level": {"N1": 24.2},
                        "by_quantity_type": {"derived": {"partidas": 1}}},
            "snapshot_warnings": [],
        },
        "audit": {
            "model_modified": False,
            "issues": [
                {"severity": "warning", "type": "find_unused_components",
                 "message": "3 componentes sin usar"},
                {"severity": "info", "type": "unclassified",
                 "message": "2 entidades sin clasificar"},
            ],
        },
        "revisions": [
            {"revision_id": "REV-0001", "name": "Inicial", "author": "EA",
             "created_at": "2026-12-26T09:00:00Z",
             "measurement": {"unit_base": "m", "entity_count": 200},
             "qto": {"partida_count": 8},
             "provenance": {"revision_hash": "abc123def456"}},
        ],
        "provenance": {"measurement_hash": "deadbeef"},
        "limits": [],
    }
    parts.update(overrides)
    return parts


class TestDocumentoCompleto(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.doc = assemble_documentation(sample_parts())

    def test_todas_las_secciones_presentes(self):
        for key in ("objeto", "modelo", "mediciones", "partidas",
                    "revisiones", "comparacion", "clasificacion",
                    "auditoria", "procedencia", "advertencias", "anexos"):
            self.assertIn(key, self.doc["sections"])
            self.assertGreater(len(self.doc["sections"][key]), 30)

    def test_indice_y_encabezado(self):
        md = self.doc["markdown"]
        self.assertIn("# Documentación de proyecto — Vivienda Los Olivos",
                      md)
        self.assertIn("## Índice", md)
        self.assertIn("1. Objeto y alcance", md)
        self.assertIn("Anexo A. Fuentes y formatos", md)
        self.assertNotIn("11. Anexo", md)  # el anexo no lleva número

    def test_datos_reales_no_inventados(self):
        md = self.doc["markdown"]
        self.assertIn("210", md)          # entidades del modelo
        self.assertIn("20.5", md)         # total medido
        self.assertIn("albanileria", md)  # perfil citado
        self.assertIn("REV-0001", md)     # revisión listada
        self.assertIn("abc123def456"[:8], md)  # hash de la revisión
        self.assertIn("deadbeef", md)     # hash de mediciones

    def test_partida_omitida_declarada(self):
        md = self.doc["markdown"]
        self.assertIn("Partidas omitidas", md)
        self.assertIn("param_missing: formato_bloque", md)

    def test_auditoria_con_severidades(self):
        md = self.doc["markdown"]
        self.assertIn("model_modified=no", md)
        self.assertIn("3 componentes sin usar", md)

    def test_advertencias_de_fuentes(self):
        md = self.doc["markdown"]
        self.assertIn("[mediciones] entidad oculta excluida", md)
        # la advertencia de la partida omitida llega con su regla
        self.assertIn("[partidas] bloque_u", md)


class TestFuentesAusentes(unittest.TestCase):
    """Lo que falta se DECLARA; jamás se rellena con suposiciones."""

    def test_documento_minimo(self):
        doc = assemble_documentation({"title": "Proyecto X"})
        md = doc["markdown"]
        self.assertIn("No disponible", md)
        self.assertIn("get_model_stats", md)       # cómo conseguirlo
        joined = " ".join(doc["warnings"])
        for section in ("modelo", "mediciones", "partidas",
                        "revisiones", "auditoria", "clasificacion",
                        "comparacion"):
            self.assertIn(section, joined)

    def test_sin_revisiones_se_declara_vacio(self):
        doc = assemble_documentation(sample_parts(revisions=[]))
        self.assertIn("Todavía no hay revisiones", doc["markdown"])
        self.assertFalse(any(w.startswith("revisiones:")
                             for w in doc["warnings"]))

    def test_sin_partidas_omitem_seccion(self):
        doc = assemble_documentation(sample_parts(qto_report=None))
        self.assertIn("run_quantity_takeoff", doc["markdown"])

    def test_comparacion_se_incluye_cuando_existe(self):
        parts = sample_parts()
        parts["comparison"] = {
            "old_revision": {"revision_id": "REV-0001",
                             "name": "Inicial",
                             "created_at": "t1"},
            "new_revision": {"revision_id": "REV-0002",
                             "name": "Post",
                             "created_at": "t2"},
            "unit_base": "m",
            "model_changes": {"same_geometry": False, "added": [],
                             "removed": [], "changed": [],
                             "totals_diff": {}},
            "partida_changes": None,
            "by_level_zone": [],
            "rule_changes": [],
            "summary": {"same_geometry": False},
            "warnings": ["sin_contexto_qto"],
        }
        doc = assemble_documentation(parts)
        self.assertIn("6. Comparación de revisiones", doc["markdown"])
        self.assertIn("REV-0001", doc["sections"]["comparacion"])

    def test_procedencia_tabla_con_hashes(self):
        doc = assemble_documentation(sample_parts())
        self.assertIn("measurement_hash", doc["markdown"])
        self.assertIn("deadbeef", doc["markdown"])
        self.assertEqual(doc["provenance"], {"measurement_hash":
                                             "deadbeef"})

    def test_limits_viajan_a_advertencias(self):
        doc = assemble_documentation(
            sample_parts(limits=["captura truncada"]))
        self.assertIn("captura truncada", doc["markdown"])

    def test_determinismo_sin_fecha(self):
        """Mismas partes → mismo documento (la fecha la aporta el
        llamador; el ensamblado es puro)."""
        parts = sample_parts()
        a = assemble_documentation(dict(parts))
        b = assemble_documentation(dict(parts))
        self.assertEqual(a["markdown"], b["markdown"])


if __name__ == "__main__":
    unittest.main()
