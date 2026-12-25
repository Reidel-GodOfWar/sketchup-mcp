"""test_mcp_stdio.py — Verifica el ciclo completo MCP sobre stdio contra el
mock de SketchUp: initialize → tools/list → tools/call (ping y add_box).

Arranca el mock Ruby, luego el servidor MCP como subproceso con stdio, y le
habla con el protocolo MCP JSON-RPC real.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sec_helper  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")
MOCK_PORT = 9873
PYTHON = sys.executable


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"El puerto {port} no se abrió a tiempo.")


class TestMCPOverStdio(unittest.TestCase):
    proc_mcp = None
    proc_mock = None

    @classmethod
    def setUpClass(cls):
        # 1. Mock de SketchUp (plugin Ruby real sobre modelo en memoria).
        sec_dir = sec_helper.prepare_security_env('mcpstdio')
        cls.proc_mock = subprocess.Popen(
            [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(MOCK_PORT)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        wait_port(MOCK_PORT)
        # v1.6: credenciales del cliente 'default' de ESTE mock (el servidor
        # MCP subproceso las hereda del entorno y el bridge autentica).
        sec_helper.default_credentials(sec_dir)

        # 2. Servidor MCP con stdio apuntando al mock.
        env = dict(os.environ)
        env["SKETCHUP_MCP_PORT"] = str(MOCK_PORT)
        env["PYTHONPATH"] = SERVER_DIR
        cls.proc_mcp = subprocess.Popen(
            [PYTHON, "-m", "sketchup_mcp_server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        cls.reader = cls.proc_mcp.stdout

    @classmethod
    def tearDownClass(cls):
        if cls.proc_mcp:
            cls.proc_mcp.terminate()
            try:
                cls.proc_mcp.wait(timeout=3)
            except subprocess.TimeoutExpired:
                cls.proc_mcp.kill()
        if cls.proc_mock:
            cls.proc_mock.send_signal(signal.SIGINT)
            try:
                cls.proc_mock.wait(timeout=3)
            except subprocess.TimeoutExpired:
                cls.proc_mock.kill()

    def send(self, obj: dict) -> None:
        self.proc_mcp.stdin.write(json.dumps(obj) + "\n")
        self.proc_mcp.stdin.flush()

    def recv(self) -> dict:
        line = self.reader.readline()
        if not line:
            err = self.proc_mcp.stderr.read()
            raise RuntimeError(f"Servidor MCP cerró stdio. stderr:\n{err}")
        return json.loads(line)

    def rpc(self, payload: dict, expected_id) -> dict:
        self.send(payload)
        # Descartar notificaciones hasta encontrar la respuesta con nuestro id.
        for _ in range(20):
            msg = self.recv()
            if msg.get("id") == expected_id:
                return msg
        raise RuntimeError(f"No llegó respuesta con id={expected_id}")

    # ------------------------------------------------------------------

    def test_01_initialize(self):
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.0"},
            },
        }, expected_id=1)
        result = resp["result"]
        self.assertIn("serverInfo", result)
        self.assertEqual(result["serverInfo"]["name"], "SketchUp")
        self.assertIn("tools", result["capabilities"])

    def test_02_tools_list(self):
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        }, expected_id=2)
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertGreaterEqual(len(tools), 60)
        for expected in ("ping", "add_box", "draw_face", "execute_ruby",
                         "follow_me", "run_batch", "get_versions"):
            self.assertIn(expected, names)

    def test_03_tools_call_ping(self):
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "ping", "arguments": {}},
        }, expected_id=3)
        payload = resp["result"]
        self.assertFalse(payload.get("isError", False))
        content = payload["content"]
        self.assertTrue(any("connected" in c["text"] for c in content if c["type"] == "text"))

    def test_04_tools_call_add_box_with_units(self):
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "add_box",
                "arguments": {
                    "origin": [0, 0, 0],
                    "width": 5.0,
                    "depth": 5.0,
                    "height": 3.0,
                    "unit": "m",
                },
            },
        }, expected_id=4)
        payload = resp["result"]
        self.assertFalse(payload.get("isError", False))
        text = "".join(c["text"] for c in payload["content"] if c["type"] == "text")
        # El resultado JSON puede venir minificado o con espacios.
        self.assertIn("face", json.loads(text)["type"])

    def test_05_tools_call_error_propagates(self):
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "get_entity_info", "arguments": {"entity_id": 999999}},
        }, expected_id=5)
        payload = resp["result"]
        # La herramienta captura el error del bridge y lo devuelve como
        # contenido de error (no como excepción JSON-RPC).
        text = "".join(c["text"] for c in payload["content"] if c["type"] == "text")
        self.assertTrue(payload.get("isError") or "No se encontró" in text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
