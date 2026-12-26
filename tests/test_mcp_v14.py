"""test_mcp_v14.py — Ciclo MCP (stdio) de las novedades v1.4: herramientas
multi-modelo y de estado, y notificaciones de progreso de run_batch cuando
el cliente envía un progressToken (protocolo MCP real sobre JSON-RPC).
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
MOCK_PORT = 9894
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


class TestMCPV14(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 100

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env('mcpv14')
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
        env["SKETCHUP_MCP_HEARTBEAT"] = "0"  # sin heartbeat en tests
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
        cls.rpc({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test-v14", "version": "0.0"},
            },
        }, expected_id=1)
        cls.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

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
    # Helpers JSON-RPC
    # ------------------------------------------------------------------

    @classmethod
    def send(cls, obj: dict) -> None:
        cls.proc_mcp.stdin.write(json.dumps(obj) + "\n")
        cls.proc_mcp.stdin.flush()

    @classmethod
    def recv(cls) -> dict:
        line = cls.reader.readline()
        if not line:
            err = cls.proc_mcp.stderr.read()
            raise RuntimeError(f"Servidor MCP cerró stdio. stderr:\n{err}")
        return json.loads(line)

    @classmethod
    def new_id(cls) -> int:
        TestMCPV14._next_id += 1
        return TestMCPV14._next_id

    @classmethod
    def rpc(cls, payload: dict, expected_id) -> dict:
        cls.send(payload)
        for _ in range(40):
            msg = cls.recv()
            if msg.get("id") == expected_id:
                return msg
        raise RuntimeError(f"No llegó respuesta con id={expected_id}")

    def call_tool(self, name: str, arguments: dict) -> dict:
        rid = self.new_id()
        return self.rpc({
            "jsonrpc": "2.0",
            "id": rid,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }, expected_id=rid)["result"]

    def tool_text(self, result: dict) -> str:
        return "".join(c["text"] for c in result["content"] if c["type"] == "text")

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------

    def test_01_new_tools_listed(self):
        rid = self.new_id()
        resp = self.rpc({
            "jsonrpc": "2.0",
            "id": rid,
            "method": "tools/list",
            "params": {},
        }, expected_id=rid)
        names = {t["name"] for t in resp["result"]["tools"]}
        for expected in ("list_models", "activate_model", "close_model",
                         "get_server_status", "get_bridge_status", "run_batch"):
            self.assertIn(expected, names)

    def test_02_list_models(self):
        result = self.call_tool("list_models", {})
        self.assertFalse(result.get("isError", False))
        data = json.loads(self.tool_text(result))
        self.assertEqual(len(data["models"]), 1)
        self.assertTrue(data["models"][0]["active"])

    def test_03_get_server_status(self):
        result = self.call_tool("get_server_status", {})
        data = json.loads(self.tool_text(result))
        self.assertTrue(data["tcp"]["running"])
        self.assertEqual(data["versions"]["plugin"], sec_helper.PLUGIN_VERSION)
        self.assertFalse(data["http"]["running"])  # mock sin HTTP

    def test_04_get_bridge_status(self):
        result = self.call_tool("get_bridge_status", {})
        data = json.loads(self.tool_text(result))
        self.assertEqual(data["transport"], "tcp")
        self.assertEqual(data["port"], MOCK_PORT)
        self.assertTrue(data["connected"])
        self.assertEqual(data["heartbeat_interval"], 0)  # desactivado por env

    def test_05_run_batch_with_progress_token(self):
        # run_batch con _meta.progressToken: el servidor debe emitir
        # notifications/progress por cada paso antes de la respuesta.
        rid = self.new_id()
        self.send({
            "jsonrpc": "2.0",
            "id": rid,
            "method": "tools/call",
            "params": {
                "name": "run_batch",
                "arguments": {"commands": [
                    {"command": "add_box",
                     "args": {"origin": [0, 0, 0], "width": 10, "depth": 10, "height": 10}},
                    {"command": "add_box",
                     "args": {"origin": [20, 0, 0], "width": 10, "depth": 10, "height": 10}},
                    {"command": "add_box",
                     "args": {"origin": [40, 0, 0], "width": 10, "depth": 10, "height": 10}},
                ]},
                "_meta": {"progressToken": "pb-v14"},
            },
        })
        notifications = []
        response = None
        for _ in range(60):
            msg = self.recv()
            if msg.get("id") == rid:
                response = msg
                break
            notifications.append(msg)
        self.assertIsNotNone(response, "No llegó la respuesta de run_batch")
        self.assertFalse(response["result"].get("isError", False))
        progresses = [n for n in notifications
                      if n.get("method") == "notifications/progress"]
        self.assertGreaterEqual(len(progresses), 3,
                                f"esperaba >=3 notificaciones de progreso, "
                                f"llegaron {len(progresses)}: {notifications}")
        for n in progresses:
            self.assertEqual(n["params"]["progressToken"], "pb-v14")
        steps = [n["params"]["progress"] for n in progresses]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(steps[-1], 3.0)
        self.assertTrue(all(n["params"].get("total") == 3.0 for n in progresses))
        # El resultado del batch es correcto.
        data = json.loads(self.tool_text(response["result"]))
        self.assertEqual(data["executed"], 3)

    def test_06_run_batch_without_token_still_works(self):
        result = self.call_tool("run_batch", {"commands": [
            {"command": "add_box",
             "args": {"origin": [0, 0, 0], "width": 5, "depth": 5, "height": 5}},
        ]})
        self.assertFalse(result.get("isError", False))
        data = json.loads(self.tool_text(result))
        self.assertEqual(data["executed"], 1)

    def test_07_close_model_tool(self):
        # Los tests anteriores dejaron geometría sin guardar: close_model
        # exige force (o guardar antes) — se comprueba la protección y el
        # cierre forzado.
        result = self.call_tool("close_model", {})
        self.assertTrue(result.get("isError", False))
        self.assertIn("cambios sin guardar", self.tool_text(result))
        result = self.call_tool("close_model", {"force": True})
        self.assertFalse(result.get("isError", False))
        data = json.loads(self.tool_text(result))
        self.assertTrue(data["closed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
