"""test_e2e_v162.py — E2E del autodescubrimiento de credenciales (v1.6.2).

Reproduce EXACTAMENTE el escenario que bloqueaba a los usuarios de
opencode/Claude Desktop tras v1.6.0: servidor MCP real arrancado SIN
SKETCHUP_MCP_CLIENT_ID/SECRET (las plantillas antiguas no las incluían y
nadie quiere copiar secretos a mano en el caso local). Desde v1.6.2 el
servidor encuentra solo el clients.json del plugin (aquí: el del mock,
vía SKETCHUP_MCP_SECURITY_DIR) y el ciclo completo funciona:
initialize → ping → dibujar → get_versions.

Habla JSON-RPC 2.0 por stdio con el servidor MCP como cualquier cliente.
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
MOCK_PORT = 9902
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


class TestAutoDiscoveryE2E(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 400

    @classmethod
    def setUpClass(cls):
        # Directorio de seguridad propio del mock (el plugin real usa
        # %APPDATA%/.../sketchup_mcp/security; el puente de tests usa este).
        sec_dir = sec_helper.prepare_security_env("v162")
        cls.sec_dir = sec_dir
        cls.proc_mock = subprocess.Popen(
            [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(MOCK_PORT)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        wait_port(MOCK_PORT)
        # Espera a que el mock escriba clients.json (y a que el plugin cree
        # su cliente 'default'); NO usamos esas variables de entorno aquí:
        # el servidor debe ENCONTRARLAS SOLO. default_credentials solo
        # sirve de barrera de sincronización.
        sec_helper.default_credentials(sec_dir)

        env = dict(os.environ)
        env["SKETCHUP_MCP_PORT"] = str(MOCK_PORT)
        env["PYTHONPATH"] = SERVER_DIR
        # EL CORAZÓN DEL TEST: sin credenciales explícitas, como en la
        # config de opencode que seguía la plantilla antigua.
        env.pop("SKETCHUP_MCP_CLIENT_ID", None)
        env.pop("SKETCHUP_MCP_SECRET", None)
        env["SKETCHUP_MCP_SECURITY_DIR"] = sec_dir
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
            "clientInfo": {"name": "test-v162", "version": "1.6.2"},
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
        return self._rpc("tools/call", {"name": name,
                                        "arguments": arguments or {}})

    @staticmethod
    def _payload(result):
        assert "result" in result, result
        assert not result["result"].get("isError"), result
        return json.loads(result["result"]["content"][0]["text"])

    # ------------------------------------------------------------------

    def test_01_ping_without_configured_credentials(self):
        """ping funciona sin haber configurado NADA: handshake completado
        con las credenciales descubiertas del almacén del plugin."""
        data = self._payload(self._tool("ping"))
        self.assertTrue(data["connected"])

    def test_02_draw_box_and_versions(self):
        """El ciclo completo de dibujo funciona: el bloqueo reportado
        («ping y de ahí no pasa») queda resuelto."""
        box = self._payload(self._tool(
            "add_box", {"origin": [0, 0, 0], "width": 2, "depth": 2,
                        "height": 1, "unit": "m"}))
        self.assertTrue(box.get("guid") or box.get("name") or box)

        versions = self._payload(self._tool("get_versions"))
        self.assertEqual(versions["plugin"], sec_helper.PLUGIN_VERSION)
        self.assertIn("ruby", versions)

    def test_03_store_was_the_only_source(self):
        """El servidor no recibió credenciales por entorno: la única
        fuente posible fue el descubrimiento local (sanity del montaje)."""
        with open(os.path.join(self.sec_dir, "clients.json"),
                  encoding="utf-8") as f:
            store = json.load(f)
        self.assertTrue(any(c.get("id") == "default" and c.get("secret")
                            for c in store["clients"]))


if __name__ == "__main__":
    unittest.main()
