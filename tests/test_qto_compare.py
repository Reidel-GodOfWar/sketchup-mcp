"""test_qto_compare.py — Tests de comparación de revisiones de reglas
(v1.10.0).

`compare_profiles` contrasta DOS versiones de un perfil de cantidades
(ROADMAP §10: «comparación de revisiones de reglas»): partidas
añadidas/eliminadas/cambiadas, parámetros con cambios de VALOR y de
PROCEDENCIA (§8.1: fuente/autor/fecha) y el veredicto `compatible`
para re-ejecutar informes.
"""

from __future__ import annotations

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.qto_compare import (  # noqa: E402
    ProfileCompareError,
    compare_profiles,
    profile_changes_markdown,
)
from sketchup_mcp_server.qto_profiles import (  # noqa: E402
    builtin_index,
    get_builtin,
)


def base_profile():
    """Perfil válido y mínimo con una partida y dos parámetros."""
    return {
        "profile_id": "compara", "name": "Comparación",
        "version": "1.0.0", "author": "test", "created_at": "2026-12-26",
        "quantity_base": "m",
        "params": {
            "consumo": {"value": 18.0, "unit": "kg/m2", "type": "number",
                        "source": "ficha A", "author": "estudio",
                        "date": "2026-01-01", "notes": ""},
            "merma": {"value": 5.0, "unit": "count", "type": "number",
                      "source": "pliego", "author": "dirección",
                      "date": "2026-02-02", "notes": ""},
        },
        "partidas": [
            {"rule_id": "revoco", "name": "Revoco",
             "unit": "kg", "quantity_type": "estimated", "round_to": 0.001,
             "formula": {"op": "mul",
                         "args": [{"metric": "area_net",
                                   "classification": "wall"},
                                  {"param": "consumo"}]}},
        ],
    }


class TestComparacionPerfiles(unittest.TestCase):

    def test_perfiles_invalidos_rechazados(self):
        good = base_profile()
        bad = base_profile()
        bad["partidas"] = []  # sin partidas → inválido
        with self.assertRaises(ProfileCompareError):
            compare_profiles(good, bad)

    def test_iguales_sin_cambios(self):
        old = base_profile()
        new = base_profile()
        diff = compare_profiles(old, new)
        self.assertEqual(diff["partidas"]["added"], [])
        self.assertEqual(diff["partidas"]["removed"], [])
        self.assertEqual(diff["partidas"]["changed"], [])
        self.assertEqual(diff["partidas"]["unchanged_count"], 1)
        self.assertTrue(diff["compatible"])
        self.assertEqual(diff["params"]["changed"], [])

    def test_partida_anadida_y_eliminada(self):
        old = base_profile()
        new = base_profile()
        new["partidas"].append({
            "rule_id": "suelo", "name": "Suelo", "unit": "m2",
            "quantity_type": "derived", "round_to": 0.01,
            "formula": {"metric": "area_net", "classification": "floor"},
        })
        diff = compare_profiles(old, new)
        self.assertEqual([p["rule_id"] for p in diff["partidas"]["added"]],
                         ["suelo"])
        self.assertTrue(diff["compatible"])  # nada eliminado

        old2 = base_profile()
        old2["partidas"].append({
            "rule_id": "extra", "name": "Extra", "unit": "m2",
            "quantity_type": "derived",
            "formula": {"metric": "area_net", "classification": "floor"},
        })
        diff2 = compare_profiles(old2, new)
        self.assertFalse(diff2["compatible"])  # 'extra' desapareció
        self.assertEqual([p["rule_id"]
                          for p in diff2["partidas"]["removed"]], ["extra"])

    def test_formula_cambiada(self):
        old = base_profile()
        new = base_profile()
        # cambia la FUENTE de la métrica (mismas unidades: kg)
        new["partidas"][0]["formula"]["args"][0]["classification"] = \
            "floor"
        diff = compare_profiles(old, new)
        self.assertEqual(len(diff["partidas"]["changed"]), 1)
        change = diff["partidas"]["changed"][0]
        self.assertEqual(change["rule_id"], "revoco")
        self.assertIn("formula", change["changes"])

    def test_parametro_valor_y_procedencia(self):
        old = base_profile()
        new = base_profile()
        # mismo valor, OTRA FUENTE → cambio de regla (§8.1)
        new["params"]["consumo"]["source"] = "ficha B revisada"
        diff = compare_profiles(old, new)
        changed = {c["param"]: c for c in diff["params"]["changed"]}
        self.assertIn("consumo", changed)
        self.assertTrue(changed["consumo"]["provenance_changed"])

    def test_parametro_valor_cambia_sin_procedencia(self):
        old = base_profile()
        new = base_profile()
        new["params"]["consumo"]["value"] = 21.0
        diff = compare_profiles(old, new)
        changed = {c["param"]: c for c in diff["params"]["changed"]}
        self.assertIn("consumo", changed)
        self.assertFalse(changed["consumo"]["provenance_changed"])
        self.assertEqual(changed["consumo"]["changes"]["value"],
                         {"old": 18.0, "new": 21.0})

    def test_parametro_anadido_eliminado(self):
        old = base_profile()
        new = base_profile()
        new["params"]["nuevo"] = {"value": 1.0, "unit": "count",
                                  "type": "number", "source": "x",
                                  "author": "y", "date": "2026-03-03",
                                  "notes": ""}
        del new["params"]["merma"]
        diff = compare_profiles(old, new)
        self.assertEqual(diff["params"]["added"], ["nuevo"])
        self.assertEqual(diff["params"]["removed"], ["merma"])

    def test_metrica_nueva_rompe_compatibilidad(self):
        old = base_profile()
        new = base_profile()
        # misma familia (área×kg/m2 = kg) pero OTRA métrica del snapshot
        new["partidas"][0]["formula"]["args"][0]["metric"] = "area_gross"
        diff = compare_profiles(old, new)
        self.assertFalse(diff["compatible"])
        # la fórmula nueva exige 'area_gross', ausente en la revisión
        # anterior del perfil
        self.assertIn("area_gross", diff["new_metrics_required"])

    def test_perfiles_integrados_compatibles_consigomismos(self):
        """La comparación acepta los perfiles integrados reales del
        catálogo (validación viva del esquema)."""
        for entry in builtin_index():
            profile = get_builtin(entry["profile_id"])
            diff = compare_profiles(profile, copy.deepcopy(profile))
            self.assertTrue(diff["compatible"], entry["profile_id"])
            self.assertTrue(diff["same_profile_id"])
            self.assertEqual(diff["partidas"]["changed"], [])

    def test_markdown_legible_con_todo(self):
        old = base_profile()
        new = base_profile()
        new["version"] = "2.0.0"
        new["params"]["consumo"]["value"] = 21.0
        new["params"]["consumo"]["source"] = "ficha B"
        new["partidas"].append({
            "rule_id": "suelo", "name": "Suelo", "unit": "m2",
            "quantity_type": "derived",
            "formula": {"metric": "area_net", "classification": "floor"},
        })
        md = profile_changes_markdown(compare_profiles(old, new))
        self.assertIn("Comparación de revisiones de reglas", md)
        self.assertIn("AÑADIDA `suelo`", md)
        self.assertIn("MODIFICADO `consumo` (procedencia)", md)
        self.assertIn("Compatible para re-ejecución", md)

    def test_same_profile_id_detecta_cruce(self):
        old = base_profile()
        new = base_profile()
        new["profile_id"] = "otro"
        diff = compare_profiles(old, new)
        self.assertFalse(diff["same_profile_id"])


if __name__ == "__main__":
    unittest.main()
