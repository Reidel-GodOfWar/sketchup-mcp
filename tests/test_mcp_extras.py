"""test_mcp_extras.py — Ciclo MCP (stdio) de las novedades v1.1.0 contra el
mock de SketchUp: herramientas nuevas, screenshot con base64, recursos y
prompts.

Arranca el mock Ruby + el servidor MCP real como subprocesos y habla
JSON-RPC 2.0 por stdio.
"""

from __future__ import annotations

import base64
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
MOCK_PORT = 9876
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


class TestMCPExtras(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 100

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env('mcpextras')
        cls.proc_mock = subprocess.Popen(
            [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(MOCK_PORT)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        wait_port(MOCK_PORT)
        # v1.6: credenciales del cliente 'default' de ESTE mock (el servidor
        # MCP subproceso las hereda del entorno y el bridge autentica).
        sec_helper.default_credentials(sec_dir)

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

    # ------------------------------------------------------------------

    def send(self, obj: dict) -> None:
        self.proc_mcp.stdin.write(json.dumps(obj) + "\n")
        self.proc_mcp.stdin.flush()

    def recv(self) -> dict:
        line = self.reader.readline()
        if not line:
            err = self.proc_mcp.stderr.read()
            raise RuntimeError(f"Servidor MCP cerró stdio. stderr:\n{err}")
        return json.loads(line)

    def rpc(self, payload: dict) -> dict:
        TestMCPExtras._next_id += 1
        expected = TestMCPExtras._next_id
        payload = dict(payload)
        payload["id"] = expected
        self.send(payload)
        for _ in range(20):
            msg = self.recv()
            if msg.get("id") == expected:
                return msg
        raise RuntimeError(f"No llegó respuesta con id={expected}")

    def call_tool(self, name: str, arguments: dict) -> dict:
        return self.rpc({
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })["result"]

    @staticmethod
    def tool_json(result: dict) -> dict:
        text = "".join(c["text"] for c in result["content"] if c["type"] == "text")
        return json.loads(text)

    # ------------------------------------------------------------------

    def test_01_initialize(self):
        resp = self.rpc({
            "jsonrpc": "2.0",
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test-extras", "version": "0.0"},
            },
        })
        self.assertIn("tools", resp["result"]["capabilities"])
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def test_02_tools_list_contains_new_tools(self):
        resp = self.rpc({"jsonrpc": "2.0", "method": "tools/list", "params": {}})
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertGreaterEqual(len(tools), 62)
        for expected in ("follow_me", "run_batch", "get_versions",
                         "set_entity_visibility", "set_entity_name",
                         "get_view_screenshot"):
            self.assertIn(expected, names)

    def test_03_get_versions_tool(self):
        payload = self.call_tool("get_versions", {})
        self.assertFalse(payload.get("isError", False))
        data = self.tool_json(payload)
        self.assertEqual(data["plugin"], sec_helper.PLUGIN_VERSION)

    def test_04_run_batch_tool(self):
        payload = self.call_tool("run_batch", {"commands": [
            {"command": "ping", "args": {}},
            {"command": "draw_edge",
             "args": {"start": [0, 0, 0], "end": [4, 0, 0]}},
        ]})
        self.assertFalse(payload.get("isError", False))
        data = self.tool_json(payload)
        self.assertEqual(data["executed"], 2)
        self.assertTrue(data["results"][0]["ok"])

    def test_05_get_camera_regression(self):
        payload = self.call_tool("get_camera", {})
        self.assertFalse(payload.get("isError", False))
        data = self.tool_json(payload)
        self.assertEqual(len(data["eye"]), 3)

    def test_06_screenshot_with_base64(self):
        payload = self.call_tool("get_view_screenshot", {"include_image": True})
        self.assertFalse(payload.get("isError", False))
        data = self.tool_json(payload)
        self.assertIn("path", data)
        self.assertIn("image_base64", data)
        self.assertEqual(data["mime"], "image/png")
        # El mock escribe el archivo "PNG-mock".
        decoded = base64.b64decode(data["image_base64"])
        self.assertEqual(decoded, b"PNG-mock")
        self.assertEqual(data["size_bytes"], len(b"PNG-mock"))

    def test_07_screenshot_without_image_keeps_old_shape(self):
        payload = self.call_tool("get_view_screenshot", {})
        data = self.tool_json(payload)
        self.assertIn("path", data)
        self.assertNotIn("image_base64", data)

    def test_08_resources_list_and_read(self):
        resp = self.rpc({"jsonrpc": "2.0", "method": "resources/list", "params": {}})
        uris = {r["uri"] for r in resp["result"]["resources"]}
        self.assertIn("sketchup://context", uris)
        self.assertIn("sketchup://versions", uris)
        read = self.rpc({
            "jsonrpc": "2.0",
            "method": "resources/read",
            "params": {"uri": "sketchup://context"},
        })
        text = "".join(c.get("text", "") for c in read["result"]["contents"])
        self.assertIn("entities_count", text)

    def test_09_prompts_list(self):
        resp = self.rpc({"jsonrpc": "2.0", "method": "prompts/list", "params": {}})
        names = {p["name"] for p in resp["result"]["prompts"]}
        self.assertIn("inspeccionar_modelo", names)
        self.assertIn("modelar_habitacion", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
