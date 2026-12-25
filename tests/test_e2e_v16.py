"""test_e2e_v16.py — Tests E2E de la fase Security Foundation (v1.6).

Cobertura E2E contra el mock real (plugin completo + protocolo v2):

- Autorización por cliente/perfil: el observador solo lee; el modelador
  crea pero no borra; el admin lo hace todo. Denegaciones con el permiso
  en el mensaje.
- La autorización cubre CADA PASO de un batch (un observador no puede
  colar un add_box dentro de un lote).
- execute_ruby: bloqueado por defecto; con activación local (--ruby-exec)
  funciona para admin y queda auditado; para observador lo niega el
  permiso ruby.execute.
- Registro de auditoría: get_audit_log con cadena válida y exportación
  con política de sobrescritura; security.manage restringido a admin.
- Políticas de archivos: raíces, sobrescritura explícita y denegación
  por permiso files.overwrite, todo vía comandos reales.
- Identidad HTTP: sin cliente vinculado el token solo sirve para /health
  (los comandos se deniegan con explicación).

Para probar perfiles limitados se pre-siembra clients.json con clientes
de cada perfil ANTES de arrancar el mock (el plugin respeta un almacén
sano ya poblado).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(os.path.dirname(TESTS_DIR), "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")

sys.path.insert(0, SERVER_DIR)
sys.path.insert(0, TESTS_DIR)

import sec_helper  # noqa: E402
from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402

TOKEN = "token-v16"


def seed_store(sec_dir: str, clients: list[dict]) -> None:
    """Pre-siembra clients.json con los clientes indicados (secretos hex)."""
    import secrets as pysecrets

    payload = {
        "version": 1,
        "updated_at": "2026-12-26T00:00:00Z",
        "clients": [
            {
                "id": c["id"], "name": c.get("name", c["id"]),
                "profile": c["profile"], "permissions": c.get("permissions", []),
                "secret": pysecrets.token_hex(32),
                "created_at": "2026-12-26T00:00:00Z",
                "revoked": False, "revoked_at": "",
            }
            for c in clients
        ],
    }
    with open(os.path.join(sec_dir, "clients.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f)


def start_mock_v16(port: int, extra_flags: list[str] | None = None,
                   clients: list[dict] | None = None,
                   http_port: int | None = None):
    """Mock con directorio de seguridad propio y clientes pre-sembrados.

    Devuelve (proc, {id: secret}) con los secretos generados.
    """
    sec_dir = sec_helper.prepare_security_env("v16")
    secrets = {}
    if clients:
        seed_store(sec_dir, clients)
        # Releer para conocer los secretos generados.
        with open(os.path.join(sec_dir, "clients.json"), encoding="utf-8") as f:
            data = json.load(f)
        secrets = {c["id"]: c["secret"] for c in data["clients"]}
    argv = [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)]
    if http_port:
        argv += [str(http_port), TOKEN, "--http-client",
                 clients[0]["id"] if clients else "default"]
    argv += extra_flags or []
    proc = subprocess.Popen(
        argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    for _ in range(150):
        ready = False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                ready = http_port is None
                if http_port:
                    try:
                        with socket.create_connection(("127.0.0.1", http_port),
                                                       timeout=0.2):
                            ready = True
                    except OSError:
                        pass
        except OSError:
            pass
        if ready:
            if not clients:
                # Credenciales del cliente 'default' que crea el plugin.
                cid, sec = sec_helper.default_credentials(sec_dir)
                secrets = {cid: sec}
            return proc, secrets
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
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


CLIENTS = [
    {"id": "admin-t", "name": "Admin de pruebas", "profile": "admin"},
    {"id": "editor-t", "name": "Editor de pruebas", "profile": "editor"},
    {"id": "modelador-t", "name": "Modelador de pruebas", "profile": "modelador"},
    {"id": "observador-t", "name": "Observador de pruebas", "profile": "observador"},
]


class TestAuthorizationE2E(unittest.TestCase):
    """Perfiles y permisos aplicados en Ruby antes de despachar."""

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.secrets = start_mock_v16(9915, clients=CLIENTS)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def _bridge(self, client_id: str, **kw) -> SketchupBridge:
        return SketchupBridge(port=9915, heartbeat_interval=0,
                              client_id=client_id,
                              secret=self.secrets[client_id], **kw)

    def test_admin_can_read_and_create(self):
        b = self._bridge("admin-t")
        try:
            self.assertTrue(b.call("ping")["pong"])
            self.assertGreaterEqual(b.call("get_context")["entities_count"], 0)
            box = b.call("add_box", {"origin": [0, 0, 0], "width": 5,
                                     "depth": 5, "height": 5})
            self.assertEqual(box["type"], "face")
        finally:
            b.close()

    def test_observador_can_read_but_not_create(self):
        b = self._bridge("observador-t")
        try:
            self.assertTrue(b.call("ping")["pong"])
            ctx = b.call("get_context")  # model.read
            self.assertIsInstance(ctx["entities_count"], int)
            info = b.call("list_entities", {"limit": 5})  # entity.read
            self.assertIn("entities", info)
            with self.assertRaises(BridgeError) as cm:
                b.call("add_box", {"origin": [0, 0, 0], "width": 5,
                                   "depth": 5, "height": 5})
            self.assertIn("geometry.create", str(cm.exception))
            self.assertIn("observador", str(cm.exception))
        finally:
            b.close()

    def test_observador_cannot_delete(self):
        admin = self._bridge("admin-t")
        obs = self._bridge("observador-t")
        try:
            box = admin.call("add_box", {"origin": [10, 0, 0], "width": 2,
                                         "depth": 2, "height": 2})
            with self.assertRaises(BridgeError) as cm:
                obs.call("delete_entity", {"entity_id": box["id"]})
            self.assertIn("geometry.delete", str(cm.exception))
            # La entidad sigue viva: la denegación no toca el modelo.
            info = admin.call("get_entity_info", {"entity_id": box["id"]})
            self.assertEqual(info["id"], box["id"])
        finally:
            admin.close()
            obs.close()

    def test_modelador_creates_but_neither_deletes_nor_lifecycle(self):
        b = self._bridge("modelador-t")
        try:
            box = b.call("add_box", {"origin": [20, 0, 0], "width": 1,
                                     "depth": 1, "height": 1})
            self.assertEqual(box["type"], "face")
            with self.assertRaises(BridgeError) as cm:
                b.call("erase_entities", {"entity_ids": [box["id"]]})
            self.assertIn("geometry.delete", str(cm.exception))
            with self.assertRaises(BridgeError) as cm:
                b.call("new_model", {})
            self.assertIn("model.lifecycle", str(cm.exception))
        finally:
            b.close()

    def test_editor_can_delete_and_lifecycle_but_not_ruby(self):
        b = self._bridge("editor-t")
        try:
            box = b.call("add_box", {"origin": [30, 0, 0], "width": 1,
                                     "depth": 1, "height": 1})
            self.assertTrue(b.call("delete_entity",
                                   {"entity_id": box["id"]})["deleted"])
            # ruby.execute es solo admin (y además requiere activación local).
            with self.assertRaises(BridgeError) as cm:
                b.call("execute_ruby", {"code": "1 + 1"})
            self.assertIn("ruby.execute", str(cm.exception))
        finally:
            b.close()

    def test_batch_authorizes_every_step(self):
        """El observador no puede colar comandos prohibidos en un batch."""
        obs = self._bridge("observador-t")
        try:
            with self.assertRaises(BridgeError) as cm:
                obs.call("batch", {"commands": [
                    {"command": "ping", "args": {}},
                    {"command": "add_box",
                     "args": {"origin": [0, 0, 0], "width": 1,
                              "depth": 1, "height": 1}},
                ]})
            self.assertIn("batch[1]", str(cm.exception))
            self.assertIn("geometry.create", str(cm.exception))
        finally:
            obs.close()

    def test_batch_allowed_steps_run_for_observador(self):
        obs = self._bridge("observador-t")
        try:
            res = obs.call("batch", {"commands": [
                {"command": "ping", "args": {}},
                {"command": "get_context", "args": {}},
            ]})
            self.assertEqual(res["executed"], 2)
        finally:
            obs.close()

    def test_denied_response_shape_over_raw_socket(self):
        """La denegación viaja con denied=true y el permiso en el error."""
        import sec_helper as sh
        sock = socket.create_connection(("127.0.0.1", 9915), timeout=10)
        try:
            key = sh.handshake(sock, "observador-t", self.secrets["observador-t"])
            sock.sendall(sh.command_line(key, 1, 50, "delete_entity",
                                         {"entity_id": 1}))
            data = json.loads(sock.makefile().readline())
        finally:
            sock.close()
        self.assertFalse(data["ok"])
        self.assertTrue(data.get("denied"))
        self.assertIn("geometry.delete", data["error"])


class TestRubyGateE2E(unittest.TestCase):
    """execute_ruby: doble puerta (permiso del cliente + activación local)."""

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.secrets = start_mock_v16(
            9916, extra_flags=["--ruby-exec"], clients=CLIENTS)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_admin_with_local_enable_runs_ruby(self):
        b = SketchupBridge(port=9916, heartbeat_interval=0,
                           client_id="admin-t",
                           secret=self.secrets["admin-t"])
        try:
            result = b.call("execute_ruby", {"code": "2 + 3"})
            self.assertEqual(result["result"], "5")
            # La ejecución queda auditada (con hash, sin código).
            audit = b.call("get_audit_log", {"event": "ruby.executed", "limit": 5})
            self.assertTrue(audit["chain_valid"])
            events = [e for e in audit["events"]
                      if e["data"].get("client") == "admin-t"]
            self.assertGreaterEqual(len(events), 1)
            self.assertNotIn("2 + 3", json.dumps(events))
        finally:
            b.close()

    def test_admin_without_local_enable_is_blocked(self):
        """Sin --ruby-exec (mock aparte): el permiso no basta."""
        proc, secrets = start_mock_v16(9917, clients=CLIENTS)
        try:
            b = SketchupBridge(port=9917, heartbeat_interval=0,
                               client_id="admin-t", secret=secrets["admin-t"])
            try:
                with self.assertRaises(BridgeError) as cm:
                    b.call("execute_ruby", {"code": "2 + 3"})
                self.assertIn("BLOQUEADO", str(cm.exception))
                self.assertIn("Seguridad y clientes", str(cm.exception))
            finally:
                b.close()
        finally:
            stop_mock(proc)


class TestAuditE2E(unittest.TestCase):
    """Registro de auditoría: lectura verificada y exportación."""

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.secrets = start_mock_v16(9918, clients=CLIENTS)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_admin_reads_audit_with_valid_chain(self):
        b = SketchupBridge(port=9918, heartbeat_interval=0,
                           client_id="admin-t", secret=self.secrets["admin-t"])
        try:
            b.call("ping")
            b.call("add_box", {"origin": [0, 0, 0], "width": 1, "depth": 1,
                               "height": 1})
            audit = b.call("get_audit_log", {"limit": 50})
            self.assertTrue(audit["chain_valid"])
            events = audit["events"]
            self.assertTrue(any(e["event"] == "cmd.ok" and
                                e["data"].get("command") == "add_box"
                                for e in events))
            # Nunca secretos en el registro.
            for client_secret in self.secrets.values():
                self.assertNotIn(client_secret, json.dumps(events))
        finally:
            b.close()

    def test_observador_cannot_read_audit(self):
        b = SketchupBridge(port=9918, heartbeat_interval=0,
                           client_id="observador-t",
                           secret=self.secrets["observador-t"])
        try:
            with self.assertRaises(BridgeError) as cm:
                b.call("get_audit_log", {"limit": 10})
            self.assertIn("security.manage", str(cm.exception))
        finally:
            b.close()

    def test_export_with_overwrite_policy(self):
        b = SketchupBridge(port=9918, heartbeat_interval=0,
                           client_id="editor-t", secret=self.secrets["editor-t"])
        try:
            # security.manage es solo admin: el editor no puede exportar la
            # auditoría (comprueba el permiso ANTES que la política de rutas).
            with self.assertRaises(BridgeError) as cm:
                with tempfile.NamedTemporaryFile(suffix=".json",
                                                delete=False) as f:
                    path = f.name
                b.call("export_audit_log", {"path": path})
            self.assertIn("security.manage", str(cm.exception))
        finally:
            b.close()
        admin = SketchupBridge(port=9918, heartbeat_interval=0,
                               client_id="admin-t",
                               secret=self.secrets["admin-t"])
        try:
            with tempfile.NamedTemporaryFile(suffix=".json",
                                             delete=False) as f:
                path = f.name
            # 1) Sin overwrite y existente → denegado (política explícita).
            with self.assertRaises(BridgeError) as cm:
                admin.call("export_audit_log", {"path": path})
            self.assertIn("overwrite", str(cm.exception))
            # 2) Con overwrite=true y files.overwrite (admin) → exportado.
            res = admin.call("export_audit_log", {"path": path,
                                                  "overwrite": True})
            self.assertTrue(res["exported"])
            self.assertGreaterEqual(res["events"], 1)
            with open(path, encoding="utf-8") as f:
                exported = json.load(f)
            self.assertIn("chain_valid", exported)
            self.assertIn("events", exported)
        finally:
            admin.close()
            os.unlink(path)


class TestFilePolicyE2E(unittest.TestCase):
    """Políticas de rutas y sobrescritura sobre comandos reales."""

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.secrets = start_mock_v16(9919, clients=CLIENTS)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_export_outside_roots_denied(self):
        b = SketchupBridge(port=9919, heartbeat_interval=0,
                           client_id="admin-t", secret=self.secrets["admin-t"])
        try:
            with self.assertRaises(BridgeError) as cm:
                b.call("export_model", {"path": "/etc/skmcp_fuga.stl"})
            self.assertIn("raíces", str(cm.exception))
        finally:
            b.close()

    def test_export_overwrite_policy_by_permission(self):
        admin = SketchupBridge(port=9919, heartbeat_interval=0,
                               client_id="admin-t",
                               secret=self.secrets["admin-t"])
        modelador = SketchupBridge(port=9919, heartbeat_interval=0,
                                   client_id="modelador-t",
                                   secret=self.secrets["modelador-t"])
        try:
            with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as f:
                target = f.name
            # 1) Existe y sin overwrite → denegado para cualquiera.
            with self.assertRaises(BridgeError) as cm:
                admin.call("export_model", {"path": target})
            self.assertIn("overwrite", str(cm.exception))
            # 2) overwrite=true pero SIN files.overwrite (modelador) →
            #    denegado por permiso.
            with self.assertRaises(BridgeError) as cm:
                modelador.call("export_model", {"path": target,
                                                "overwrite": True})
            self.assertIn("files.overwrite", str(cm.exception))
            # 3) overwrite=true con files.overwrite (admin) → exportado.
            res = admin.call("export_model", {"path": target,
                                              "overwrite": True})
            self.assertTrue(res["exported"])
        finally:
            admin.close()
            modelador.close()
            os.unlink(target)

    def test_import_outside_roots_denied(self):
        b = SketchupBridge(port=9919, heartbeat_interval=0,
                           client_id="admin-t", secret=self.secrets["admin-t"])
        try:
            with self.assertRaises(BridgeError) as cm:
                # /etc/passwd existe pero está fuera de las raíces de lectura.
                b.call("import_file", {"path": "/etc/passwd"})
            self.assertIn("raíces", str(cm.exception))
        finally:
            b.close()

    def test_file_denials_are_audited(self):
        b = SketchupBridge(port=9919, heartbeat_interval=0,
                           client_id="admin-t", secret=self.secrets["admin-t"])
        try:
            audit = b.call("get_audit_log", {"event": "file.denied", "limit": 20})
            self.assertTrue(audit["chain_valid"])
            self.assertGreaterEqual(len(audit["events"]), 1)
        finally:
            b.close()


class TestHttpNoClientE2E(unittest.TestCase):
    """Arranque HTTP SIN cliente vinculado → /health OK, comandos 403.

    Reproduce la actualización de un usuario que tenía el HTTP activado:
    el servidor arranca (diagnóstico remoto posible), pero un token
    válido ya no basta: sin la acción local de vincular un cliente, el
    servidor deniega TODOS los comandos con la explicación de migración.
    """

    @classmethod
    def setUpClass(cls):
        cls.http_port = 9922
        cls.tcp_port = 9920
        # Arranque manual SIN --http-client (el vínculo es acción local).
        sec_dir = sec_helper.prepare_security_env("v16-noclient")
        argv = [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"),
                str(cls.tcp_port), str(cls.http_port), TOKEN]
        cls.proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        for _ in range(150):
            ready = False
            try:
                with socket.create_connection(("127.0.0.1", cls.tcp_port),
                                               timeout=0.2):
                    try:
                        with socket.create_connection(("127.0.0.1", cls.http_port),
                                                       timeout=0.2):
                            ready = True
                    except OSError:
                        pass
            except OSError:
                pass
            if ready:
                break
            if proc_dead(cls.proc):
                out = cls.proc.stdout.read() if cls.proc.stdout else ""
                raise RuntimeError(f"El mock murió al arrancar:\n{out}")
            time.sleep(0.1)
        else:
            cls.proc.kill()
            raise RuntimeError(
                "El mock no abrió los puertos a tiempo: el HTTP debe arrancar "
                "aunque no haya cliente vinculado (solo /health y 403).")

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_command_returns_403_with_explanation(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port,
                                          timeout=10)
        headers = {"Content-Type": "application/json",
                   "Authorization": f"Bearer {TOKEN}"}
        conn.request("POST", "/command",
                     body=json.dumps({"id": 1, "command": "ping",
                                      "args": {}}), headers=headers)
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 403)
        self.assertIn("cliente vinculado", payload["error"])

    def test_health_still_200(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port,
                                          timeout=10)
        conn.request("GET", "/health")
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertTrue(payload["ok"])


class TestHttpLinkedIdentityE2E(unittest.TestCase):
    """Con cliente vinculado, la identidad determina los permisos HTTP."""

    @classmethod
    def setUpClass(cls):
        cls.http_port = 9922  # reutilizable: el mock anterior ya está parado
        cls.tcp_port = 9920
        # Vincular al OBSERVADOR: por HTTP solo debería poder leer.
        cls.proc, cls.secrets = start_mock_v16(
            cls.tcp_port, http_port=cls.http_port,
            clients=[CLIENTS[3]])  # observador-t

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def _post(self, path: str, body: dict | None = None,
              token: str | None = TOKEN):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port,
                                          timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        conn.request("POST", path, body=json.dumps(body or {}),
                     headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        conn.close()
        # /command responde ndjson en streaming: la primera línea no vacía
        # con "id" es la respuesta del comando.
        for line in raw.splitlines():
            line = line.strip()
            if line:
                return resp.status, json.loads(line)
        return resp.status, {}

    def test_observador_reads_over_http(self):
        status, data = self._post("/command", {"id": 1, "command": "get_context",
                                                "args": {}})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIsInstance(data["result"]["entities_count"], int)

    def test_observador_cannot_create_over_http(self):
        status, data = self._post("/command", {
            "id": 2, "command": "add_box",
            "args": {"origin": [0, 0, 0], "width": 1, "depth": 1, "height": 1}})
        # La denegación llega como respuesta ndjson del comando (200 HTTP):
        # el transporte funcionó; el PLUGIN denegó la autorización.
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertTrue(data.get("denied"))
        self.assertIn("geometry.create", data["error"])


def proc_dead(proc: subprocess.Popen) -> bool:
    return proc.poll() is not None


if __name__ == "__main__":
    unittest.main(verbosity=2)
