"""test_mcp_v12.py — Ciclo MCP (stdio) de las novedades v1.2.0 contra el mock
de SketchUp: las 16 herramientas nuevas aparecen en tools/list y responden a
tools/call, la paginación funciona a través del servidor y los errores
llegan bien formados al cliente.

Arranca el mock Ruby + el servidor MCP real como subprocesos y habla
JSON-RPC 2.0 por stdio.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sec_helper  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")
MOCK_PORT = 9888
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


class TestMCPV12(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 200

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env('mcpv12')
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
            "clientInfo": {"name": "test", "version": "1.2.0"},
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
        """Extrae el JSON de la respuesta de una herramienta."""
        assert "result" in result, result
        text = result["result"]["content"][0]["text"]
        return json.loads(text)

    # ------------------------------------------------------------------

    def test_01_new_tools_listed(self):
        result = self._rpc("tools/list")
        names = {t["name"] for t in result["result"]["tools"]}
        expected = {
            "array_copy", "array_copy_radial",
            "select_by_type", "select_by_layer", "select_by_bounds",
            "add_dimension", "add_section_plane",
            "list_styles", "set_style",
            "get_shadow_info", "set_shadows",
            "get_rendering_options", "set_rendering_options",
            "save_component", "load_component", "list_component_library",
        }
        missing = expected - names
        self.assertEqual(missing, set(), f"Herramientas ausentes: {missing}")
        # draw_text sigue existiendo y list_entities sigue existiendo.
        self.assertIn("draw_text", names)
        self.assertIn("list_entities", names)

    def test_02_array_copy_mcp(self):
        group = self._payload(self._tool("add_group", {"name": "Poste valla"}))
        result = self._payload(self._tool("array_copy", {
            "entity_id": group["id"],
            "vector": [0, 36, 0],
            "count": 3,
        }))
        self.assertEqual(result["count"], 3)

    def test_03_array_copy_radial_mcp(self):
        group = self._payload(self._tool("add_group", {"name": "Pilar"}))
        result = self._payload(self._tool("array_copy_radial", {
            "entity_id": group["id"],
            "count": 8,
            "center": [0, 0, 0],
            "total_angle": 360,
        }))
        self.assertEqual(result["count"], 8)

    def test_04_select_by_type_mcp(self):
        self._tool("draw_edge", {"start": [0, 0, 0], "end": [5, 0, 0]})
        result = self._payload(self._tool("select_by_type", {"type": "edge"}))
        self.assertEqual(result["matched"], 1)

    def test_05_select_by_bounds_mcp(self):
        self._tool("draw_face", {
            "points": [[1, 1, 0], [4, 1, 0], [4, 4, 0]],
        })
        result = self._payload(self._tool("select_by_bounds", {
            "min": [0, 0, 0], "max": [10, 10, 10],
        }))
        self.assertGreaterEqual(result["matched"], 1)

    def test_06_add_dimension_mcp(self):
        result = self._payload(self._tool("add_dimension", {
            "start": [0, 0, 0], "end": [96, 0, 0], "unit": "in",
        }))
        self.assertEqual(result["type"], "dimension")

    def test_07_add_section_plane_mcp(self):
        result = self._payload(self._tool("add_section_plane", {
            "point": [0, 0, 48], "normal": [0, 0, 1],
        }))
        self.assertEqual(result["type"], "section_plane")

    def test_08_draw_text_styled_mcp(self):
        result = self._payload(self._tool("draw_text", {
            "point": [0, 0, 60],
            "text": "Cocina",
            "color": "#00FF00",
            "bold": True,
        }))
        self.assertEqual(result["type"], "text")

    def test_09_styles_mcp(self):
        styles = self._payload(self._tool("list_styles"))
        self.assertGreaterEqual(styles["count"], 1)
        applied = self._payload(self._tool("set_style", {
            "name": styles["styles"][0],
        }))
        self.assertEqual(applied["style"], styles["styles"][0])

    def test_10_set_style_unknown_returns_error(self):
        result = self._tool("set_style", {"name": "Estilo inexistente"})
        self.assertTrue(result["result"]["isError"])
        self.assertIn("estilos disponibles", result["result"]["content"][0]["text"])

    def test_11_shadows_mcp(self):
        applied = self._payload(self._tool("set_shadows", {
            "time": "09:15", "date": "2026-03-20", "enabled": True,
        }))
        self.assertIs(applied["shadows_on"], True)
        self.assertEqual(applied["time_seconds"], 9 * 3600 + 15 * 60)
        info = self._payload(self._tool("get_shadow_info"))
        self.assertEqual(info["TimeSeconds"], 33300)

    def test_12_rendering_options_mcp(self):
        applied = self._payload(self._tool("set_rendering_options", {
            "options": {"DrawGround": False},
        }))
        self.assertEqual(applied["applied"], ["DrawGround"])
        current = self._payload(self._tool("get_rendering_options"))
        self.assertIs(current["DrawGround"], False)

    def test_13_component_library_mcp(self):
        tmpdir = tempfile.mkdtemp(prefix="skp_mcp_")
        self._tool("create_component_definition", {"name": "Mesa MCP"})
        path = os.path.join(tmpdir, "Mesa MCP.skp")
        saved = self._payload(self._tool("save_component", {
            "definition": "Mesa MCP", "path": path,
        }))
        self.assertIs(saved["saved"], True)
        listing = self._payload(self._tool("list_component_library", {
            "directory": tmpdir,
        }))
        self.assertIn("Mesa MCP.skp", listing["components"])
        loaded = self._payload(self._tool("load_component", {
            "path": path, "position": [0, 0, 0],
        }))
        self.assertEqual(loaded["definition"], "Mesa MCP")
        self.assertIn("instance", loaded)

    def test_14_pagination_over_mcp(self):
        # Modelo nuevo + 3 aristas → 2 páginas con limit=2.
        self._tool("new_model")
        for i in range(3):
            self._tool("draw_edge", {
                "start": [i, 0, 0], "end": [i + 1, 0, 0],
            })
        page1 = self._payload(self._tool("list_entities", {"limit": 2}))
        self.assertEqual(len(page1["entities"]), 2)
        self.assertIsNotNone(page1["next_cursor"])
        page2 = self._payload(self._tool("list_entities", {
            "limit": 2, "after": page1["next_cursor"],
        }))
        self.assertEqual(len(page2["entities"]), 1)
        self.assertIsNone(page2["next_cursor"])
        ids = [e["id"] for e in page1["entities"] + page2["entities"]]
        self.assertEqual(len(ids), 3)

    def test_15_pagination_invalid_cursor_error(self):
        result = self._tool("list_entities", {"after": 999999, "limit": 5})
        self.assertTrue(result["result"]["isError"])
        self.assertIn("cursor", result["result"]["content"][0]["text"])

    def test_16_new_tools_inside_run_batch(self):
        self._tool("new_model")
        result = self._payload(self._tool("run_batch", {"commands": [
            {"command": "add_group", "args": {"name": "Lote"}},
            {"command": "select_by_type", "args": {"type": "group"}},
        ]}))
        self.assertEqual(result["executed"], 2)
        self.assertTrue(result["results"][1]["result"]["matched"] >= 1)

    def test_17_utf8_names_regression(self):
        """Regresión v1.2.0: los nombres no-ASCII llegaban como BINARY desde
        el socket y String#== devolvía false aunque los bytes coincidieran
        (fallaba cualquier búsqueda por nombre con acentos/ñ). El fix fuerza
        UTF-8 al parsear (JSON es UTF-8 por especificación)."""
        self._tool("new_model")
        created = self._payload(self._tool("add_layer", {"name": "Mobilía ñandú"}))
        self.assertEqual(created["name"], "Mobilía ñandú")
        # Antes del fix esta búsqueda fallaba con «No se encontró la capa».
        active = self._payload(self._tool("set_active_layer", {
            "name": "Mobilía ñandú",
        }))
        self.assertEqual(active["active"], "Mobilía ñandú")
        # Y set_style con nombres acentuados (el caso que lo destapó).
        styles = self._payload(self._tool("list_styles"))
        applied = self._payload(self._tool("set_style", {
            "name": styles["styles"][0],
        }))
        self.assertEqual(applied["style"], styles["styles"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
