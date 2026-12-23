"""test_bridge.py — Tests unitarios del bridge TCP y la conversión de unidades.

Usan un servidor TCP falso (en el mismo proceso) que responde según el
protocolo JSON-lines, sin necesidad de Ruby ni SketchUp.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(os.path.dirname(TESTS_DIR), "server")
sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402
from sketchup_mcp_server.core import (  # noqa: E402
    to_len,
    to_point,
    unit_factor,
)


class FakePluginServer(threading.Thread):
    """Servidor JSON-lines falso: aplica reglas simples por comando."""

    def __init__(self, port: int):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))  # puerto libre elegido por el SO
        self.port = self.sock.getsockname()[1]
        self.running = True

    def run(self):
        self.sock.listen(4)
        while self.running:
            try:
                client, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self.serve, args=(client,), daemon=True).start()

    def serve(self, client: socket.socket):
        with client:
            reader = client.makefile()
            for line in reader:
                line = line.strip()
                if not line:
                    continue
                try:
                    req = json.loads(line)
                except json.JSONDecodeError:
                    resp = {"id": None, "ok": False, "error": "JSON inválido"}
                    client.sendall((json.dumps(resp) + "\n").encode())
                    continue
                resp = self.handle(req)
                client.sendall((json.dumps(resp) + "\n").encode())

    def handle(self, req: dict) -> dict:
        cmd = req.get("command")
        args = req.get("args") or {}
        if cmd == "ping":
            return {"id": req["id"], "ok": True, "result": {"pong": True}}
        if cmd == "echo":
            return {"id": req["id"], "ok": True, "result": args}
        if cmd == "boom":
            return {"id": req["id"], "ok": False, "error": "RubyError: fallo simulado"}
        if cmd == "desync":
            # Simula una respuesta con id incorrecto.
            return {"id": 99999, "ok": True, "result": None}
        return {"id": req.get("id"), "ok": False, "error": f"Comando desconocido: {cmd}"}

    def stop(self):
        self.running = False
        self.sock.close()


class TestBridgeAgainstFakeServer(unittest.TestCase):
    """Comportamiento del bridge contra un servidor que respeta el protocolo."""

    @classmethod
    def setUpClass(cls):
        cls.fake = FakePluginServer(0)
        cls.fake.start()
        cls.port = cls.fake.port
        cls.bridge = SketchupBridge(port=cls.port, timeout=5.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        cls.fake.stop()

    def test_ping_ok(self):
        result = self.bridge.call("ping")
        self.assertEqual(result, {"pong": True})

    def test_echo_roundtrip(self):
        result = self.bridge.call("echo", {"a": 1, "b": [1, 2, 3]})
        self.assertEqual(result, {"a": 1, "b": [1, 2, 3]})

    def test_error_raises_bridge_error(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("boom")
        self.assertIn("fallo simulado", str(ctx.exception))
        # La conexión sigue viva tras un error de SketchUp.
        self.assertTrue(self.bridge.call("ping")["pong"])

    def test_unknown_command(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("no_existe")
        self.assertIn("Comando desconocido", str(ctx.exception))

    def test_desynced_response_detected(self):
        with self.assertRaises(BridgeError) as ctx:
            self.bridge.call("desync")
        self.assertIn("desincronizada", str(ctx.exception))

    def test_connection_refused_message(self):
        # Puerto cerrado garantizado: elegir uno sin escuchar.
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        dead_port = closed.getsockname()[1]
        closed.close()
        bridge = SketchupBridge(port=dead_port, timeout=2.0)
        with self.assertRaises(BridgeError) as ctx:
            bridge.call("ping")
        self.assertIn("No se pudo conectar", str(ctx.exception))
        self.assertIn("SketchUp", str(ctx.exception))

    def test_reconnect_after_server_restart(self):
        # El bridge debe reconectarse solo tras perder la conexión.
        self.assertTrue(self.bridge.call("ping")["pong"])
        self.fake.stop()
        time_wait = 0
        # Esperar a que el socket antiguo muera.
        while time_wait < 3:
            try:
                self.bridge.call("ping", timeout=1.0)
            except BridgeError:
                break
            time_wait += 0.1
        # Nuevo servidor en el mismo puerto.
        self.fake2 = FakePluginServer(self.port)
        self.fake2.start()
        result = self.bridge.call("ping")
        self.assertTrue(result["pong"])
        self.fake2.stop()


class TestUnitConversion(unittest.TestCase):
    """Conversión de unidades a pulgadas (unidad interna de SketchUp)."""

    def test_default_is_inches(self):
        self.assertEqual(unit_factor(None), 1.0)
        self.assertEqual(unit_factor("in"), 1.0)

    def test_known_factors(self):
        self.assertAlmostEqual(unit_factor("ft"), 12.0)
        self.assertAlmostEqual(unit_factor("mm"), 1.0 / 25.4)
        self.assertAlmostEqual(unit_factor("cm"), 10.0 / 25.4)
        self.assertAlmostEqual(unit_factor("m"), 1000.0 / 25.4)
        self.assertAlmostEqual(unit_factor("M"), 1000.0 / 25.4)  # case-insensitive

    def test_invalid_unit(self):
        with self.assertRaises(ValueError):
            unit_factor("parsecs")

    def test_to_len(self):
        self.assertAlmostEqual(to_len(2.0, unit_factor("ft")), 24.0)
        self.assertAlmostEqual(to_len(1.0, unit_factor("m")), 1000.0 / 25.4)

    def test_to_point_dict_and_list(self):
        f = unit_factor("m")
        p = to_point({"x": 1, "y": 2, "z": 3}, f)
        self.assertAlmostEqual(p["x"], 1000.0 / 25.4)
        q = to_point([1, 2, 3], f)
        self.assertAlmostEqual(q[1], 2000.0 / 25.4)

    def test_to_point_invalid(self):
        with self.assertRaises(ValueError):
            to_point("no soy punto", 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
