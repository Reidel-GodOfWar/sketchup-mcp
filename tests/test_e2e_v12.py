"""test_e2e_v12.py — Tests E2E de las novedades v1.2.0 contra el mock de
SketchUp: matrices de copias (lineal y radial), selección avanzada, cotas,
planos de sección, estilos, sombras, opciones de renderizado, biblioteca de
componentes, paginación de list_entities y estilo de draw_text.

Arranca sketchup_mock.rb (plugin real) como subproceso y habla el protocolo
JSON-lines con el bridge real.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")

sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402


import sec_helper


def start_mock(port: int) -> subprocess.Popen:
    sec_dir = sec_helper.prepare_security_env('v12')
    proc = subprocess.Popen(
        [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port),
         "--ruby-exec"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                sec_helper.default_credentials(sec_dir)
                return proc
        except OSError:
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"El mock murió al arrancar:\n{out}")
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("El mock no abrió el puerto a tiempo.")


def stop_mock(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


class TestV120Arrays(unittest.TestCase):
    """Matrices de copias lineal y radial."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9881)
        cls.bridge = SketchupBridge(port=9881, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        # Cada test parte de un modelo limpio (los tests no comparten estado).
        self.bridge.call("new_model", {"discard_changes": True})

    def test_array_copy_linear(self):
        group = self.bridge.call("add_group", {"name": "Poste"})
        result = self.bridge.call("array_copy", {
            "entity_id": group["id"], "vector": [10, 0, 0], "count": 4,
        })
        self.assertEqual(result["count"], 4)
        self.assertEqual(len(result["copies"]), 4)
        for c in result["copies"]:
            self.assertEqual(c["type"], "component")
        # 1 original + 4 copias en el nivel superior del modelo.
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 5)

    def test_array_copy_count_validation(self):
        group = self.bridge.call("add_group")
        for bad in (0, -3, 1001):
            with self.assertRaises(BridgeError) as ctx:
                self.bridge.call("array_copy", {
                    "entity_id": group["id"], "vector": [1, 0, 0], "count": bad,
                })
            self.assertIn("count", str(ctx.exception))

    def test_array_copy_rejects_null_vector(self):
        group = self.bridge.call("add_group")
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("array_copy", {
                "entity_id": group["id"], "vector": [0, 0, 0], "count": 2,
            })
        self.assertIn("vector", str(ctx.exception))

    def test_array_copy_rejects_face(self):
        face = self.bridge.call("draw_face", {"points": [
            [0, 0, 0], [5, 0, 0], [5, 5, 0],
        ]})
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("array_copy", {
                "entity_id": face["id"], "vector": [1, 0, 0], "count": 2,
            })
        self.assertIn("grupos y componentes", str(ctx.exception))

    def test_array_copy_radial(self):
        group = self.bridge.call("add_group", {"name": "Pilar"})
        result = self.bridge.call("array_copy_radial", {
            "entity_id": group["id"], "count": 6,
            "center": [0, 0, 0], "total_angle": 360,
        })
        self.assertEqual(result["count"], 6)
        self.assertEqual(result["total_angle"], 360.0)
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 7)  # original + 6 copias

    def test_array_copy_radial_default_axis_z(self):
        # Sin axis/center: por defecto eje Z por el origen; no debe fallar.
        group = self.bridge.call("add_group")
        result = self.bridge.call("array_copy_radial", {
            "entity_id": group["id"], "count": 3, "total_angle": 90,
        })
        self.assertEqual(result["count"], 3)


class TestV120Selection(unittest.TestCase):
    """Selección avanzada: por tipo, capa y caja."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9882)
        cls.bridge = SketchupBridge(port=9882, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        # Cada test parte de un modelo limpio (los tests no comparten estado).
        self.bridge.call("new_model", {"discard_changes": True})

    def test_select_by_type(self):
        self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [10, 0, 0]})
        self.bridge.call("draw_edge", {"start": [0, 1, 0], "end": [10, 1, 0]})
        self.bridge.call("draw_face", {"points": [[0, 5, 0], [5, 5, 0], [5, 9, 0]]})
        result = self.bridge.call("select_by_type", {"type": "edge"})
        self.assertEqual(result["matched"], 2)
        sel = self.bridge.call("get_selection")
        self.assertEqual(sel["count"], 2)
        for e in sel["entities"]:
            self.assertEqual(e["type"], "edge")

    def test_select_by_type_add_mode(self):
        self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [10, 0, 0]})
        self.bridge.call("draw_edge", {"start": [0, 1, 0], "end": [10, 1, 0]})
        self.bridge.call("draw_face", {"points": [[0, 5, 0], [5, 5, 0], [5, 9, 0]]})
        self.bridge.call("select_by_type", {"type": "edge"})
        result = self.bridge.call("select_by_type", {"type": "face", "add": True})
        self.assertEqual(result["matched"], 1)
        sel = self.bridge.call("get_selection")
        self.assertEqual(sel["count"], 3)  # 2 edges + 1 face

    def test_select_by_type_alias_component(self):
        self.bridge.call("add_group")
        result = self.bridge.call("select_by_type", {"type": "group"})
        self.assertEqual(result["matched"], 1)

    def test_select_by_type_invalid(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("select_by_type", {"type": "unicornio"})
        self.assertIn("tipos válidos", str(ctx.exception))

    def test_select_by_layer(self):
        self.bridge.call("add_layer", {"name": "Mobiliario"})
        face = self.bridge.call("draw_face", {"points": [[0, 0, 0], [2, 0, 0], [2, 2, 0]]})
        self.bridge.call("draw_face", {"points": [[5, 0, 0], [7, 0, 0], [7, 2, 0]]})
        self.bridge.call("set_entity_layer", {"entity_id": face["id"], "layer": "Mobiliario"})
        result = self.bridge.call("select_by_layer", {"layer": "Mobiliario"})
        self.assertEqual(result["matched"], 1)
        sel = self.bridge.call("get_selection")
        self.assertEqual(sel["count"], 1)

    def test_select_by_layer_unknown_hint(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("select_by_layer", {"layer": "NoExiste"})
        self.assertIn("capas disponibles", str(ctx.exception))

    def test_select_by_bounds_contains(self):
        # Cara dentro de la caja [0,10]x[0,10]x[0,10] y cara fuera (x=50).
        self.bridge.call("draw_face", {"points": [[1, 1, 0], [4, 1, 0], [4, 4, 0]]})
        self.bridge.call("draw_face", {"points": [[50, 50, 0], [53, 50, 0], [53, 53, 0]]})
        result = self.bridge.call("select_by_bounds", {
            "min": [0, 0, 0], "max": [10, 10, 10],
        })
        self.assertEqual(result["matched"], 1)
        sel = self.bridge.call("get_selection")
        self.assertEqual(sel["count"], 1)

    def test_select_by_bounds_partial(self):
        # Cara completamente dentro y cara que SOLO intersecta la caja
        # (de 8 a 12): estricto selecciona solo la contenida; parcial, ambas.
        self.bridge.call("draw_face", {"points": [[1, 1, 0], [4, 1, 0], [4, 4, 0]]})
        self.bridge.call("draw_face", {"points": [[8, 8, 0], [12, 8, 0], [12, 12, 0]]})
        strict = self.bridge.call("select_by_bounds", {
            "min": [0, 0, 0], "max": [10, 10, 10], "partial": False,
        })
        self.assertEqual(strict["matched"], 1)
        partial = self.bridge.call("select_by_bounds", {
            "min": [0, 0, 0], "max": [10, 10, 10], "partial": True,
        })
        self.assertEqual(partial["matched"], 2)


class TestV120DimensionsSectionsText(unittest.TestCase):
    """Cotas lineales, planos de sección y estilo de draw_text."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9883)
        cls.bridge = SketchupBridge(port=9883, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_add_dimension(self):
        dim = self.bridge.call("add_dimension", {
            "start": [0, 0, 0], "end": [96, 0, 0],
        })
        self.assertEqual(dim["type"], "dimension")
        self.assertIsInstance(dim["id"], int)

    def test_add_dimension_with_offset(self):
        dim = self.bridge.call("add_dimension", {
            "start": [0, 0, 0], "end": [0, 96, 0], "offset": [0, 0, 24],
        })
        self.assertEqual(dim["type"], "dimension")

    def test_dimension_listed_as_entity(self):
        self.bridge.call("add_dimension", {"start": [0, 0, 0], "end": [10, 0, 0]})
        listing = self.bridge.call("list_entities", {"limit": 50})
        types = [e["type"] for e in listing["entities"]]
        self.assertIn("dimension", types)

    def test_add_section_plane_default_normal(self):
        sp = self.bridge.call("add_section_plane", {"point": [0, 0, 48]})
        self.assertEqual(sp["type"], "section_plane")
        self.assertIsInstance(sp["id"], int)

    def test_add_section_plane_custom_normal(self):
        sp = self.bridge.call("add_section_plane", {
            "point": [0, 0, 0], "normal": [0, 1, 0],
        })
        self.assertEqual(sp["type"], "section_plane")

    def test_section_plane_requires_point(self):
        with self.assertRaises(BridgeError):
            self.bridge.call("add_section_plane", {})

    def test_draw_text_with_style(self):
        t = self.bridge.call("draw_text", {
            "point": [0, 0, 60], "text": "Salón",
            "height": 30, "color": "#FF0000", "bold": True, "italic": True,
            "font": "Arial",
        })
        self.assertEqual(t["type"], "text")
        # Verificar el estilo aplicado vía execute_ruby (auditoría del mock).
        color = self.bridge.call("execute_ruby", {
            "code": "Sketchup.active_model.entities.to_a"
                    ".select { |e| e.is_a?(Sketchup::Text) }.first.color.to_s",
        })
        self.assertEqual(color["result"], "#ff0000")
        flags = self.bridge.call("execute_ruby", {
            "code": "t = Sketchup.active_model.entities.to_a"
                    ".select { |e| e.is_a?(Sketchup::Text) }.first; "
                    "[t.bold, t.italic, t.font].inspect",
        })
        self.assertIn("true", flags["result"])
        self.assertIn("Arial", flags["result"])


class TestV120StylesShadowsRendering(unittest.TestCase):
    """Estilos visuales, sombras y opciones de renderizado."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9884)
        cls.bridge = SketchupBridge(port=9884, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_list_styles(self):
        result = self.bridge.call("list_styles")
        self.assertGreaterEqual(result["count"], 1)
        self.assertIn(result["selected"], result["styles"])

    def test_set_style(self):
        styles = self.bridge.call("list_styles")
        target = styles["styles"][-1]
        result = self.bridge.call("set_style", {"name": target})
        self.assertEqual(result["style"], target)
        again = self.bridge.call("list_styles")
        self.assertEqual(again["selected"], target)

    def test_set_style_unknown_hint(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_style", {"name": "NoExiste"})
        self.assertIn("estilos disponibles", str(ctx.exception))

    def test_get_shadow_info(self):
        info = self.bridge.call("get_shadow_info")
        self.assertIn("TimeSeconds", info)
        self.assertIn("ShadowsOn", info)

    def test_set_shadows_time_and_enabled(self):
        result = self.bridge.call("set_shadows", {
            "time": "14:30", "enabled": True, "north_angle": 45,
        })
        self.assertIs(result["shadows_on"], True)
        self.assertEqual(result["time_seconds"], 14 * 3600 + 30 * 60)
        self.assertEqual(result["north_angle"], 45.0)

    def test_set_shadows_time_seconds_and_date(self):
        result = self.bridge.call("set_shadows", {
            "time_seconds": 3600, "date": "2026-06-15",
        })
        self.assertEqual(result["time_seconds"], 3600)
        sun = self.bridge.call("execute_ruby", {
            "code": "Sketchup.active_model.shadow_info['SunJanuary1'].strftime('%Y-%m-%d')",
        })
        self.assertEqual(sun["result"], "2026-06-15")

    def test_set_shadows_invalid_time(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_shadows", {"time": "25:00"})
        self.assertIn("Hora inválida", str(ctx.exception))

    def test_set_shadows_invalid_date(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_shadows", {"date": "15/06/2026"})
        self.assertIn("Fecha inválida", str(ctx.exception))

    def test_rendering_options_roundtrip(self):
        current = self.bridge.call("get_rendering_options")
        self.assertIn("DrawGround", current)
        result = self.bridge.call("set_rendering_options", {
            "options": {"DrawGround": False, "DrawSilhouettes": False},
        })
        self.assertEqual(result["applied"], ["DrawGround", "DrawSilhouettes"])
        self.assertEqual(result["failed"], [])
        after = self.bridge.call("get_rendering_options")
        self.assertIs(after["DrawGround"], False)


class TestV120ComponentLibrary(unittest.TestCase):
    """Biblioteca de componentes: guardar, cargar y listar."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9885)
        cls.bridge = SketchupBridge(port=9885, timeout=10.0)
        cls.tmpdir = tempfile.mkdtemp(prefix="skp_lib_")
        with open(os.path.join(cls.tmpdir, "Silla preexistente.skp"), "w") as f:
            f.write("skp-mock")

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_save_and_load_roundtrip(self):
        self.bridge.call("create_component_definition", {"name": "Mesa"})
        path = os.path.join(self.tmpdir, "Mesa.skp")
        saved = self.bridge.call("save_component", {"definition": "Mesa", "path": path})
        self.assertIs(saved["saved"], True)
        self.assertTrue(os.path.exists(path))

        loaded = self.bridge.call("load_component", {"path": path})
        self.assertEqual(loaded["definition"], "Mesa")

    def test_load_component_with_position(self):
        self.bridge.call("create_component_definition", {"name": "Silla"})
        path = os.path.join(self.tmpdir, "Silla.skp")
        self.bridge.call("save_component", {"definition": "Silla", "path": path})
        before = self.bridge.call("get_context")["entities_count"]
        loaded = self.bridge.call("load_component", {
            "path": path, "position": [10, 10, 0],
        })
        self.assertEqual(loaded["definition"], "Silla")
        self.assertIn("instance", loaded)
        self.assertEqual(loaded["instance"]["type"], "component")
        after = self.bridge.call("get_context")["entities_count"]
        self.assertEqual(after, before + 1)

    def test_save_component_unknown_hint(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("save_component", {"definition": "Nada"})
        self.assertIn("definiciones disponibles", str(ctx.exception))

    def test_load_component_missing_file(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("load_component", {"path": "/no/existe.skp"})
        self.assertIn("no existe", str(ctx.exception))

    def test_list_component_library_dir(self):
        result = self.bridge.call("list_component_library", {"dir": self.tmpdir})
        self.assertEqual(result["dir"], self.tmpdir)
        self.assertIn("Silla preexistente.skp", result["components"])
        self.assertGreaterEqual(result["count"], 1)

    def test_list_component_library_default_dir(self):
        # Sin dir: usa find_support_file('Components') del mock.
        result = self.bridge.call("list_component_library")
        self.assertTrue(result["dir"].endswith("sketchup_mcp_mock_components"))
        self.assertIn("count", result)


class TestV120Pagination(unittest.TestCase):
    """Paginación de list_entities con cursor `after`."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9886)
        cls.bridge = SketchupBridge(port=9886, timeout=10.0)
        # 5 aristas conocidas.
        for i in range(5):
            cls.bridge.call("draw_edge", {
                "start": [i * 10, 0, 0], "end": [i * 10 + 5, 0, 0],
            })

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_pagination_walks_all_pages(self):
        collected = []
        cursor = None
        while True:
            args = {"limit": 2}
            if cursor is not None:
                args["after"] = cursor
            page = self.bridge.call("list_entities", args)
            collected.extend(page["entities"])
            if page["next_cursor"] is None:
                break
            cursor = page["next_cursor"]
        self.assertEqual(len(collected), 5)
        ids = [e["id"] for e in collected]
        self.assertEqual(len(ids), len(set(ids)), "no debe repetir entidades")

    def test_pagination_reports_total_and_truncated(self):
        page1 = self.bridge.call("list_entities", {"limit": 2})
        self.assertEqual(page1["total"], 5)
        self.assertIs(page1["truncated"], True)
        self.assertEqual(len(page1["entities"]), 2)
        self.assertIsNotNone(page1["next_cursor"])

        last = self.bridge.call("list_entities", {
            "limit": 2, "after": page1["next_cursor"],
        })
        self.assertEqual(len(last["entities"]), 2)
        tail = self.bridge.call("list_entities", {
            "limit": 2, "after": last["next_cursor"],
        })
        self.assertEqual(len(tail["entities"]), 1)
        self.assertIsNone(tail["next_cursor"])
        self.assertIs(tail["truncated"], False)

    def test_pagination_without_after_is_backwards_compatible(self):
        page = self.bridge.call("list_entities", {"limit": 200})
        self.assertEqual(page["total"], 5)
        self.assertEqual(len(page["entities"]), 5)
        self.assertIsNone(page["next_cursor"])

    def test_pagination_invalid_cursor(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("list_entities", {"after": 999999, "limit": 10})
        self.assertIn("cursor", str(ctx.exception))


class TestV120BatchIntegration(unittest.TestCase):
    """Los comandos nuevos funcionan dentro de run_batch (atómico)."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9887)
        cls.bridge = SketchupBridge(port=9887, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_batch_with_v12_commands(self):
        result = self.bridge.call("batch", {"commands": [
            {"command": "add_group", "args": {"name": "Valla"}},
            {"command": "select_by_type", "args": {"type": "group"}},
        ]})
        self.assertEqual(result["executed"], 2)
        self.assertTrue(result["results"][1]["result"]["matched"] >= 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
