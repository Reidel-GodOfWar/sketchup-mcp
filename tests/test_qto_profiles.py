"""test_qto_profiles.py — Comportamiento de los perfiles integrados (v1.8.0).

Partidas del ROADMAP §8.4 con valores esperados calculados a mano:
superficies brutas/netas, deducción de aberturas, bloques por formato y
junta, mortero con dosificación del usuario, hormigón con desperdicio,
acero SOLO con despiece modelado y fuente, pintura por rendimiento,
baldosas, rodapié, recuentos, instalaciones por disciplina y costes que
exigen precio con fuente y vigencia.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.qto_engine import run_takeoff  # noqa: E402
from sketchup_mcp_server.qto_profiles import (  # noqa: E402
    builtin_index, get_builtin, validate_all_builtins,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_qto_engine import face, make_snapshot  # noqa: E402


def group(id_, pid, cls="door", volume=None, path=None, **meta):
    record = {
        "entity": {"id": id_, "persistent_id": pid,
                   "instance_path": path or []},
        "name": f"grupo-{id_}", "type": "group", "layer": "L",
        "hidden": False, "classification": cls,
        "metadata": meta or {}, "metrics": [],
    }
    if volume is not None:
        record["metrics"].append({"metric": "volume", "value": volume,
                                   "unit": "m3"})
    return record


def edge(id_, pid, length, cls=None, path=None, **meta):
    return {
        "entity": {"id": id_, "persistent_id": pid,
                   "instance_path": path or []},
        "name": f"edge-{id_}", "type": "edge", "layer": "L",
        "hidden": False, "classification": cls,
        "metadata": meta or {},
        "metrics": [{"metric": "length", "value": length, "unit": "m"}],
    }


def by_rule(report):
    return {p["rule_id"]: p for p in report["partidas"]}


class TestCatalogo(unittest.TestCase):

    def test_nueve_perfiles_validos(self):
        validate_all_builtins()  # no lanza
        ids = [p["profile_id"] for p in builtin_index()]
        self.assertEqual(len(ids), 9)
        self.assertIn("albanileria", ids)
        self.assertIn("presupuesto_analisis", ids)

    def test_version_inexistente(self):
        from sketchup_mcp_server.qto_engine import QtoError
        with self.assertRaises(QtoError):
            get_builtin("albanileria", "9.9.9")


class TestAlbanileria(unittest.TestCase):
    """Muro 15 m2 brutos / 13.2 netos + aberturas modeladas."""

    def setUp(self):
        self.snap = make_snapshot([
            face(1, "m1", 13.2, 15.0, cls="wall"),
            face(2, "v1", 1.8, cls="window"),
            face(3, "d1", 1.5, cls="door"),
        ])
        self.report = run_takeoff(get_builtin("albanileria"), self.snap)
        self.rules = by_rule(self.report)

    def test_superficies(self):
        self.assertAlmostEqual(self.rules["wall_gross_area"]["value"], 15.0)
        self.assertAlmostEqual(self.rules["wall_net_area"]["value"], 13.2)
        self.assertAlmostEqual(self.rules["openings_area"]["value"], 3.3)
        self.assertAlmostEqual(
            self.rules["wall_area_after_deduction"]["value"], 9.9, delta=1e-9)

    def test_tipos_de_cantidad_separados(self):
        self.assertEqual(self.rules["wall_net_area"]["quantity_type"],
                         "geometric_exact")
        self.assertEqual(self.rules["openings_area"]["quantity_type"],
                         "derived")
        self.assertEqual(self.rules["blocks_estimate"]["quantity_type"],
                         "estimated")
        self.assertEqual(self.rules["blocks_purchase"]["quantity_type"],
                         "purchase")

    def test_bloques_por_formato_y_junta(self):
        # 13.2 / ((0.40+0.015) × (0.20+0.015)) = 147.9406...
        self.assertAlmostEqual(self.rules["blocks_estimate"]["value"],
                               147.9406, delta=1e-3)
        # Compra: ceil(147.9406 × 1.03) = 153
        self.assertAlmostEqual(self.rules["blocks_purchase"]["value"], 153.0)
        self.assertTrue(self.rules["blocks_purchase"]["entity_refs"],
                        "la compra debe heredar las entidades de su base")

    def test_mortero_omitido_sin_dosificacion(self):
        mortar = self.rules["mortar_volume"]
        self.assertTrue(mortar["omitted"])
        self.assertIsNone(mortar["value"])
        self.assertTrue(any("param_missing" in w for w in mortar["warnings"]),
                        mortar["warnings"])

    def test_mortero_con_dosificacion_del_usuario(self):
        report = run_takeoff(get_builtin("albanileria"), self.snap,
                              param_overrides={"mortar_per_m2": {
                                  "value": 0.015, "source": "pliego obra",
                                  "author": "jefe de obra",
                                  "date": "2026-11-30",
                                  "notes": "1:4 dosificación ensayada"}})
        mortar = by_rule(report)["mortar_volume"]
        self.assertFalse(mortar["omitted"])
        self.assertAlmostEqual(mortar["value"], 13.2 * 0.015, delta=1e-9)
        self.assertEqual(mortar["unit"], "m3")
        self.assertEqual(mortar["params_used"][0]["source"], "pliego obra")

    def test_parametro_sin_fuente_en_estimada_se_omite(self):
        report = run_takeoff(get_builtin("albanileria"), self.snap,
                             param_overrides={"mortar_per_m2": {
                                 "value": 0.02}})
        mortar = by_rule(report)["mortar_volume"]
        self.assertTrue(mortar["omitted"])
        self.assertTrue(any("param_without_source" in str(w)
                            for w in mortar["warnings"]),
                        mortar["warnings"])


class TestHormigon(unittest.TestCase):
    """Volumen certificado, compra y acero SOLO modelado (§8.4)."""

    def setUp(self):
        self.snap = make_snapshot([
            group(1, "losa", cls="slab", volume=2.25),
            edge(2, "bar1", 5.0, cls="other", system="acero_despiece"),
            edge(3, "bar2", 3.0, cls="other", system="acero_despiece"),
        ])

    def test_volumenes_y_compra(self):
        rules = by_rule(run_takeoff(get_builtin("hormigon_estructura"),
                                    self.snap))
        self.assertAlmostEqual(
            rules["concrete_volume_certified"]["value"], 2.25)
        self.assertAlmostEqual(rules["concrete_volume_slabs"]["value"], 2.25)
        # ceil(2.25 × 1.02) = 3
        self.assertAlmostEqual(rules["concrete_purchase"]["value"], 3.0)
        self.assertEqual(rules["concrete_purchase"]["status"], "purchase")

    def test_acero_requiere_despiece_y_peso_con_fuente(self):
        # Sin peso lineal parametrizado: longitud sale, masa se omite.
        rules = by_rule(run_takeoff(get_builtin("hormigon_estructura"),
                                    self.snap))
        self.assertAlmostEqual(rules["steel_rebar_length"]["value"], 8.0)
        self.assertTrue(rules["steel_rebar_mass"]["omitted"])
        # Con peso lineal y fuente: masa = 8 × 0.888 = 7.104 kg.
        report = run_takeoff(get_builtin("hormigon_estructura"), self.snap,
                              param_overrides={"steel_kg_per_m": {
                                  "value": 0.888,
                                  "source": "tabla proveedor d12",
                                  "author": "estructura",
                                  "date": "2026-10-01", "notes": ""}})
        mass = by_rule(report)["steel_rebar_mass"]
        self.assertAlmostEqual(mass["value"], 7.104, delta=1e-6)
        self.assertEqual(mass["unit"], "kg")
        self.assertEqual(mass["quantity_type"], "estimated")

    def test_acero_sin_despiece_nunca_se_estima(self):
        snap = make_snapshot([group(1, "losa", cls="slab", volume=2.25)])
        report = run_takeoff(get_builtin("hormigon_estructura"), snap,
                             param_overrides={"steel_kg_per_m": {
                                 "value": 0.888,
                                 "source": "tabla proveedor d12",
                                 "author": "estructura",
                                 "date": "2026-10-01", "notes": ""}})
        rules = by_rule(report)
        self.assertTrue(rules["steel_rebar_length"]["omitted"],
                       "sin despiece modelado la longitud se omite")
        self.assertTrue(any("no_measured_source" in w
                            for w in rules["steel_rebar_length"]["warnings"]))
        # La masa tampoco: su base no existe.
        self.assertTrue(rules["steel_rebar_mass"]["omitted"])


class TestEncofradoYPavimentos(unittest.TestCase):

    def test_encofrado_solo_modelado(self):
        vacio = make_snapshot([])
        rules = by_rule(run_takeoff(get_builtin("encofrado"), vacio))
        self.assertTrue(rules["formwork_area"]["omitted"])
        snap = make_snapshot([face(1, "enc1", 30.0, cls="other",
                                   system="encofrado")])
        rules = by_rule(run_takeoff(get_builtin("encofrado"), snap))
        self.assertAlmostEqual(rules["formwork_area"]["value"], 30.0)
        self.assertAlmostEqual(rules["formwork_purchase"]["value"], 31.5,
                               delta=1e-9)

    def test_pavimentos(self):
        snap = make_snapshot([
            face(1, "pav", 20.0, cls="floor"),
            edge(2, "rod", 12.0, cls="other", system="rodapie"),
        ])
        rules = by_rule(run_takeoff(get_builtin("pavimentos_revestimientos"),
                                    snap))
        self.assertAlmostEqual(rules["floor_area_net"]["value"], 20.0)
        self.assertAlmostEqual(rules["flooring_purchase"]["value"], 21.0,
                               delta=1e-9)
        self.assertAlmostEqual(rules["skirting_length"]["value"], 12.0)
        self.assertTrue(rules["tiles_estimate"]["omitted"],
                        "sin formato de baldosa la partida se omite")
        report = run_takeoff(get_builtin("pavimentos_revestimientos"), snap,
                              param_overrides={
                                  "tile_length": {
                                      "value": 0.30,
                                      "source": "ficha ceramica",
                                      "author": "usuario", "date": "2026-12-01",
                                      "notes": "30x30"},
                                  "tile_width": {
                                      "value": 0.30,
                                      "source": "ficha ceramica",
                                      "author": "usuario", "date": "2026-12-01",
                                      "notes": "30x30"}})
        rules = by_rule(report)
        self.assertAlmostEqual(rules["tiles_estimate"]["value"],
                               20.0 / 0.09, delta=1e-6)
        # ceil(222.22 × 1.05) = 234
        self.assertAlmostEqual(rules["tiles_purchase"]["value"], 234.0)


class TestPintura(unittest.TestCase):

    def test_pintura_por_rendimiento(self):
        snap = make_snapshot([
            face(1, "muro", 13.2, cls="wall"),
            face(2, "cubre", 10.0, cls="roof"),
        ])
        rules = by_rule(run_takeoff(get_builtin("pintura_impermeabilizacion"),
                                    snap))
        self.assertAlmostEqual(rules["wall_painted_area"]["value"], 13.2)
        self.assertAlmostEqual(rules["roof_waterproof_area"]["value"], 10.0)
        # 13.2 × 0.12 l/m2 × 2 manos × 1.05 = 3.3264 l
        self.assertAlmostEqual(rules["paint_volume"]["value"], 3.3264,
                               delta=1e-6)
        self.assertEqual(rules["paint_volume"]["unit"], "l")
        # ceil(3.3264 / 4 l por envase) = 1 envase
        self.assertAlmostEqual(rules["paint_cans_purchase"]["value"], 1.0)
        self.assertTrue(rules["waterproof_volume"]["omitted"],
                       "sin rendimiento del producto no se estima")
        report = run_takeoff(get_builtin("pintura_impermeabilizacion"), snap,
                              param_overrides={
                                  "waterproof_liters_per_m2": {
                                      "value": 0.35,
                                      "source": "ficha impermeabilizante X",
                                      "author": "usuario",
                                      "date": "2026-11-02", "notes": "2 manos"}})
        rules = by_rule(report)
        self.assertAlmostEqual(rules["waterproof_volume"]["value"], 3.5,
                               delta=1e-9)


class TestRecuentosEInstalaciones(unittest.TestCase):

    def test_carpinteria_cuenta_unidades(self):
        snap = make_snapshot([
            group(1, "puerta", cls="door"),
            group(2, "ventana", cls="window"),
            group(3, "mueble", cls="furniture"),
        ])
        rules = by_rule(run_takeoff(get_builtin("carpinteria_equipamiento"),
                                    snap))
        self.assertAlmostEqual(rules["door_units"]["value"], 1.0)
        self.assertAlmostEqual(rules["window_units"]["value"], 1.0)
        self.assertAlmostEqual(rules["furniture_units"]["value"], 1.0)
        self.assertAlmostEqual(rules["door_packages_purchase"]["value"], 1.0)

    def test_instalaciones_por_disciplina_y_sistema(self):
        snap = make_snapshot([
            edge(1, "tub", 5.0, discipline="instalaciones",
                 system="tuberia"),
            edge(2, "canal", 3.0, discipline="instalaciones",
                 system="canalizacion"),
            group(3, "aparato", cls="other", discipline="instalaciones",
                  system="aparatos"),
        ])
        rules = by_rule(run_takeoff(get_builtin("instalaciones"), snap))
        self.assertAlmostEqual(rules["pipe_length"]["value"], 5.0)
        self.assertAlmostEqual(rules["conduit_length"]["value"], 3.0)
        self.assertAlmostEqual(
            rules["installations_total_length"]["value"], 8.0, delta=1e-9)
        self.assertAlmostEqual(rules["fixture_units"]["value"], 1.0)
        self.assertAlmostEqual(rules["pipe_purchase"]["value"], 5.25,
                               delta=1e-9)


class TestPresupuesto(unittest.TestCase):
    """Sin precios universales: los costes exigen TU fuente (§8)."""

    def setUp(self):
        self.snap = make_snapshot([
            face(1, "muro", 13.2, cls="wall"),
            group(2, "losa", cls="slab", volume=2.25),
            group(3, "puerta", cls="door"),
            group(4, "ventana", cls="window"),
        ])

    def test_costes_omitidos_sin_precio(self):
        rules = by_rule(run_takeoff(get_builtin("presupuesto_analisis"),
                                    self.snap))
        for rule_id in ("masonry_cost", "concrete_cost", "openings_cost"):
            partida = rules[rule_id]
            self.assertTrue(partida["omitted"], rule_id)
            self.assertTrue(any("param_missing" in w
                                for w in partida["warnings"]), rule_id)

    def test_costes_con_precio_con_fuente(self):
        report = run_takeoff(get_builtin("presupuesto_analisis"), self.snap,
                              param_overrides={
                                  "unit_price_masonry_eur": {
                                      "value": 500.0,
                                      "source": "contrato 2026-12-01",
                                      "author": "jefe obra",
                                      "date": "2026-12-01",
                                      "notes": "vigente 90 dias"},
                                  "unit_price_concrete_eur": {
                                      "value": 90.0,
                                      "source": "proveedor hormigon",
                                      "author": "compras",
                                      "date": "2026-11-15",
                                      "notes": ""},
                                  "unit_price_opening_eur": {
                                      "value": 350.0,
                                      "source": "carpinteria presupuesto",
                                      "author": "compras",
                                      "date": "2026-11-20",
                                      "notes": ""}})
        rules = by_rule(report)
        self.assertAlmostEqual(rules["masonry_cost"]["value"], 6600.0)
        self.assertAlmostEqual(rules["concrete_cost"]["value"], 202.5)
        self.assertAlmostEqual(rules["openings_cost"]["value"], 700.0)
        self.assertEqual(rules["masonry_cost"]["unit"], "eur")
        self.assertEqual(rules["masonry_cost"]["status"], "estimated")
        self.assertEqual(
            rules["masonry_cost"]["params_used"][0]["date"], "2026-12-01")

    def test_precio_sin_fuente_rechazado(self):
        report = run_takeoff(get_builtin("presupuesto_analisis"), self.snap,
                             param_overrides={
                                 "unit_price_masonry_eur": {"value": 500.0}})
        self.assertTrue(by_rule(report)["masonry_cost"]["omitted"])


class TestArquitectura(unittest.TestCase):

    def test_hoja_resumen(self):
        snap = make_snapshot([
            face(1, "muro", 13.2, cls="wall"),
            face(2, "suelo", 20.0, cls="floor"),
            face(3, "cubre", 10.0, cls="roof"),
            group(4, "losa", cls="slab", volume=2.25),
        ])
        report = run_takeoff(get_builtin("arquitectura"), snap)
        rules = by_rule(report)
        self.assertAlmostEqual(rules["wall_net_area"]["value"], 13.2)
        self.assertAlmostEqual(rules["floor_area_net"]["value"], 20.0)
        self.assertAlmostEqual(rules["roof_area_net"]["value"], 10.0)
        self.assertAlmostEqual(rules["total_volume_certified"]["value"], 2.25)
        # Resumen por clasificación (§8.6) desde los registros.
        self.assertAlmostEqual(
            report["summary"]["area_by_classification"]["wall"], 13.2)
        # Escaleras y habitaciones: no modeladas → omitidas con aviso.
        self.assertTrue(rules["staircase_count"]["omitted"])
        self.assertTrue(rules["room_count"]["omitted"])


if __name__ == "__main__":
    unittest.main()
