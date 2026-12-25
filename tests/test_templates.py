"""test_templates.py — Tests unitarios (sin mock) del módulo de plantillas
paramétricas v1.3.0: catálogo, validación de parámetros con mensajes
accionables, conversión de unidades y expansión a secuencias de comandos
(con $ref y booleanas donde corresponde).
"""

from __future__ import annotations

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(os.path.dirname(TESTS_DIR), "server")
sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.core import UNIT_TO_INCHES  # noqa: E402
from sketchup_mcp_server.templates import (  # noqa: E402
    TemplateError,
    build_commands,
    catalog,
    validate_params,
)

M = UNIT_TO_INCHES["m"]


class TestCatalog(unittest.TestCase):
    def test_eight_templates_listed(self):
        cat = catalog()
        names = [t["name"] for t in cat]
        self.assertEqual(names, sorted([
            "casa", "edificio", "mesa", "silla",
            "escalera", "valla", "estanteria", "marco",
        ]))

    def test_catalog_params_have_defaults_and_ranges(self):
        cat = {t["name"]: t for t in catalog()}
        self.assertIn("plantas", cat["casa"]["params"])
        self.assertEqual(cat["casa"]["params"]["plantas"]["default"], 1)
        self.assertEqual(cat["casa"]["params"]["techo"]["choices"],
                         ["plano", "dos_aguas"])
        self.assertEqual(cat["mesa"]["params"]["ancho"]["default"], 1.6)
        self.assertEqual(cat["mesa"]["params"]["ancho"]["unit"], "m")
        # los rangos se muestran en metros
        self.assertAlmostEqual(cat["mesa"]["params"]["ancho"]["min"], 0.3, places=3)


class TestValidation(unittest.TestCase):
    def test_unknown_template_lists_available(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("barco", None, M)
        self.assertIn("casa", str(ctx.exception))
        self.assertIn("mesa", str(ctx.exception))

    def test_unknown_param_lists_valid(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("mesa", {"ancho": 1.0, "color": "rojo"}, M)
        self.assertIn("color", str(ctx.exception))
        self.assertIn("ancho", str(ctx.exception))

    def test_defaults_applied_and_converted(self):
        p = validate_params("mesa", None, M)
        self.assertAlmostEqual(p["ancho"], 1.6 * M, places=4)
        self.assertAlmostEqual(p["grosor_tablero"], 0.04 * M, places=6)

    def test_unit_conversion_cm(self):
        cm = UNIT_TO_INCHES["cm"]
        p = validate_params("mesa", {"ancho": 200.0}, cm)  # 200 cm = 2 m
        self.assertAlmostEqual(p["ancho"], 2.0 * M, places=4)

    def test_range_error_shows_user_unit(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("mesa", {"ancho": 0.05}, M)  # < 0.3 m
        msg = str(ctx.exception)
        self.assertIn("fuera de rango", msg)
        self.assertIn("0.3 m", msg)  # el mínimo se muestra en la unidad del usuario

    def test_choice_validation(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("casa", {"techo": "cupula"}, M)
        self.assertIn("dos_aguas", str(ctx.exception))
        p = validate_params("casa", {"techo": "dos_aguas"}, M)
        self.assertEqual(p["techo"], "dos_aguas")

    def test_int_validation(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("casa", {"plantas": 2.5}, M)
        self.assertIn("entero", str(ctx.exception))
        with self.assertRaises(TemplateError):
            validate_params("casa", {"plantas": 9}, M)  # máx 3

    def test_marco_too_thin_rejected(self):
        # valores dentro de rango individual pero el bastidor no cabe
        with self.assertRaises(TemplateError) as ctx:
            validate_params("marco", {"ancho": 0.3, "alto": 0.9,
                                       "grosor_bastidor": 0.16}, M)
        self.assertIn("bastidor", str(ctx.exception))

    def test_casa_door_wider_than_house_rejected(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("casa", {"ancho": 2.5, "puerta_ancho": 2.6}, M)
        self.assertIn("puerta_ancho", str(ctx.exception))
        self.assertIn("menor", str(ctx.exception))

    def test_non_numeric_rejected(self):
        with self.assertRaises(TemplateError) as ctx:
            validate_params("mesa", {"ancho": "muy ancho"}, M)
        self.assertIn("numérico", str(ctx.exception))


class TestExpansion(unittest.TestCase):
    def _build(self, template, params=None, position=None):
        validated = validate_params(template, params, M)
        return build_commands(template, validated, position or [0.0, 0.0, 0.0])

    def test_mesa_expansion(self):
        cmds = self._build("mesa")
        groups = [c for c in cmds if c["command"] == "add_group"]
        boxes = [c for c in cmds if c["command"] == "add_box"]
        self.assertEqual(len(groups), 5)  # tablero + 4 patas
        self.assertEqual(len(boxes), 5)
        # cada caja va DENTRO de su grupo vía $ref
        for box in boxes:
            parent = box["args"]["parent"]
            self.assertIsInstance(parent, dict)
            self.assertIn("$ref", parent)
            self.assertIsInstance(parent["$ref"], int)
        # el tablero es el primer grupo: la primera caja apunta al paso 0
        self.assertEqual(boxes[0]["args"]["parent"], {"$ref": 0})
        # dimensiones convertidas a pulgadas
        self.assertAlmostEqual(boxes[0]["args"]["width"], 1.6 * M, places=3)

    def test_marco_uses_boolean_subtract_with_refs(self):
        cmds = self._build("marco")
        subs = [c for c in cmds if c["command"] == "boolean_subtract"]
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]["args"]["entity_a"], {"$ref": 0})
        self.assertEqual(subs[0]["args"]["entity_b"], {"$ref": 2})

    def test_valla_uses_array_copy(self):
        cmds = self._build("valla", {"largo": 10.0})
        arrays = [c for c in cmds if c["command"] == "array_copy"]
        self.assertEqual(len(arrays), 1)
        # 10 m / 2 m = 6 postes -> 5 copias
        self.assertEqual(arrays[0]["args"]["count"], 5)

    def test_casa_includes_door_and_window_subtracts(self):
        cmds = self._build("casa", {"ventanas": 2})
        subs = [c for c in cmds if c["command"] == "boolean_subtract"]
        # 1 puerta + 2 ventanas frontales + 2 traseras = 5 restas
        self.assertEqual(len(subs), 5)
        self.assertEqual(subs[0]["args"]["result_name"], "Casa muro frontal p1")

    def test_casa_skips_windows_overlapping_door(self):
        # 1 ventana centrada pisa el hueco de la puerta en la fachada:
        # se omite (queda la puerta + la ventana trasera)
        cmds = self._build("casa", {"ventanas": 1})
        subs = [c for c in cmds if c["command"] == "boolean_subtract"]
        self.assertEqual(len(subs), 2)

    def test_casa_gable_roof_uses_push_pull(self):
        cmds = self._build("casa", {"techo": "dos_aguas"})
        faces = [c for c in cmds if c["command"] == "draw_face"]
        pulls = [c for c in cmds if c["command"] == "push_pull"]
        self.assertEqual(len(faces), 1)
        self.assertEqual(len(pulls), 1)
        face_step = cmds.index(faces[0])
        self.assertEqual(pulls[0]["args"]["entity_id"], {"$ref": face_step})
        # el caballete está a la mitad del ancho y extruye todo el fondo
        self.assertAlmostEqual(pulls[0]["args"]["distance"], 10.0 * M, places=3)

    def test_position_offset_applied(self):
        # build_commands recibe la posición ya en pulgadas (como hace la
        # herramienta build_from_template tras convertir con unit_factor)
        cmds = self._build("mesa", None, position=[1.0 * M, 2.0 * M, 0.5 * M])
        first_box = next(c for c in cmds if c["command"] == "add_box")
        self.assertAlmostEqual(first_box["args"]["origin"][0], 1.0 * M, places=3)
        self.assertAlmostEqual(first_box["args"]["origin"][1], 2.0 * M, places=3)
        # la primera caja de la mesa es el tablero: (altura - grosor) + offset
        expected_z = (0.75 - 0.04 + 0.5) * M
        self.assertAlmostEqual(first_box["args"]["origin"][2], expected_z, places=3)

    def test_edificio_two_commands_per_floor(self):
        cmds = self._build("edificio", {"plantas": 3})
        boxes = [c for c in cmds if c["command"] == "add_box"]
        self.assertEqual(len(boxes), 6)  # prisma + losa por planta

    def test_escalera_step_count(self):
        cmds = self._build("escalera", {"altura_total": 2.6})
        boxes = [c for c in cmds if c["command"] == "add_box"]
        # 2.6 / 0.18 = 14.4 -> 14 peldaños
        self.assertEqual(len(boxes), 14)
        # el último peldaño llega exactamente a la altura total
        self.assertAlmostEqual(boxes[-1]["args"]["height"], 2.6 * M, places=3)


if __name__ == "__main__":
    unittest.main()
