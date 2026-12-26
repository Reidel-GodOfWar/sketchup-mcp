"""test_bridge.py — Tests unitarios del bridge TCP y la conversión de unidades.

Usan un servidor TCP falso (en el mismo proceso) que responde según el
protocolo JSON-lines autenticado v2 (handshake HMAC-SHA256 + MAC por
mensaje, igual que el plugin real desde v1.6), sin necesidad de Ruby ni
SketchUp.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(os.path.dirname(TESTS_DIR), "server")
sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402
from sketchup_mcp_server.core import (  # noqa: E402
    to_len,
    to_point,
    unit_factor,
)

# Credenciales fijas del servidor falso (el handshake real las valida).
FAKE_CLIENT_ID = "cliente-test"
FAKE_SECRET_HEX = secrets.token_hex(32)
SESSION_LABEL = b"skmcp-session-v2"


class FakePluginServer(threading.Thread):
    """Servidor JSON-lines falso con handshake v2 del protocolo.

    Aplica el mismo desafío-respuesta HMAC-SHA256 que el plugin (v1.6):
    hello → auth_challenge, auth_response verificada → auth_ok; después
    atiende comandos con args como cadena JSON cruda (la MAC de cada
    mensaje no se verifica aquí: estos tests cubren la lógica del
    bridge, el cripto se cubre en los tests E2E contra el plugin real).
    """

    def __init__(self, port: int):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port or 0))  # 0 = puerto libre del SO
        self.port = self.sock.getsockname()[1]
        self.running = True
        self._clients = set()
        self._clients_lock = threading.Lock()

    def run(self):
        self.sock.listen(4)
        while self.running:
            try:
                client, _ = self.sock.accept()
            except OSError:
                break
            with self._clients_lock:
                self._clients.add(client)
            threading.Thread(target=self.serve, args=(client,), daemon=True).start()

    def serve(self, client: socket.socket):
        with client:
            reader = client.makefile()
            authed = False
            server_nonce = None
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
                if not authed and "hello" in req:
                    server_nonce = secrets.token_hex(16)
                    client.sendall((json.dumps({"auth_challenge": {
                        "session_id": "fake-session", "nonce": server_nonce,
                        "version": 2, "expires_in": 60}}) + "\n").encode())
                    continue
                if not authed and "auth_response" in req:
                    secret_bytes = bytes.fromhex(FAKE_SECRET_HEX)
                    expected = hmac.new(
                        secret_bytes, (server_nonce + req["auth_response"]["nonce"]).encode(),
                        hashlib.sha256,
                    ).hexdigest()
                    if req["auth_response"].get("mac") == expected:
                        authed = True
                        client.sendall((json.dumps({"auth_ok": {
                            "session_id": "fake-session",
                            "client_id": FAKE_CLIENT_ID,
                            "profile": "admin", "permissions": []}}) + "\n").encode())
                    else:
                        client.sendall((json.dumps({"auth_error": {
                            "code": "bad_mac", "error": "MAC inválida"}}) + "\n").encode())
                    continue
                if not authed:
                    client.sendall((json.dumps({"auth_error": {
                        "code": "auth_required", "error": "autentícate"}}) + "\n").encode())
                    return
                resp = self.handle(req)
                client.sendall((json.dumps(resp) + "\n").encode())
            # Al salir del with, el socket del cliente queda cerrado.
        with self._clients_lock:
            self._clients.discard(client)

    def handle(self, req: dict) -> dict:
        cmd = req.get("command")
        args = req.get("args")
        # v1.6: los args viajan como cadena JSON cruda.
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        args = args or {}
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
        # Cerrar también las conexiones establecidas: así el bridge nota
        # la caída del servidor y reconecta de verdad (v1.6).
        with self._clients_lock:
            clients = list(self._clients)
            self._clients.clear()
        for c in clients:
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                c.close()
            except OSError:
                pass
        self.sock.close()


class TestBridgeAgainstFakeServer(unittest.TestCase):
    """Comportamiento del bridge contra un servidor que respeta el protocolo."""

    @classmethod
    def setUpClass(cls):
        cls.fake = FakePluginServer(0)
        cls.fake.start()
        cls.port = cls.fake.port
        cls.bridge = SketchupBridge(port=cls.port, timeout=5.0,
                                    client_id=FAKE_CLIENT_ID,
                                    secret=FAKE_SECRET_HEX)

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
        bridge = SketchupBridge(port=dead_port, timeout=2.0,
                                client_id=FAKE_CLIENT_ID, secret=FAKE_SECRET_HEX)
        with self.assertRaises(BridgeError) as ctx:
            bridge.call("ping")
        self.assertIn("No se pudo conectar", str(ctx.exception))
        self.assertIn("SketchUp", str(ctx.exception))

    def test_missing_credentials_explains_migration(self):
        """v1.6: contra un servidor vivo, sin credenciales NI almacén
        descubrible, el bridge explica la migración en vez de fallar con
        un error críptico. v1.6.2: si hay almacén local, se usa (test de
        abajo); este test fuerza el caso "nada configurado, nada
        encontrado" despejando las variables de descubrimiento.
        v1.10.1: Path.home() se parchea para que el fallback
        ~/.sketchup_mcp/security (issue #4) no encuentre el almacén real
        del desarrollador y el test siga siendo hermético."""
        saved = {}
        for var in ("SKETCHUP_MCP_CLIENT_ID", "SKETCHUP_MCP_SECRET",
                    "SKETCHUP_MCP_SECURITY_DIR"):
            saved[var] = os.environ.pop(var, None)
        self.addCleanup(lambda: [
            os.environ.__setitem__(k, v) if v is not None
            else os.environ.pop(k, None)
            for k, v in saved.items()
        ])
        empty_home = tempfile.mkdtemp(prefix="skmcp-bridge-home-")
        self.addCleanup(shutil.rmtree, empty_home, True)
        patcher = mock.patch.object(Path, "home",
                                    return_value=Path(empty_home))
        patcher.start()
        self.addCleanup(patcher.stop)
        bridge = SketchupBridge(port=self.port, timeout=5.0,
                                client_id="", secret="")
        try:
            with self.assertRaises(BridgeError) as ctx:
                bridge.call("ping")
            self.assertIn("credenciales", str(ctx.exception))
            self.assertIn("SKETCHUP_MCP_SECRET", str(ctx.exception))
            self.assertIn("clients.json", str(ctx.exception))
        finally:
            bridge.close()

    def test_auto_discovered_credentials_handshake(self):
        """v1.6.2: sin credenciales configuradas PERO con almacén local
        (clients.json del plugin), el bridge lo descubre y el handshake
        completa solo — el caso "instalar y funcionar"."""
        store = tempfile.mkdtemp(prefix="skmcp-bridge-store-")
        self.addCleanup(shutil.rmtree, store, True)
        # El almacén del plugin con las MISMAS credenciales del servidor
        # falso: descubrirlo debe bastar para autenticarse.
        Path(store, "clients.json").write_text(json.dumps({
            "clients": [{"id": FAKE_CLIENT_ID, "secret": FAKE_SECRET_HEX,
                        "profile": "admin"}]
        }), encoding="utf-8")
        saved_env = {}
        for var in ("SKETCHUP_MCP_CLIENT_ID", "SKETCHUP_MCP_SECRET"):
            saved_env[var] = os.environ.pop(var, None)
        saved_dir = os.environ.get("SKETCHUP_MCP_SECURITY_DIR")
        os.environ["SKETCHUP_MCP_SECURITY_DIR"] = store

        def _restore():
            for k, v in saved_env.items():
                if v is not None:
                    os.environ[k] = v
            if saved_dir is None:
                os.environ.pop("SKETCHUP_MCP_SECURITY_DIR", None)
            else:
                os.environ["SKETCHUP_MCP_SECURITY_DIR"] = saved_dir
        self.addCleanup(_restore)

        bridge = SketchupBridge(port=self.port, timeout=5.0,
                                client_id="", secret="")
        try:
            self.assertEqual(bridge.call("ping"), {"pong": True})
            self.assertEqual(bridge.client_id, FAKE_CLIENT_ID)
        finally:
            bridge.close()

    def test_wrong_secret_rejected_with_clear_message(self):
        bridge = SketchupBridge(port=self.port, timeout=5.0,
                                client_id=FAKE_CLIENT_ID,
                                secret="b" * 64)
        try:
            with self.assertRaises(BridgeError) as ctx:
                bridge.call("ping")
            self.assertIn("bad_mac", str(ctx.exception))
        finally:
            bridge.close()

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
