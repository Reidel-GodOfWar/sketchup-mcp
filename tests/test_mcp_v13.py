"""test_mcp_v13.py — Ciclo MCP (stdio) de las novedades v1.3.0 contra el mock
de SketchUp: las 5 herramientas nuevas aparecen en tools/list y responden a
tools/call (booleanas, plantillas), y los errores de validación de
plantillas llegan bien formados al cliente para autocorregirse.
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
MOCK_PORT = 9893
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


class TestMCPV13(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 300

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env('mcpv13')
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
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
            bufsize=1,
        )
        result = cls._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1.3.0"},
        })
        assert "result" in result, result
        cls._rpc("notifications/initialized")

    @classmethod
    def tearDownClass(cls):
        if cls.proc_mcp and cls.proc_mcp.poll() is None:
            cls.proc_mcp.stdin.close()
            try:
                cls.proc_mcp.wait(timeout=3)
            except subprocess.TimeoutExpired:
                cls.proc_mcp.kill()
        if cls.proc_mock and cls.proc_mock.poll() is None:
            cls.proc_mock.send_signal(signal.SIGINT)
            try:
                cls.proc_mock.wait(timeout=3)
            except subprocess.TimeoutExpired:
                cls.proc_mock.kill()

    @classmethod
    def _rpc(cls, method, params=None):
        cls._next_id += 1
        msg = {"jsonrpc": "2.0", "id": cls._next_id, "method": method}
        if params is not None:
            msg["params"] = params
        cls.proc_mcp.stdin.write(json.dumps(msg) + "\n")
        cls.proc_mcp.stdin.flush()
        while True:
            line = cls.proc_mcp.stdout.readline()
            if not line:
                raise RuntimeError("El servidor MCP cerró la conexión.")
            data = json.loads(line)
            if data.get("id") == cls._next_id:
                return data

    def _tool(self, name, arguments=None):
        return self._rpc("tools/call", {"name": name, "arguments": arguments or {}})

    @staticmethod
    def _payload(result):
        content = result["result"]["content"]
        return json.loads(content[0]["text"])

    def test_01_new_tools_listed(self):
        result = self._rpc("tools/list")
        names = {t["name"] for t in result["result"]["tools"]}
        for expected in ("boolean_union", "boolean_subtract", "boolean_intersect",
                         "list_templates", "build_from_template"):
            self.assertIn(expected, names, f"falta la herramienta {expected}")

    def test_02_list_templates(self):
        result = self._tool("list_templates")
        payload = self._payload(result)
        self.assertEqual(payload["count"], 8)
        names = {t["name"] for t in payload["templates"]}
        self.assertIn("casa", names)
        self.assertIn("marco", names)
        # el catálogo describe los parámetros con defaults en metros
        casa = next(t for t in payload["templates"] if t["name"] == "casa")
        self.assertEqual(casa["params"]["plantas"]["default"], 1)
        self.assertEqual(casa["params"]["techo"]["choices"], ["plano", "dos_aguas"])

    def test_03_build_from_template_mesa(self):
        result = self._tool("build_from_template", {
            "template": "mesa", "params": {"ancho": 2.0, "altura": 0.9},
        })
        payload = self._payload(result)
        self.assertEqual(payload["template"], "mesa")
        self.assertEqual(payload["commands_executed"], 10)  # 5 grupos + 5 cajas
        self.assertIn("Mesa tablero", payload["groups_created"])
        self.assertIn("Mesa pata", payload["groups_created"])

    def test_04_build_from_template_position(self):
        result = self._tool("build_from_template", {
            "template": "silla", "position": [1.0, 1.0, 0.0],
        })
        payload = self._payload(result)
        self.assertEqual(payload["template"], "silla")
        # 4 patas + asiento + respaldo
        self.assertEqual(payload["commands_executed"], 12)
        self.assertIn("Silla respaldo", payload["groups_created"])

    def test_05_unknown_template_error_is_actionable(self):
        result = self._tool("build_from_template", {"template": "rascacielos"})
        self.assertTrue(result["result"]["isError"])
        text = result["result"]["content"][0]["text"]
        self.assertIn("Disponibles", text)
        self.assertIn("casa", text)

    def test_06_invalid_param_error_lists_range(self):
        result = self._tool("build_from_template", {
            "template": "mesa", "params": {"ancho": 0.01},
        })
        self.assertTrue(result["result"]["isError"])
        text = result["result"]["content"][0]["text"]
        self.assertIn("fuera de rango", text)
        self.assertIn("ancho", text)

    def test_07_boolean_error_via_mcp(self):
        # un grupo vacío no es un sólido: el error debe llegar formado
        self._tool("run_batch", {"commands": [
            {"command": "add_group", "args": {"name": "Vacio"}},
        ]})
        result = self._tool("boolean_union", {
            "entity_a": {"type": "group", "name": "Vacio"},
            "entity_b": {"type": "group", "name": "Vacio"},
        })
        self.assertTrue(result["result"]["isError"])
        text = result["result"]["content"][0]["text"]
        self.assertIn("distintas", text)

    def test_08_boolean_union_via_mcp(self):
        # dos cajas de 6 caras por batch, luego union por MCP
        def face_cmd(parent, pts):
            return {"command": "draw_face",
                    "args": {"parent": parent, "points": pts}}

        def box_cmds(parent, x0, y0, z0, x1, y1, z1):
            return [face_cmd(parent, [
                [x0, y1, z0], [x1, y1, z0], [x1, y0, z0], [x0, y0, z0]]),
                face_cmd(parent, [
                    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]),
                face_cmd(parent, [
                    [x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]]),
                face_cmd(parent, [
                    [x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]]),
                face_cmd(parent, [
                    [x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]]),
                face_cmd(parent, [
                    [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]]),
            ]

        batch = self._tool("run_batch", {"commands": [
            {"command": "add_group", "args": {"name": "A"}},
            *box_cmds({"$ref": 0}, 0, 0, 0, 24, 24, 24),
            {"command": "add_group", "args": {"name": "B"}},
            *box_cmds({"$ref": 7}, 12, 12, 12, 36, 36, 36),
        ]})
        self.assertFalse(batch["result"].get("isError", False))
        batch_payload = self._payload(batch)
        group_a = batch_payload["results"][0]["result"]
        group_b = batch_payload["results"][7]["result"]
        self.assertEqual(group_a["type"], "group")

        union = self._tool("boolean_union", {
            "entity_a": group_a, "entity_b": group_b,
        })
        payload = self._payload(union)
        self.assertTrue(payload["manifold"], payload.get("warnings"))
        self.assertAlmostEqual(payload["volume"], 24**3 + 24**3 - 12**3, places=3)
        # conversiones de volumen añadidas por la herramienta Python
        self.assertIn("volume_m3", payload)
        self.assertIn("volume_ft3", payload)


if __name__ == "__main__":
    unittest.main()
