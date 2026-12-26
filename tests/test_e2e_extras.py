"""test_e2e_extras.py — Tests E2E de las novedades v1.1.0 contra el mock de
SketchUp: get_camera (fix del bug `cam.z`), redo, new_model real, follow_me,
visibilidad, nombres, versiones, batch atómico y sugerencias en errores.

Arranca sketchup_mock.rb (plugin real) como subproceso y habla el protocolo
JSON-lines con el bridge real.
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


PLUGIN_VERSION = sec_helper.PLUGIN_VERSION


def start_mock(port: int) -> subprocess.Popen:
    sec_dir = sec_helper.prepare_security_env('extras')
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


class TestV110Bugfixes(unittest.TestCase):
    """Correcciones de bugs existentes (no pueden romper nada: herramientas
    que antes fallaban, ahora funcionan)."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9875)
        cls.bridge = SketchupBridge(port=9875, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_get_camera_eye_z_numeric(self):
        """Regresión v1.0.1: `cam.z` (inexistente) rompía get_camera."""
        cam = self.bridge.call("get_camera")
        self.assertIsInstance(cam["eye"], list)
        self.assertEqual(len(cam["eye"]), 3)
        for v in cam["eye"] + cam["target"] + cam["up"]:
            self.assertIsInstance(v, (int, float))
        self.assertIn("fov", cam)

    def test_set_camera_roundtrip(self):
        self.bridge.call("set_camera", {
            "eye": [10, 20, 30], "target": [0, 0, 0], "up": [0, 0, 1],
        })
        cam = self.bridge.call("get_camera")
        self.assertEqual(cam["eye"], [10.0, 20.0, 30.0])
        self.assertEqual(cam["target"], [0.0, 0.0, 0.0])

    def test_redo_returns_redone_key(self):
        """Regresión: redo devolvía {undone: true} (copy-paste)."""
        result = self.bridge.call("redo")
        self.assertIs(result["redone"], True)

    def test_new_model_creates_fresh_model(self):
        """Regresión: new_model era un no-op que mentía con created:true."""
        self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [5, 0, 0]})
        result = self.bridge.call("new_model")
        self.assertIs(result["created"], True)
        self.assertIn("sin título", result["title"])
        self.assertIn("had_unsaved_changes", result)
        # El modelo nuevo empieza vacío.
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0)

    def test_error_hints_for_layers(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_active_layer", {"name": "NoExiste"})
        self.assertIn("capas disponibles", str(ctx.exception))
        self.assertIn("Layer0", str(ctx.exception))


class TestV110NewCommands(unittest.TestCase):
    """Comandos nuevos: follow_me, visibilidad, nombre, versiones, batch."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9877)
        cls.bridge = SketchupBridge(port=9877, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def _draw_face(self):
        return self.bridge.call("draw_face", {
            "points": [
                {"x": 0, "y": 0, "z": 0},
                {"x": 10, "y": 0, "z": 0},
                {"x": 10, "y": 10, "z": 0},
            ]
        })

    def test_follow_me(self):
        face = self._draw_face()
        e1 = self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [10, 0, 0]})
        e2 = self.bridge.call("draw_edge", {"start": [10, 0, 0], "end": [10, 10, 5]})
        result = self.bridge.call("follow_me", {
            "entity_id": face["id"], "path": [e1["id"], e2["id"]],
        })
        self.assertEqual(result["type"], "face")

    def test_follow_me_requires_face(self):
        edge = self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [1, 0, 0]})
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("follow_me", {"entity_id": edge["id"], "path": [edge["id"]]})
        self.assertIn("requiere una cara", str(ctx.exception))

    def test_set_entity_visibility(self):
        face = self._draw_face()
        hidden = self.bridge.call("set_entity_visibility", {
            "entity_id": face["id"], "visible": False,
        })
        self.assertFalse(hidden["visible"])
        info = self.bridge.call("get_entity_info", {"entity_id": face["id"]})
        self.assertTrue(info["hidden"])
        shown = self.bridge.call("set_entity_visibility", {
            "entity_id": face["id"], "visible": True,
        })
        self.assertTrue(shown["visible"])

    def test_set_entity_name_group(self):
        group = self.bridge.call("add_group")
        result = self.bridge.call("set_entity_name", {
            "entity_id": group["id"], "name": "Pared norte",
        })
        self.assertEqual(result["name"], "Pared norte")
        info = self.bridge.call("get_entity_info", {"entity_id": group["id"]})
        self.assertEqual(info["name"], "Pared norte")

    def test_set_entity_name_component(self):
        self.bridge.call("add_box", {
            "origin": [0, 0, 0], "width": 10, "depth": 10, "height": 10,
        })
        # add_box devuelve una cara; crear un componente real vía group.
        group = self.bridge.call("add_group")
        self.bridge.call("set_entity_name", {"entity_id": group["id"], "name": "Mobiliario"})

    def test_set_entity_name_rejects_face(self):
        face = self._draw_face()
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_entity_name", {"entity_id": face["id"], "name": "X"})
        self.assertIn("no soporta renombrado", str(ctx.exception))

    def test_get_versions(self):
        versions = self.bridge.call("get_versions")
        # v1.10.1: se compara contra la constante REAL del plugin, no contra
        # una cadena fija que se desincroniza en cada bump.
        from sketchup_mcp_server import __version__ as server_version
        self.assertEqual(versions["plugin"], PLUGIN_VERSION)
        self.assertEqual(server_version, PLUGIN_VERSION)
        self.assertIsInstance(versions["sketchup"], str)
        self.assertIsInstance(versions["ruby"], str)

    def test_batch_ok(self):
        result = self.bridge.call("batch", {"commands": [
            {"command": "ping", "args": {}},
            {"command": "draw_edge", "args": {"start": [0, 0, 0], "end": [3, 0, 0]}},
            {"command": "get_context", "args": {}},
        ]})
        self.assertEqual(result["executed"], 3)
        self.assertEqual(result["results"][0]["command"], "ping")
        self.assertTrue(result["results"][0]["ok"])
        self.assertEqual(result["results"][1]["result"]["type"], "edge")
        self.assertIn("entities_count", result["results"][2]["result"])

    def test_batch_failure_reports_index(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("batch", {"commands": [
                {"command": "ping", "args": {}},
                {"command": "get_entity_info", "args": {"entity_id": 999999}},
            ]})
        self.assertIn("batch[1]", str(ctx.exception))

    def test_batch_unknown_command(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("batch", {"commands": [{"command": "no_existe", "args": {}}]})
        self.assertIn("Comando desconocido en batch[0]", str(ctx.exception))

    def test_batch_empty_rejected(self):
        with self.assertRaises(BridgeError):
            self.bridge.call("batch", {"commands": []})

    def test_material_error_hint(self):
        face = self._draw_face()
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("set_material", {"entity_id": face["id"], "material": "Nada"})
        self.assertIn("usa create_material", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
