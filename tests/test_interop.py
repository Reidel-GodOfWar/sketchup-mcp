"""test_interop.py — Tests de interoperabilidad y clasificación (v1.10.0).

El contrato bajo test (ROADMAP §10):

- El diccionario de datos de clasificación es un esquema JSON abierto,
  autocontenido y determinista (hash canónico).
- El mapeo clase→IFC4 viaja con SU estado de validación explícito
  (schema_validated tras ejecutar el plan §5 de
  docs/INTEROPERABILIDAD.md con el lector independiente IfcOpenShell):
  NINGUNA salida de este módulo promete compatibilidad BIM, roundtrip
  ni el flujo de exportación de SketchUp Pro.
- El estado de interop separa lo PROBADO de lo dependiente de la
  instalación y de la investigación en curso con alcance exacto.
- El vocabulario espeja el contrato Ruby v1.7 (CLASSIFICATIONS de
  measurements.rb): un desincronizado rompería la interoperabilidad.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.interop import (  # noqa: E402
    CANDIDATE_STATUS,
    CLASSIFICATION_VOCABULARY,
    classification_schema,
    interop_status,
)

# Contrato Ruby (plugin/sketchup_mcp/measurements.rb): si esto cambia
# allí, el diccionario de datos debe cambiar con él.
RUBY_CLASSIFICATIONS = [
    "wall", "floor", "roof", "ceiling", "door", "window", "beam",
    "column", "slab", "staircase", "room", "furniture", "other",
]


class TestVocabulario(unittest.TestCase):

    def test_espejo_del_contrato_ruby(self):
        ids = [e["class"] for e in CLASSIFICATION_VOCABULARY]
        self.assertEqual(ids, RUBY_CLASSIFICATIONS)

    def test_definiciones_completas(self):
        for entry in CLASSIFICATION_VOCABULARY:
            self.assertTrue(entry["es"] and entry["en"])
            self.assertTrue(entry["definition_es"])
            self.assertRegex(entry["ifc_candidate"], r"^Ifc[A-Z]\w*$")


class TestEsquema(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.schema = classification_schema(
            observed={"wall": 12, "floor": 3}, source="snapshot:snap-0001")

    def test_estructura(self):
        self.assertEqual(self.schema["schema"],
                         "sketchup_mcp_classification/1.0")
        self.assertEqual(len(self.schema["classes"]), 13)
        self.assertTrue(self.schema["metadata_fields"])
        self.assertEqual(self.schema["observed"]["source"],
                         "snapshot:snap-0001")
        self.assertEqual(self.schema["observed"]["counts"],
                         {"wall": 12, "floor": 3})

    def test_mapeo_validado_solo_a_nivel_esquema(self):
        """El plan §5 (docs/INTEROPERABILIDAD.md) se ejecutó con lector
        independiente: el mapeo es schema_validated, pero NINGUNA
        salida promete BIM ni el flujo SketchUp Pro (paso 2 pendiente).
        """
        for cls in self.schema["classes"]:
            self.assertEqual(cls["ifc_candidate_status"], CANDIDATE_STATUS)
            self.assertEqual(CANDIDATE_STATUS, "schema_validated")
        research = self.schema["ifc_research"]
        self.assertEqual(research["status"], "schema_validated")
        self.assertFalse(research["validated"],
                         "el plan COMPLETO (con SketchUp Pro) no está "
                         "validado")
        self.assertFalse(research["roundtrip_tested"])
        mapping = research["mapping_validation"]
        self.assertEqual(mapping["level"], "schema")
        self.assertFalse(mapping["sketchup_pro_export_tested"])
        self.assertFalse(mapping["bim_promise"])
        self.assertIn("evidence", mapping)

    def test_sin_codigos_inventados(self):
        """Uniclass/OmniClass pendientes de tablas oficiales: el
        esquema no publica códigos no verificados (anti-invención)."""
        alignment = self.schema["standards_alignment"]
        self.assertIn("pendiente", alignment["uniclass"])
        self.assertIn("pendiente", alignment["omniclass"])
        self.assertNotRegex(str(self.schema), r"[Uu]niclass[_ ]?\d?Pr_")

    def test_determinismo(self):
        a = classification_schema(observed={"wall": 1})
        b = classification_schema(observed={"wall": 1})
        self.assertEqual(a["content_hash"], b["content_hash"])
        c = classification_schema(observed={"wall": 2})
        self.assertNotEqual(a["content_hash"], c["content_hash"])

    def test_observed_opcional(self):
        empty = classification_schema()
        self.assertEqual(empty["observed"]["counts"], {})
        self.assertIsNone(empty["observed"]["source"])


class TestEstadoInterop(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.status = interop_status()

    def test_niveles_separados(self):
        for level in ("proven", "installation_dependent", "research"):
            self.assertIn(level, self.status)
        self.assertTrue(self.status["proven"]["qto_report_formats"])
        self.assertFalse(
            self.status["installation_dependent"]["verified_here"])

    def test_ifc_es_investigacion_con_alcance_exacto(self):
        ifc = self.status["research"]["ifc"]
        self.assertEqual(ifc["status"], "schema_validated")
        self.assertFalse(ifc["validated"],
                         "plan completo (paso 2: SketchUp Pro) pendiente")
        self.assertEqual(ifc["candidate_status"], CANDIDATE_STATUS)
        self.assertEqual(len(ifc["entity_candidates"]), 13)
        self.assertFalse(ifc["sketchup_pro_export_tested"])
        self.assertIn("mapping_validation", ifc)
        self.assertIn("next_step", ifc)

    def test_no_promesas_bim(self):
        promises = self.status["explicit_non_promises"]
        self.assertTrue(promises)
        self.assertTrue(any("BIM" in p for p in promises))
        self.assertTrue(any("roundtrip" in p for p in promises))
        # la no-promesa principal declara el ALCANCE exacto: paso 2
        # (SketchUp Pro) sin probar, validación solo a nivel de esquema
        self.assertTrue(any("esquema" in p for p in promises))
        self.assertTrue(any("SketchUp Pro" in p for p in promises))

    def test_sin_servicio_externo(self):
        """Nada de lo probado requiere red (criterio §10)."""
        serialized = str(self.status["proven"])
        self.assertNotIn("http://", serialized)
        self.assertNotIn("https://", serialized)


if __name__ == "__main__":
    unittest.main()
