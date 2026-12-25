"""test_qto_engine.py — Tests unitarios del motor declarativo QTO (v1.8.0).

ADR-006: fórmulas como árboles de expresión, sin eval/exec. Cubre:
álgebra de unidades (familias, divisas), validación de esquema,
detección de ciclos, división por cero, tipos de cantidad (§8.2),
procedencia de parámetros (§8.1), herencia de clasificación en el
snapshot, anti-doble-cómputo de volúmenes/recuentos, determinismo y
comparación de snapshots (§8.7).
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.qto_engine import (  # noqa: E402
    QtoValidationError, canonical_hash, compare_snapshots, convert,
    family_of_unit, run_takeoff, snapshot_hash, validate_profile,
)
from sketchup_mcp_server.qto_profiles import (  # noqa: E402
    validate_all_builtins, get_builtin,
)


# ----------------------------------------------------------------------
# Snapshot sintético del corpus §11.5
# ----------------------------------------------------------------------

def face(id_, pid, area_net, area_gross=None, cls="wall", path=None,
         **meta):
    return {
        "entity": {"id": id_, "persistent_id": pid,
                   "instance_path": path or []},
        "name": f"face-{id_}", "type": "face", "layer": "Capa",
        "hidden": False, "classification": cls,
        "metadata": meta or {},
        "metrics": [
            {"metric": "area_net", "value": area_net, "unit": "m2"},
            {"metric": "area_gross",
             "value": area_gross if area_gross is not None else area_net,
             "unit": "m2"},
        ],
    }


def make_snapshot(entities, totals=None):
    return {
        "snapshot_id": "snap-x", "captured_at": "2026-12-26T00:00:00Z",
        "unit_base": "m", "include_hidden": False,
        "measurements": {"totals": totals or {}, "warnings": []},
        "entities": entities, "warnings": [],
    }


def profile_min(partidas, params=None, pid="prueba", unit_out="m2",
                qtype="derived"):
    return {
        "profile_id": pid, "name": "Prueba", "version": "1.0.0",
        "author": "test", "created_at": "2026-12-26",
        "quantity_base": "m", "params": params or {},
        "partidas": partidas,
    }


class TestUnidades(unittest.TestCase):
    """Familias, conversiones y divisas (§8.1)."""

    def test_familias(self):
        self.assertEqual(family_of_unit("m2"), "area")
        self.assertEqual(family_of_unit("ft3"), "volume")
        self.assertEqual(family_of_unit("kg/m"), "mass_per_length")
        self.assertEqual(family_of_unit("l/m2"), "length")
        self.assertEqual(family_of_unit("eur/m3"), "money_per_volume")
        self.assertEqual(family_of_unit("count"), "count")

    def test_conversiones(self):
        self.assertAlmostEqual(convert(1.0, "m3", "l"), 1000.0)
        self.assertAlmostEqual(convert(1.0, "l", "m3"), 0.001)
        self.assertAlmostEqual(convert(1.0, "m2", "ft2"), 10.76391,
                                delta=1e-4)
        self.assertAlmostEqual(convert(2.54, "cm", "in"), 1.0)
        # kg/m → kg/in: el valor se expresa en la base pedida.
        self.assertAlmostEqual(convert(0.888, "kg/m", "kg/in"),
                               0.888 * 0.0254, delta=1e-9)

    def test_divisas_no_se_convierten(self):
        with self.assertRaises(QtoValidationError):
            convert(100.0, "eur", "usd")

    def test_familias_incompatibles(self):
        with self.assertRaises(QtoValidationError):
            convert(1.0, "m", "m2")
        with self.assertRaises(QtoValidationError):
            family_of_unit("eur/m4")  # no está en la whitelist


class TestValidacion(unittest.TestCase):
    """Esquema, unidades, ciclos y quantity_type (§8.1/§8.2)."""

    def test_perfiles_integrados_validos(self):
        validate_all_builtins()  # no lanza

    def test_ciclo_entre_reglas(self):
        partidas = [
            {"rule_id": "a", "name": "A", "quantity_type": "derived",
             "unit": "m", "formula": {"qty": "b"}},
            {"rule_id": "b", "name": "B", "quantity_type": "derived",
             "unit": "m", "formula": {"qty": "a"}},
        ]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("cíclica" in i for i in issues), issues)

    def test_autoreferencia(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"qty": "a"}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("cíclica" in i for i in issues), issues)

    def test_referencia_a_regla_inexistente(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"qty": "fantasma"}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("no existe" in i for i in issues), issues)

    def test_geometrica_exacta_solo_metrica_desnuda(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "geometric_exact", "unit": "m2",
                     "formula": {"op": "mul", "args": [
                         {"metric": "area_net", "classification": "wall"},
                         {"const": 2}]}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("geométrica exacta" in i for i in issues),
                        issues)
        # La misma métrica desnuda SÍ es válida:
        partidas[0]["formula"] = {"metric": "area_net",
                                  "classification": "wall"}
        self.assertEqual(validate_profile(profile_min(partidas)), [])

    def test_unidades_incompatibles_en_formula(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"op": "add", "args": [
                         {"metric": "area_net"},
                         {"metric": "length"}]}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("incompatibles" in i for i in issues), issues)

    def test_familia_no_coincide_con_unidad_declarada(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"metric": "area_net"}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("declara" in i for i in issues), issues)

    def test_operaciones_no_permitidas(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"op": "sin", "args": [{"const": 1}]}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("no permitida" in i for i in issues), issues)
        # Nada de eval: una fórmula como cadena se rechaza.
        partidas[0]["formula"] = "1 + 1"
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(issues, issues)

    def test_parametro_desconocido(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"param": "no_existe"}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("no existe en el perfil" in i for i in issues),
                        issues)

    def test_metrica_desconocida(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m",
                     "formula": {"metric": "superficie_magica"}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("métrica desconocida" in i for i in issues),
                        issues)

    def test_pow_exige_constante(self):
        partidas = [{"rule_id": "a", "name": "A",
                     "quantity_type": "derived", "unit": "m2",
                     "formula": {"op": "pow", "args": [
                         {"metric": "length"},
                         {"metric": "area_net"}]}}]
        issues = validate_profile(profile_min(partidas))
        self.assertTrue(any("exponente entero" in i for i in issues),
                        issues)


class TestEvaluacion(unittest.TestCase):
    """Operadores, cero y redondeos sobre un snapshot de una cara."""

    def setUp(self):
        self.snap = make_snapshot([face(1, "p1", 13.2)])

    def _run(self, formula, params=None, qtype="derived", unit="m2"):
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": qtype, "unit": unit,
                                "formula": formula}],
                              params=params)
        report = run_takeoff(profile, self.snap)
        return report["partidas"][0]

    def test_aritmetica_basica(self):
        result = self._run({"op": "sub", "args": [
            {"metric": "area_net"},
            {"const": 3.0, "unit": "m2"}]})
        self.assertAlmostEqual(result["value"], 10.2, delta=1e-9)
        self.assertEqual(result["status"], "derived")

    def test_division_por_cero_error(self):
        result = self._run({"op": "div", "args": [
            {"metric": "area_net"}, {"const": 0}]})
        self.assertTrue(result["omitted"])
        self.assertTrue(any("cero" in w for w in result["warnings"]),
                        result["warnings"])

    def test_division_por_cero_on_zero(self):
        result = self._run({"op": "div", "on_zero": "zero", "args": [
            {"metric": "area_net"}, {"const": 0}]})
        self.assertAlmostEqual(result["value"], 0.0)

    def test_ceil_round_max(self):
        result = self._run({"op": "ceil", "args": [
            {"op": "mul", "args": [{"metric": "area_net"}, {"const": 1.03}]}]},
                            qtype="estimated")
        self.assertAlmostEqual(result["value"], 14.0)
        # 13.2 / 0.5 = 26.4 → round-half-even a 26 → 13.0.
        result = self._run({"op": "round", "to": 0.5, "args": [
            {"metric": "area_net"}]})
        self.assertAlmostEqual(result["value"], 13.0)
        result = self._run({"op": "round", "to": 1.0, "args": [
            {"metric": "area_net"}]})
        self.assertAlmostEqual(result["value"], 13.0)

    def test_parametro_faltante_omite_nunca_cero(self):
        params = {"rendimiento": {"value": None, "unit": "count",
                                  "type": "number", "source": None,
                                  "author": None, "date": None,
                                  "notes": "requerido"}}
        result = self._run({"op": "mul", "args": [
            {"metric": "area_net"}, {"param": "rendimiento"}]},
                           params=params, qtype="estimated")
        self.assertTrue(result["omitted"])
        self.assertIsNone(result["value"])
        self.assertTrue(any("param_missing" in w for w in result["warnings"]),
                        result["warnings"])

    def test_estimada_sin_fuente_se_omite(self):
        params = {"coef": {"value": 1.5, "unit": "count", "type": "number",
                           "source": None, "author": None, "date": None,
                           "notes": ""}}
        result = self._run({"op": "mul", "args": [
            {"metric": "area_net"}, {"param": "coef"}]},
                           params=params, qtype="estimated")
        self.assertTrue(result["omitted"])
        self.assertTrue(any("param_without_source" in w
                            for w in result["warnings"]),
                        result["warnings"])

    def test_derivada_sin_fuente_solo_advierte(self):
        params = {"coef": {"value": 1.5, "unit": "count", "type": "number",
                           "source": None, "author": None, "date": None,
                           "notes": ""}}
        result = self._run({"op": "mul", "args": [
            {"metric": "area_net"}, {"param": "coef"}]},
                           params=params, qtype="derived")
        self.assertFalse(result["omitted"])
        self.assertAlmostEqual(result["value"], 19.8, delta=1e-9)
        self.assertTrue(any("sin fuente" in w for w in result["warnings"]),
                        result["warnings"])

    def test_estimada_y_compra_se_etiquetan(self):
        params = {"coef": {"value": 1.5, "unit": "count", "type": "number",
                           "source": "ficha tecnica", "author": "t",
                           "date": "2026-12-26", "notes": ""}}
        result = self._run({"op": "mul", "args": [
            {"metric": "area_net"}, {"param": "coef"}]},
                           params=params, qtype="estimated")
        self.assertEqual(result["status"], "estimated")
        self.assertTrue(any("quantity_type=estimated" in w
                            for w in result["warnings"]),
                        result["warnings"])
        result = self._run({"op": "ceil", "args": [
            {"op": "mul", "args": [{"metric": "area_net"},
                                    {"param": "coef"}]}]},
                           params=params, qtype="purchase")
        self.assertEqual(result["status"], "purchase")

    def test_override_sin_fuente_rechazado(self):
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": "estimated", "unit": "m2",
                                "formula": {"op": "mul", "args": [
                                    {"metric": "area_net"},
                                    {"param": "coef"}]}}],
                              params={"coef": {"value": 1.5, "unit": "count",
                                               "type": "number",
                                               "source": "base", "author": "t",
                                               "date": "2026-12-26",
                                               "notes": ""}})
        with self.assertRaises(QtoValidationError):
            run_takeoff(profile, self.snap, param_overrides={
                "coef": 2.0})  # valor plano sin fuente → rechazo

    def test_filtro_sin_datos_requiere_fuente(self):
        partidas = [{"rule_id": "acero", "name": "Acero",
                     "quantity_type": "geometric_exact", "unit": "m",
                     "requires_measured_source": True,
                     "formula": {"metric": "length",
                                 "classification": "other",
                                 "system": "acero_despiece"}}]
        report = run_takeoff(profile_min(partidas), self.snap)
        partida = report["partidas"][0]
        self.assertTrue(partida["omitted"])
        self.assertTrue(any("no_measured_source" in w
                            for w in partida["warnings"]),
                        partida["warnings"])


class TestSnapshotResolucion(unittest.TestCase):
    """Herencia de clasificación, exclusiones y anti-doble-cómputo."""

    def _container_snapshot(self):
        # Grupo 'wall' (volumen 2.25) con dos caras interiores + un grupo
        # anidado también con volumen + cara suelta clasificada window.
        entities = [
            {"entity": {"id": 1, "persistent_id": "g1", "instance_path": []},
             "name": "Muro", "type": "group", "layer": "L", "hidden": False,
             "classification": "wall",
             "metadata": {"level": "PB", "discipline": "arquitectura"},
             "metrics": [{"metric": "volume", "value": 2.25, "unit": "m3"},
                          {"metric": "bbox_width", "value": 5.0,
                           "unit": "m"}]},
            face(2, "f2", 15.0, 15.0, cls="wall", path=[
                {"type": "group", "id": 1}]),
            {"entity": {"id": 3, "persistent_id": "g3",
                        "instance_path": [{"type": "group", "id": 1}]},
             "name": "Nicho", "type": "group", "layer": "L", "hidden": False,
             "classification": None, "metadata": {},
             "metrics": [{"metric": "volume", "value": 0.1, "unit": "m3"}]},
            face(4, "f4", 0.75, cls="window"),
            face(5, "f5", 1.0, cls=None, path=[
                {"type": "group", "id": 3}, {"type": "group", "id": 1}]),
        ]
        return make_snapshot(entities)

    def _run_one(self, formula, unit="m2", qtype="derived"):
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": qtype, "unit": unit,
                                "formula": formula}])
        report = run_takeoff(profile, self._container_snapshot())
        return report["partidas"][0]

    def test_herencia_de_clasificacion(self):
        # Las caras interiores del grupo 'wall' heredan la clase del
        # contenedor: 15.0 (cara propia) + 1.0 (cara del nicho, dentro
        # del subárbol del muro).
        result = self._run_one({"metric": "area_net", "classification": "wall"})
        self.assertAlmostEqual(result["value"], 16.0, delta=1e-9)
        self.assertEqual(result["entity_ref_count"], 2)

    def test_herencia_de_metadatos(self):
        result = self._run_one({"metric": "area_net", "level": "PB"})
        self.assertAlmostEqual(result["value"], 16.0, delta=1e-9)

    def test_volumen_solo_el_solido_mas_externo(self):
        # El nicho (0.1) está DENTRO del muro (2.25): no se suma.
        result = self._run_one({"metric": "volume"}, unit="m3")
        self.assertAlmostEqual(result["value"], 2.25, delta=1e-9)

    def test_include_false_excluido(self):
        snap = make_snapshot([
            face(1, "p1", 10.0, cls="wall"),
            face(2, "p2", 5.0, cls="wall", include=False),
        ])
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": "derived", "unit": "m2",
                                "formula": {"metric": "area_net",
                                            "classification": "wall"}}])
        result = run_takeoff(profile, snap)["partidas"][0]
        self.assertAlmostEqual(result["value"], 10.0, delta=1e-9)

    def test_hidden_excluido(self):
        snap = make_snapshot([
            face(1, "p1", 10.0, cls="wall"),
            {"entity": {"id": 2, "persistent_id": "p2", "instance_path": []},
             "name": "oculta", "type": "face", "layer": "L", "hidden": True,
             "classification": "wall", "metadata": {},
             "metrics": [{"metric": "area_net", "value": 7.0, "unit": "m2"}]},
        ])
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": "derived", "unit": "m2",
                                "formula": {"metric": "area_net",
                                            "classification": "wall"}}])
        result = run_takeoff(profile, snap)["partidas"][0]
        self.assertAlmostEqual(result["value"], 10.0, delta=1e-9)

    def test_count_solo_contenedores_clasificados(self):
        entities = [
            {"entity": {"id": 1, "persistent_id": "g1", "instance_path": []},
             "name": "Puerta", "type": "component_instance", "layer": "L",
             "hidden": False, "classification": "door", "metadata": {},
             "metrics": []},
            {"entity": {"id": 2, "persistent_id": "g2", "instance_path": []},
             "name": "Puerta", "type": "group", "layer": "L", "hidden": False,
             "classification": "door", "metadata": {}, "metrics": []},
            # Grupo anidado DENTRO del grupo 2 ya contado: no doble.
            {"entity": {"id": 3, "persistent_id": "g3",
                        "instance_path": [{"type": "group", "id": 2}]},
             "name": "Marco", "type": "group", "layer": "L", "hidden": False,
             "classification": "door", "metadata": {}, "metrics": []},
            # Cara clasificada door: no cuenta como unidad.
            face(4, "f4", 1.0, cls="door"),
        ]
        profile = profile_min([{"rule_id": "r", "name": "R",
                                "quantity_type": "derived", "unit": "count",
                                "formula": {"metric": "count",
                                            "classification": "door"}}])
        result = run_takeoff(profile, make_snapshot(entities))["partidas"][0]
        self.assertAlmostEqual(result["value"], 2.0)
        self.assertEqual(result["entity_ref_count"], 2)


class TestDeterminismoYComparacion(unittest.TestCase):
    """Reproducibilidad y comparación de snapshots (§8.7)."""

    def test_hash_estable_ignorando_fecha(self):
        snap_a = make_snapshot([face(1, "p1", 13.2)])
        snap_b = make_snapshot([face(1, "p1", 13.2)])
        snap_b["captured_at"] = "2099-01-01T00:00:00Z"
        snap_b["snapshot_id"] = "otro"
        self.assertEqual(snapshot_hash(snap_a), snapshot_hash(snap_b))
        snap_c = make_snapshot([face(1, "p1", 13.3)])
        self.assertNotEqual(snapshot_hash(snap_a), snapshot_hash(snap_c))

    def test_informe_determinista(self):
        snap = make_snapshot([face(1, "p1", 13.2)])
        profile = get_builtin("albanileria")
        r1 = run_takeoff(profile, snap)
        r2 = run_takeoff(profile, snap)
        self.assertEqual(
            canonical_hash(r1["partidas"]), canonical_hash(r2["partidas"]))
        self.assertEqual(r1["reproducibility"]["snapshot_hash"],
                         r2["reproducibility"]["snapshot_hash"])

    def test_comparacion_entidades(self):
        old = make_snapshot([face(1, "p1", 13.2, cls="wall")],
                            totals={"face_area_net": 13.2})
        new_entities = [
            face(1, "p1", 15.0, cls="wall"),   # modificada (misma pid)
            face(2, "p2", 1.8, cls="window"),  # nueva
        ]
        new = make_snapshot(new_entities,
                            totals={"face_area_net": 16.8})
        result = compare_snapshots(old, new)
        self.assertFalse(result["same_geometry"])
        self.assertEqual(len(result["added"]), 1)
        self.assertEqual(result["added"][0]["persistent_id"], "p2")
        self.assertEqual(len(result["removed"]), 0)
        self.assertEqual(len(result["changed"]), 1)
        diff = result["changed"][0]["metrics_diff"]["area_net"]
        self.assertAlmostEqual(diff["abs"], 1.8, delta=1e-9)
        self.assertAlmostEqual(diff["pct"], 100.0 * 1.8 / 13.2, delta=1e-6)
        self.assertAlmostEqual(result["totals_diff"]["face_area_net"]["abs"],
                               3.6, delta=1e-9)

    def test_comparacion_detecta_eliminadas_y_clasificacion(self):
        old = make_snapshot([face(1, "p1", 13.2, cls="wall"),
                             face(2, "p2", 5.0, cls="floor")])
        new = make_snapshot([face(1, "p1", 13.2, cls="roof")])
        result = compare_snapshots(old, new)
        self.assertEqual(len(result["removed"]), 1)
        self.assertEqual(result["removed"][0]["persistent_id"], "p2")
        changed = result["changed"][0]
        self.assertTrue(changed["classification_changed"])
        self.assertEqual(changed["entity"]["old_classification"], "wall")
        self.assertEqual(changed["entity"]["new_classification"], "roof")

    def test_comparacion_regla_vs_geometria(self):
        old = make_snapshot([face(1, "p1", 13.2)])
        new = make_snapshot([face(1, "p1", 13.2)])
        old["qto_context"] = {"profile_id": "albanileria",
                              "profile_version": "1.0.0",
                              "params_hash": "aaa"}
        new["qto_context"] = {"profile_id": "albanileria",
                              "profile_version": "1.1.0",
                              "params_hash": "bbb"}
        result = compare_snapshots(old, new)
        # Misma geometría pero reglas distintas → no atribuir a geometría.
        self.assertTrue(result["same_geometry"])
        self.assertTrue(result["rule_changes"])
        self.assertIsNotNone(result["warning"])


if __name__ == "__main__":
    unittest.main()
