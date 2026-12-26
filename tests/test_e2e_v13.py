"""test_e2e_v13.py — Tests E2E de las novedades v1.3.0 contra el mock de
SketchUp: operaciones booleanas (unión/resta/intersección contra el motor
CSG real del plugin), placeholders $ref en batch y sus rutas de error.

Las cajas de prueba se construyen como grupos de 6 caras (draw_face),
que el mock sí modela fielmente, de modo que el motor booleano opera con
geometría real a través del protocolo completo.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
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
    sec_dir = sec_helper.prepare_security_env('v13')
    proc = subprocess.Popen(
        [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)],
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


class TestBooleans(unittest.TestCase):
    """Operaciones booleanas por el protocolo completo."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9891)
        cls.bridge = SketchupBridge(port=9891, timeout=30.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

    # -- helper: caja sólida como grupo de 6 caras con winding exterior --
    def solid_box(self, name, x0, y0, z0, x1, y1, z1):
        group = self.bridge.call("add_group", {"name": name})
        parent = {"type": "group", "id": group["id"]}
        faces = [
            [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],  # abajo
            [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],  # arriba
            [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],  # frente
            [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)],  # atrás
            [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)],  # izq
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],  # der
        ]
        for pts in faces:
            self.bridge.call("draw_face", {
                "parent": parent,
                "points": [list(p) for p in pts],
            })
        return group

    def test_union_overlapping_boxes(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_union", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertFalse(res.get("empty", False))
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 24**3 + 24**3 - 12**3, places=3)
        self.assertEqual(res["operation"], "union")
        self.assertTrue(res["originals_erased"])
        self.assertEqual(res["result"]["type"], "group")
        # los originales desaparecen del modelo
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 1)

    def test_subtract_inner_cavity(self):
        a = self.solid_box("A", 0, 0, 0, 48, 48, 48)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 48**3 - 24**3, places=3)

    def test_subtract_touching_keeps_target(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 6, 6, 24, 18, 18, 36)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 24**3, places=3)

    def test_intersect_overlapping(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_intersect", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 12**3, places=3)

    def test_intersect_disjoint_is_empty(self):
        a = self.solid_box("A", 0, 0, 0, 12, 12, 12)
        b = self.solid_box("B", 60, 60, 60, 72, 72, 72)
        res = self.bridge.call("boolean_intersect", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["empty"])
        self.assertEqual(res["faces"], 0)

    def test_keep_originals(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_union", {
            "entity_a": a["id"], "entity_b": b["id"], "keep_originals": True,
        })
        self.assertFalse(res["originals_erased"])
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 3)  # A + B + resultado

    def test_result_name(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_union", {
            "entity_a": a["id"], "entity_b": b["id"],
            "result_name": "Volumen fusionado",
        })
        self.assertEqual(res["result_name"], "Volumen fusionado")

    def test_rejects_loose_face(self):
        face = self.bridge.call("draw_face", {
            "points": [[0, 0, 0], [10, 0, 0], [10, 10, 0]],
        })
        group = self.solid_box("G", 0, 0, 5, 10, 10, 15)
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("boolean_union", {
                "entity_a": face["id"], "entity_b": group["id"],
            })
        self.assertIn("grupo o componente", str(ctx.exception))

    def test_rejects_non_solid_group(self):
        g = self.bridge.call("add_group", {"name": "Vacio"})
        self.bridge.call("draw_face", {
            "parent": {"type": "group", "id": g["id"]},
            "points": [[0, 0, 0], [10, 0, 0], [0, 10, 0]],
        })
        other = self.solid_box("O", 20, 20, 20, 30, 30, 30)
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("boolean_union", {
                "entity_a": g["id"], "entity_b": other["id"],
            })
        self.assertIn("manifold", str(ctx.exception))

    def test_rejects_missing_entity(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("boolean_union", {
                "entity_a": a["id"], "entity_b": 999999,
            })
        self.assertIn("No se encontró", str(ctx.exception))

    def test_rejects_same_entity(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("boolean_union", {
                "entity_a": a["id"], "entity_b": a["id"],
            })
        self.assertIn("distintas", str(ctx.exception))

    def test_new_commands_registered(self):
        names = self.bridge.call("ping")  # placeholder para asegurar conexión
        self.assertTrue(names["pong"])
        # get_versions debe reportar la versión del plugin con booleanas
        versions = self.bridge.call("get_versions")
        self.assertEqual(versions["plugin"], sec_helper.PLUGIN_VERSION)


class TestBatchRefs(unittest.TestCase):
    """Placeholders {"$ref": N} en batch (v1.3.0)."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9892)
        cls.bridge = SketchupBridge(port=9892, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

    def test_ref_chains_draw_and_pull(self):
        res = self.bridge.call("batch", {"commands": [
            {"command": "draw_face",
             "args": {"points": [[0, 0, 0], [48, 0, 0], [48, 24, 0], [0, 24, 0]]}},
            {"command": "push_pull", "args": {"entity_id": {"$ref": 0}, "distance": 96}},
        ]})
        self.assertEqual(res["executed"], 2)
        self.assertEqual(res["results"][0]["result"]["type"], "face")
        # el push_pull recibió la MISMA cara (mismo id) que devolvió el paso 0
        self.assertEqual(res["results"][1]["result"]["id"],
                         res["results"][0]["result"]["id"])

    def test_ref_inside_arrays(self):
        res = self.bridge.call("batch", {"commands": [
            {"command": "draw_edge", "args": {"start": [0, 0, 0], "end": [10, 0, 0]}},
            {"command": "draw_edge", "args": {"start": [0, 10, 0], "end": [10, 10, 0]}},
            {"command": "erase_entities", "args": {"entity_ids": [{"$ref": 0}, {"$ref": 1}]}},
        ]})
        self.assertEqual(res["executed"], 3)
        self.assertEqual(res["results"][2]["result"]["deleted"], 2)
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0)

    def test_ref_group_then_box_inside(self):
        res = self.bridge.call("batch", {"commands": [
            {"command": "add_group", "args": {"name": "Muro"}},
            {"command": "add_box",
             "args": {"parent": {"$ref": 0}, "origin": [0, 0, 0],
                      "width": 96, "depth": 8, "height": 120}},
        ]})
        self.assertEqual(res["executed"], 2)
        self.assertEqual(res["results"][1]["result"]["type"], "face")
        # la caja quedó dentro del grupo (no en la raíz)
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 1)

    def test_forward_ref_rejected(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("batch", {"commands": [
                {"command": "push_pull", "args": {"entity_id": {"$ref": 1}, "distance": 5}},
                {"command": "draw_face",
                 "args": {"points": [[0, 0, 0], [10, 0, 0], [0, 10, 0]]}},
            ]})
        self.assertIn("pasos anteriores", str(ctx.exception))

    def test_ref_to_non_entity_rejected(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("batch", {"commands": [
                {"command": "add_layer", "args": {"name": "Mobiliario"}},
                {"command": "push_pull", "args": {"entity_id": {"$ref": 0}, "distance": 5}},
            ]})
        self.assertIn("referencia de entidad", str(ctx.exception))

    def test_invalid_ref_type_rejected(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("batch", {"commands": [
                {"command": "draw_edge", "args": {"start": [0, 0, 0], "end": [1, 0, 0]}},
                {"command": "push_pull", "args": {"entity_id": {"$ref": "cero"}, "distance": 5}},
            ]})
        self.assertIn("$ref inválido", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
