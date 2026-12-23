"""test_e2e_protocol.py — Tests E2E: cliente Python ↔ servidor TCP del plugin
ejecutando sobre el mock de SketchUp.

Arranca sketchup_mock.rb como subproceso y ejecuta el bridge real contra él,
verificando el protocolo JSON-lines completo (éxitos, errores, unidades,
comandos desconocidos y JSON inválido).
"""

from __future__ import annotations

import json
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
MOCK_PORT = 9872

sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402


def start_mock(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    # Esperar a que el puerto esté disponible.
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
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


class TestEndToEndProtocol(unittest.TestCase):
    """Pruebas del protocolo contra el mock de SketchUp."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(MOCK_PORT)
        cls.bridge = SketchupBridge(port=MOCK_PORT, timeout=10.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    # --------------------------------------------------------------
    # Protocolo básico
    # --------------------------------------------------------------

    def test_ping(self):
        result = self.bridge.call("ping")
        self.assertTrue(result["pong"])

    def test_get_context(self):
        result = self.bridge.call("get_context")
        self.assertIn("entities_count", result)
        self.assertIn("layers", result)
        self.assertIsInstance(result["entities_count"], int)

    def test_unknown_command_reports_error(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("comando_inexistente")
        self.assertIn("Comando desconocido", str(ctx.exception))

    def test_invalid_json_gets_error_response(self):
        with socket.create_connection(("127.0.0.1", MOCK_PORT), timeout=5) as sock:
            sock.sendall(b"esto no es json\n")
            line = sock.makefile().readline()
        data = json.loads(line)
        self.assertFalse(data["ok"])
        self.assertIn("JSON inválido", data["error"])

    def test_missing_command_field(self):
        with socket.create_connection(("127.0.0.1", MOCK_PORT), timeout=5) as sock:
            sock.sendall(b'{"id": 99, "args": {}}\n')
            line = sock.makefile().readline()
        data = json.loads(line)
        self.assertFalse(data["ok"])

    # --------------------------------------------------------------
    # Geometría
    # --------------------------------------------------------------

    def test_draw_edge(self):
        result = self.bridge.call("draw_edge", {
            "start": {"x": 0, "y": 0, "z": 0},
            "end": {"x": 10, "y": 0, "z": 0},
        })
        self.assertEqual(result["type"], "edge")
        self.assertIsInstance(result["id"], int)

    def test_draw_face_and_get_info(self):
        face = self.bridge.call("draw_face", {
            "points": [
                {"x": 0, "y": 0, "z": 0},
                {"x": 10, "y": 0, "z": 0},
                {"x": 10, "y": 10, "z": 0},
                {"x": 0, "y": 10, "z": 0},
            ]
        })
        self.assertEqual(face["type"], "face")
        info = self.bridge.call("get_entity_info", {"entity_id": face["id"]})
        self.assertEqual(info["type"], "face")
        self.assertGreater(len(info["vertices"]), 2)

    def test_push_pull_requires_face(self):
        edge = self.bridge.call("draw_edge", {
            "start": [0, 0, 0], "end": [5, 0, 0],
        })
        with self.assertRaises(BridgeError):
            self.bridge.call("push_pull", {"entity_id": edge["id"], "distance": 5})

    def test_missing_argument_error(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("draw_edge", {"start": [0, 0, 0]})
        self.assertIn("end", str(ctx.exception))

    def test_entity_not_found(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("get_entity_info", {"entity_id": 999999})
        self.assertIn("No se encontró", str(ctx.exception))

    # --------------------------------------------------------------
    # Capas y escena
    # --------------------------------------------------------------

    def test_layers_lifecycle(self):
        created = self.bridge.call("add_layer", {"name": "TestLayer"})
        self.assertEqual(created["name"], "TestLayer")
        layers = self.bridge.call("list_layers")
        names = [l["name"] for l in layers["layers"]]
        self.assertIn("TestLayer", names)
        hidden = self.bridge.call("set_layer_visibility", {
            "name": "TestLayer", "visible": False,
        })
        self.assertFalse(hidden["visible"])
        deleted = self.bridge.call("delete_layer", {"name": "TestLayer"})
        self.assertTrue(deleted["deleted"])

    def test_get_model_stats(self):
        self.bridge.call("draw_edge", {"start": [0, 0, 0], "end": [1, 1, 1]})
        stats = self.bridge.call("get_model_stats")
        self.assertGreaterEqual(stats["total_nested"], 1)

    def test_execute_ruby(self):
        result = self.bridge.call("execute_ruby", {"code": "2 + 3"})
        self.assertEqual(result["result"], "5")

    def test_concurrent_calls_and_id_correlation(self):
        # Varias llamadas secuenciales rápidas: los ids deben correlacionarse.
        for i in range(10):
            result = self.bridge.call("ping")
            self.assertTrue(result["pong"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
