"""test_construction_systems.py — Tests de la biblioteca de sistemas
constructivos (v1.10.0).

La biblioteca es DECLARATIVA y se expande a batches existentes: estos
tests verifican la EXPANSIÓN sin ejecutar nada en SketchUp:

- Catálogo íntegro con parámetros/enlace a reglas.
- Validación de parámetros con mensajes accionables.
- Cadena $ref+path correcta (aberturas referencing muros/habitación).
- Unidades: conversión m→in coherente con las herramientas v1.9.
- Distribución determinista de aberturas y sus guardas.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.construction_systems import (  # noqa: E402
    SystemError,
    SYSTEMS,
    build_system_commands,
    list_systems,
)

M_IN = 1000.0 / 25.4  # pulgadas por metro
KNOWN_COMMANDS = {
    "create_wall", "create_floor", "create_roof", "create_opening",
    "create_staircase", "create_beam", "create_column", "create_slab",
    "create_room", "create_grid", "create_building_level",
    "create_array_pattern",
}


def build(system_id, params=None, unit="m", factor=M_IN):
    return build_system_commands(system_id, params, factor, unit)


class TestCatalogo(unittest.TestCase):

    def test_catalogo_cuatro_sistemas(self):
        systems = list_systems()
        ids = [s["id"] for s in systems]
        self.assertEqual(set(ids), {"muro_aberturas", "habitacion_matriz",
                                    "forjado_vigado", "estructura_plantas"})
        self.assertEqual(len(ids), len(SYSTEMS))
        # sin duplicados
        self.assertEqual(len(ids), len(set(ids)))

    def test_cada_sistema_enlaza_reglas(self):
        for system in list_systems():
            self.assertTrue(system["qto"]["profile"],
                            f"{system['id']} sin perfil QTO")
            self.assertTrue(system["qto"]["notes"])
            self.assertTrue(system["components"])
            for name in system["components"]:
                self.assertIn(name, KNOWN_COMMANDS)

    def test_sistema_inexistente_error_claro(self):
        with self.assertRaises(SystemError) as ctx:
            build("rascacielos")
        self.assertIn("muro_aberturas", str(ctx.exception))  # sugiere

    def test_parametros_desconocidos_rechazados(self):
        with self.assertRaises(SystemError) as ctx:
            build("muro_aberturas", {"pisos": 3})
        self.assertIn("desconocidos", str(ctx.exception))


class TestMuroAberturas(unittest.TestCase):

    def test_batch_minimo_solo_muro(self):
        result = build("muro_aberturas", {
            "origin": [0, 0, 0], "length": 5.0, "height": 2.7,
            "thickness": 0.15, "door": "no", "windows_count": 0})
        cmds = result["commands"]
        self.assertEqual(len(cmds), 1)
        self.assertEqual(cmds[0]["command"], "create_wall")
        args = cmds[0]["args"]
        self.assertAlmostEqual(args["length"], 5.0 * M_IN)
        self.assertAlmostEqual(args["height"], 2.7 * M_IN)
        self.assertAlmostEqual(args["thickness"], 0.15 * M_IN)

    def test_batch_puerta_y_ventanas(self):
        result = build("muro_aberturas", {
            "length": 6.0, "door": "yes", "windows_count": 2,
            "window_width": 1.2})
        cmds = result["commands"]
        # 1 muro + 2 ventanas + 1 puerta (la puerta SIEMPRE al final:
        # su arranque en el suelo parte el contorno de la cara)
        self.assertEqual(len(cmds), 4)
        self.assertEqual(cmds[0]["command"], "create_wall")
        self.assertEqual(cmds[1]["command"], "create_opening")
        self.assertEqual(cmds[1]["args"]["opening_type"], "window")
        self.assertEqual(cmds[2]["args"]["opening_type"], "window")
        self.assertEqual(cmds[3]["args"]["opening_type"], "door")
        self.assertTrue(cmds[3]["args"]["centered"])
        # encadenado por $ref+path: cada abertura toma el muro RENOvado
        # del paso anterior (create_opening recrea el muro al certificar
        # la resta)
        self.assertEqual(cmds[1]["args"]["entity_id"],
                         {"$ref": 0, "path": "entity"})
        self.assertEqual(cmds[2]["args"]["entity_id"],
                         {"$ref": 1, "path": "entity"})
        self.assertEqual(cmds[3]["args"]["entity_id"],
                         {"$ref": 2, "path": "entity"})
        # offsets dentro del muro, ventanas ordenadas y separadas
        offsets = [cmds[1]["args"]["offset"], cmds[2]["args"]["offset"]]
        self.assertLess(offsets[0], offsets[1])
        for off in offsets:
            self.assertGreaterEqual(off, 0.30 * M_IN - 1e-6)
            self.assertLessEqual(off + 1.2 * M_IN, 6.0 * M_IN + 1e-6)

    def test_metadatos_viajan_al_muro(self):
        result = build("muro_aberturas", {
            "level": "N1", "zone": "Salón", "system": "bloque"})
        self.assertEqual(result["commands"][0]["args"]["level"], "N1")
        self.assertEqual(result["commands"][0]["args"]["zone"], "Salón")
        self.assertEqual(result["commands"][0]["args"]["system"], "bloque")
        self.assertEqual(result["pieces"]["qto_profile"], "albanileria")

    def test_ventanas_que_no_caban_rechazadas(self):
        with self.assertRaises(SystemError) as ctx:
            build("muro_aberturas", {
                "length": 2.0, "windows_count": 6, "window_width": 1.2,
                "door": "no"})
        self.assertIn("no caben", str(ctx.exception))

    def test_muro_corto_para_ventanas(self):
        with self.assertRaises(SystemError) as ctx:
            build("muro_aberturas", {"length": 0.2, "windows_count": 1,
                                     "door": "no"})
        self.assertIn("demasiado corto", str(ctx.exception))

    def test_puerta_que_no_cabe_rechazada(self):
        with self.assertRaises(SystemError) as ctx:
            build("muro_aberturas", {"length": 0.5})
        self.assertIn("vano de la puerta", str(ctx.exception))

    def test_ventanas_evitan_el_vano_de_la_puerta(self):
        # 2 ventanas + puerta centrada: una a cada lado del vano
        result = build("muro_aberturas", {
            "length": 6.0, "windows_count": 2, "window_width": 1.2,
            "door_width": 0.9, "door": "yes"})
        cmds = result["commands"]
        wins = [c for c in cmds if c["args"].get("opening_type") == "window"]
        door_start = (6.0 - 0.9) / 2.0
        door_end = door_start + 0.9
        for w in wins:
            x0 = w["args"]["offset"] / M_IN
            x1 = x0 + 1.2
            overlaps = x1 > door_start and x0 < door_end
            self.assertFalse(overlaps,
                             f"ventana {x0:.2f}..{x1:.2f} solapa la puerta "
                             f"{door_start:.2f}..{door_end:.2f}")
            self.assertGreaterEqual(x0, 0.30 - 1e-9)  # margen extremo
            self.assertLessEqual(x1, 6.0 - 0.30 + 1e-9)


class TestHabitacionMatriz(unittest.TestCase):

    def test_habitacion_con_suelo_y_aberturas(self):
        result = build("habitacion_matriz", {
            "width": 4.0, "depth": 3.0, "height": 2.7,
            "wall_thickness": 0.15, "floor_thickness": 0.12,
            "windows_count": 1})
        cmds = result["commands"]
        self.assertEqual(cmds[0]["command"], "create_room")
        self.assertAlmostEqual(cmds[0]["args"]["floor_thickness"],
                                0.12 * M_IN)
        # puerta en el muro FRONTAL (walls.0), ventana en el IZQUIERDO
        self.assertEqual(cmds[1]["args"]["entity_id"],
                         {"$ref": 0, "path": "walls.0"})
        self.assertEqual(cmds[2]["args"]["entity_id"],
                         {"$ref": 0, "path": "walls.2"})
        self.assertAlmostEqual(cmds[2]["args"]["offset"],
                               0.30 * M_IN                 # margen
                               + (3.0 - 0.60 - 1.2) * M_IN / 2.0,
                               delta=1e-6)

    def test_habitacion_sin_aberturas(self):
        result = build("habitacion_matriz", {
            "door": "no", "windows_count": 0, "floor_thickness": 0.0})
        self.assertEqual(len(result["commands"]), 1)


class TestForjadoVigado(unittest.TestCase):

    def test_losa_y_cuatro_vigas(self):
        result = build("forjado_vigado", {
            "width": 5.0, "depth": 4.0, "thickness": 0.15,
            "beam_width": 0.2, "beam_height": 0.3})
        cmds = result["commands"]
        self.assertEqual(cmds[0]["command"], "create_slab")
        beams = [c for c in cmds[1:] if c["command"] == "create_beam"]
        self.assertEqual(len(beams), 4)
        # vigas colgadas BAJO la losa
        self.assertAlmostEqual(beams[0]["args"]["origin"][2],
                                0.0 - 0.3 * M_IN)
        # vigas Y acortadas al hueco interior (sin solape en esquinas)
        inner = beams[2]["args"]
        self.assertAlmostEqual(inner["length"],
                                (4.0 - 2 * 0.2) * M_IN, delta=1e-6)
        self.assertEqual(inner["direction"], "y")

    def test_sin_vigas_cuando_se_pide(self):
        result = build("forjado_vigado", {"with_beams": "no"})
        self.assertEqual(len(result["commands"]), 1)

    def test_viga_grande_para_losa_rechazada(self):
        with self.assertRaises(SystemError):
            build("forjado_vigado", {"depth": 0.30, "beam_width": 0.2})


class TestEstructuraPlantas(unittest.TestCase):

    def test_tres_plantas_niveles_y_losas(self):
        result = build("estructura_plantas", {
            "levels_count": 3, "level_height": 3.0, "width": 8.0,
            "depth": 6.0, "slab_thickness": 0.15})
        cmds = result["commands"]
        self.assertEqual(len(cmds), 6)  # 3 niveles + 3 losas
        for i in range(3):
            level = cmds[2 * i]
            slab = cmds[2 * i + 1]
            self.assertEqual(level["command"], "create_building_level")
            self.assertEqual(level["args"]["name"], f"N{i + 1}")
            self.assertAlmostEqual(level["args"]["elevation"],
                                    3.0 * i * M_IN)
            self.assertEqual(slab["command"], "create_slab")
            self.assertEqual(slab["args"]["level"], f"N{i + 1}")
            self.assertAlmostEqual(slab["args"]["origin"][2],
                                    3.0 * i * M_IN)

    def test_prefijo_de_nivel(self):
        result = build("estructura_plantas",
                       {"levels_count": 2, "level_prefix": "P"})
        self.assertEqual(result["commands"][0]["args"]["name"], "P1")
        self.assertEqual(result["commands"][2]["args"]["name"], "P2")


class TestUnidadesYDeterminismo(unittest.TestCase):

    def test_conversion_cm(self):
        result_m = build("muro_aberturas", {"length": 5.0, "door": "no",
                                            "windows_count": 0})
        result_cm = build("muro_aberturas", {"length": 500.0, "door": "no",
                                             "windows_count": 0},
                          unit="cm", factor=M_IN / 100.0)
        self.assertEqual(result_m["commands"], result_cm["commands"])

    def test_expansion_determinista(self):
        a = build("muro_aberturas", {"length": 6.0, "windows_count": 3})
        b = build("muro_aberturas", {"length": 6.0, "windows_count": 3})
        self.assertEqual(a["commands"], b["commands"])

    def test_origen_invalido_rechazado(self):
        with self.assertRaises(SystemError):
            build("muro_aberturas", {"origin": [0, 0]})
        with self.assertRaises(SystemError):
            build("muro_aberturas", {"origin": "casa"})

    def test_rangos_de_parametros(self):
        with self.assertRaises(SystemError) as ctx:
            build("muro_aberturas", {"height": 100.0})
        self.assertIn("fuera de rango", str(ctx.exception))
        with self.assertRaises(SystemError):
            build("muro_aberturas", {"windows_count": "muchas"})
        with self.assertRaises(SystemError):
            build("estructura_plantas", {"levels_count": 0})


if __name__ == "__main__":
    unittest.main()
