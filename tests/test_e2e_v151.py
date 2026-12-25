"""test_e2e_v151.py — Tests E2E de la v1.5.1 (integridad y correcciones
críticas) contra el mock de SketchUp:

1. Ciclo de vida de documentos: new_model/open_model rechazan descartar
   cambios sin guardar salvo discard_changes=true; la detección cubre
   documentos SIN ruta guardada (regresión del bug modified? && !path.empty?);
   save_model sin ruta nunca abre diálogos (error accionable).
2. Booleanas: los originales solo se borran si el resultado supera la
   validación estricta (manifold); unión de sólidos tangentes por arista
   se revierte entera y conserva operandos; strict_validation=false acepta
   el resultado conservando también los originales.
3. Hardening del servidor HTTP: límite de clientes simultáneos, timeout
   de lectura (slowloris), techo de cabeceras, rechazo de Transfer-Encoding
   y validación de Host (anti DNS rebinding).
"""

from __future__ import annotations

import http.client
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")

sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402


import sec_helper


def start_mock(port: int, http_port: int | None = None,
               token: str | None = None, read_timeout: float | None = None,
               max_clients: int | None = None) -> subprocess.Popen:
    sec_dir = sec_helper.prepare_security_env('v151')
    argv = [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)]
    if http_port and token:
        argv += [str(http_port), token]
        if read_timeout is not None:
            # Marcador --limits: el mock también acepta CERT KEY en esas
            # posiciones para los tests TLS de la v1.5 (no se mezclan).
            argv += ["--limits", str(read_timeout), str(max_clients or 8)]
    argv += ['--http-client', 'default']
    proc = subprocess.Popen(
        argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    # El puerto TCP abre un instante antes que el HTTP: hay que reintentar
    # CON pausas. El bucle antiguo giraba 50 veces sin dormir cuando el TCP
    # ya respondía pero el HTTP aún no (carrera), y agotaba el contador en
    # milisegundos («no abrió el puerto a tiempo» intermitente en CI).
    for _ in range(150):
        ready = False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                if http_port:
                    try:
                        with socket.create_connection(("127.0.0.1", http_port),
                                                       timeout=0.2):
                            ready = True
                    except OSError:
                        pass
                else:
                    ready = True
        except OSError:
            pass
        if ready:
            sec_helper.default_credentials(sec_dir)
            return proc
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


# ======================================================================
# 1. Ciclo de vida de documentos (TCP)
# ======================================================================

class TestDocumentLifecycle(unittest.TestCase):
    """new_model/open_model/save_model: sin pérdida de datos ni diálogos."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9911)
        cls.bridge = SketchupBridge(port=9911, timeout=30.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        # Estado limpio por prueba: el mock arranca sin modificar y los
        # tests ensucian a propósito (discard explícito para el reset).
        try:
            self.bridge.call("new_model", {"discard_changes": True})
        except BridgeError:
            pass

    def _make_dirty(self) -> int:
        """Crea una caja y la mueve: el modelo queda con cambios sin
        guardar SIN ruta guardada (exactamente el caso del bug v1.5.0)."""
        face = self.bridge.call("add_box", {
            "origin": {"x": 0, "y": 0, "z": 0},
            "width": 12, "depth": 12, "height": 12,
        })
        self.bridge.call("move_entity", {
            "entity_id": face["id"], "vector": {"x": 1, "y": 0, "z": 0},
        })
        return face["id"]

    def test_new_model_on_clean_model_ok(self):
        res = self.bridge.call("new_model")
        self.assertTrue(res["created"])
        self.assertFalse(res["had_unsaved_changes"])
        self.assertFalse(res["discarded_changes"])

    def test_new_model_refuses_unsaved_without_path(self):
        entity_id = self._make_dirty()
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("new_model")
        self.assertIn("cambios sin guardar", str(cm.exception))
        self.assertIn("discard_changes", str(cm.exception))
        # La entidad sigue viva: NO se perdió nada.
        info = self.bridge.call("get_entity_info", {"entity_id": entity_id})
        self.assertEqual(info["id"], entity_id)

    def test_new_model_discard_is_explicit(self):
        self._make_dirty()
        res = self.bridge.call("new_model", {"discard_changes": True})
        self.assertTrue(res["created"])
        self.assertTrue(res["discarded_changes"])
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0)

    def test_open_model_refuses_unsaved(self):
        entity_id = self._make_dirty()
        with tempfile.NamedTemporaryFile(suffix=".skp", delete=False) as f:
            skp = f.name
        try:
            with self.assertRaises(BridgeError) as cm:
                self.bridge.call("open_model", {"path": skp})
            self.assertIn("cambios sin guardar", str(cm.exception))
            info = self.bridge.call("get_entity_info", {"entity_id": entity_id})
            self.assertEqual(info["id"], entity_id)

            res = self.bridge.call("open_model",
                                   {"path": skp, "discard_changes": True})
            self.assertTrue(res["opened"])
            self.assertTrue(res["discarded_changes"])
        finally:
            os.unlink(skp)

    def test_open_model_missing_file_fails(self):
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("open_model", {"path": "/no/existe/modelo.skp"})
        self.assertIn("no existe", str(cm.exception).lower())

    def test_save_model_without_path_never_opens_dialog(self):
        # v1.5.0 abría UI.savepanel (bloqueante) y en el mock "guardaba"
        # a una ruta inventada. v1.5.1: error accionable que pide
        # save_model_as con path explícito.
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("save_model")
        self.assertIn("save_model_as", str(cm.exception))

    def test_save_model_roundtrip_after_save_as(self):
        with tempfile.NamedTemporaryFile(suffix=".skp", delete=False) as f:
            skp = f.name
        try:
            # v1.6: sobrescribir un archivo existente es explícito.
            res = self.bridge.call("save_model_as", {"path": skp, "overwrite": True})
            self.assertTrue(res["saved"])
            res2 = self.bridge.call("save_model")
            self.assertTrue(res2["saved"])
            self.assertEqual(res2["path"], skp)
        finally:
            os.unlink(skp)

    def test_regression_unsaved_detection_covers_untitled(self):
        # Regresión directa del bug: documento MODIFICADO y SIN ruta.
        # v1.5.0 computaba unsaved=false y cerraba perdiendo el trabajo.
        self._make_dirty()
        with self.assertRaises(BridgeError):
            self.bridge.call("new_model")


# ======================================================================
# 2. Validación de booleanas antes de borrar originales (TCP)
# ======================================================================

class TestBooleanValidation(unittest.TestCase):
    """Operaciones booleanas: validar antes de borrar operandos."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9912)
        cls.bridge = SketchupBridge(port=9912, timeout=60.0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        try:
            self.bridge.call("new_model", {"discard_changes": True})
        except BridgeError:
            pass

    def solid_box(self, name, x0, y0, z0, x1, y1, z1):
        group = self.bridge.call("add_group", {"name": name})
        parent = {"type": "group", "id": group["id"]}
        faces = [
            [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
            [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)],
            [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)],
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
        ]
        for pts in faces:
            self.bridge.call("draw_face", {
                "parent": parent, "points": [list(p) for p in pts],
            })
        return group

    def test_subtract_valid_erases_originals_by_default(self):
        a = self.solid_box("A", 0, 0, 0, 48, 48, 48)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["validated"], res.get("validation_errors"))
        self.assertEqual(res["validation_errors"], [])
        self.assertTrue(res["originals_erased"])
        self.assertFalse(res["originals_preserved"])
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 1)  # solo el resultado

    def test_union_tangent_edge_refused_and_operands_preserved(self):
        # Dos cajas que se tocan SOLO por una arista: el resultado no es
        # manifold (la arista compartida une 4 caras). v1.5.0 borraba los
        # originales igualmente; v1.5.1 revierte TODO y conserva el modelo.
        before = self.bridge.call("get_context")["entities_count"]
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 24, 24, 0, 48, 48, 24)  # arista x=24,y=24
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("boolean_union", {
                "entity_a": a["id"], "entity_b": b["id"],
            })
        self.assertIn("validación", str(cm.exception))
        self.assertIn("manifold", str(cm.exception))
        # Ambos operandos siguen existiendo y el modelo no cambió.
        self.bridge.call("get_entity_info", {"entity_id": a["id"]})
        self.bridge.call("get_entity_info", {"entity_id": b["id"]})
        after = self.bridge.call("get_context")["entities_count"]
        self.assertEqual(before, 0)
        self.assertEqual(after, 2)  # A y B intactos; sin grupo residual

    def test_union_tangent_strict_false_keeps_result_and_originals(self):
        a = self.solid_box("A", 0, 0, 0, 24, 24, 24)
        b = self.solid_box("B", 24, 24, 0, 48, 48, 24)
        res = self.bridge.call("boolean_union", {
            "entity_a": a["id"], "entity_b": b["id"],
            "strict_validation": False,
        })
        self.assertFalse(res["validated"])
        self.assertTrue(any("manifold" in e
                            for e in res["validation_errors"]))
        self.assertFalse(res["originals_erased"])
        self.assertTrue(res["originals_preserved"])
        self.assertEqual(res["result"]["type"], "group")
        # El resultado existe Y los originales siguen en el modelo.
        self.bridge.call("get_entity_info", {"entity_id": a["id"]})
        self.bridge.call("get_entity_info", {"entity_id": b["id"]})
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 3)  # A + B + resultado

    def test_keep_originals_still_reported_as_preserved(self):
        a = self.solid_box("A", 0, 0, 0, 48, 48, 48)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"], "keep_originals": True,
        })
        self.assertTrue(res["validated"])
        self.assertTrue(res["originals_preserved"])
        self.assertFalse(res["originals_erased"])

    def test_intersect_disjoint_empty_preserves_everything(self):
        a = self.solid_box("A", 0, 0, 0, 12, 12, 12)
        b = self.solid_box("B", 60, 60, 60, 72, 72, 72)
        res = self.bridge.call("boolean_intersect", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["empty"])
        self.assertTrue(res["originals_preserved"])
        self.bridge.call("get_entity_info", {"entity_id": a["id"]})
        self.bridge.call("get_entity_info", {"entity_id": b["id"]})


# ======================================================================
# 3. Hardening del servidor HTTP (límites, timeouts, Host)
# ======================================================================

class TestHttpHardening(unittest.TestCase):
    """Límites del servidor HTTP con valores reducidos para el test:
    read_timeout=1.0 s y max_clients=2."""

    tcp_port = 9913
    http_port = 9914
    token = "token-v151"

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(cls.tcp_port, cls.http_port, cls.token,
                              read_timeout=1.0, max_clients=2)
        cls.bridge = SketchupBridge(port=cls.http_port, timeout=30.0,
                                    transport="http", token=cls.token)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        # Las conexiones keep-alive inactivas mueren por el read_timeout;
        # dar margen para que cada prueba empiece con los slots libres.
        time.sleep(1.2)

    # -- helpers de socket crudo ---------------------------------------

    def _get(self, host_header: str | None, path: str = "/health",
             timeout: float = 5.0) -> tuple[int | None, bytes]:
        """GET crudo; devuelve (código, cuerpo) o (None, b'') si el
        servidor cierra la conexión sin responder."""
        sock = socket.create_connection(("127.0.0.1", self.http_port),
                                        timeout=timeout)
        try:
            req = f"GET {path} HTTP/1.1\r\n"
            if host_header is not None:
                req += f"Host: {host_header}\r\n"
            req += "Connection: close\r\n\r\n"
            sock.sendall(req.encode())
            data = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
            if not data:
                return None, b""
            code = int(data.split(b" ")[1])
            return code, data
        finally:
            sock.close()

    # -- sanity ---------------------------------------------------------

    def test_health_ok_with_local_host(self):
        code, _ = self._get("127.0.0.1")
        self.assertEqual(code, 200)

    def test_command_roundtrip_still_works(self):
        res = self.bridge.call("ping")
        self.assertTrue(res["pong"])

    def test_status_reports_limits(self):
        status = self.bridge.call("get_server_status")
        limits = status["http"]["limits"]
        self.assertEqual(limits["max_clients"], 2)
        self.assertAlmostEqual(limits["read_timeout"], 1.0)
        self.assertTrue(limits["validate_host"])

    # -- validación de Host (anti DNS rebinding) -----------------------

    def test_missing_host_rejected_403(self):
        code, body = self._get(None)
        self.assertEqual(code, 403)
        self.assertIn(b"Host", body)

    def test_foreign_host_rejected_403(self):
        code, body = self._get("evil.example.com")
        self.assertEqual(code, 403)
        self.assertIn(b"Host no permitido", body)

    def test_health_also_requires_local_host(self):
        # La protección cubre TODAS las rutas, incluida /health.
        code, _ = self._get("attacker.rebinding.site")
        self.assertEqual(code, 403)

    # -- framing no soportado ------------------------------------------

    def test_transfer_encoding_rejected_400(self):
        sock = socket.create_connection(("127.0.0.1", self.http_port),
                                        timeout=5)
        try:
            sock.sendall(b"POST /command HTTP/1.1\r\n"
                         b"Host: 127.0.0.1\r\n"
                         b"Transfer-Encoding: chunked\r\n"
                         b"\r\n")
            data = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
            self.assertIn(b"400", data.split(b"\r\n")[0])
            self.assertIn(b"Transfer-Encoding", data)
        finally:
            sock.close()

    # -- slowloris / timeouts ------------------------------------------

    def test_slow_reader_connection_closed_after_timeout(self):
        # Abre una conexión y envía media línea: el servidor debe cerrarla
        # al agotar el read_timeout (1 s aquí; 15 s por defecto).
        sock = socket.create_connection(("127.0.0.1", self.http_port),
                                        timeout=5)
        try:
            sock.sendall(b"GET /health HTTP/1.1")  # sin fin de línea
            sock.settimeout(5)
            t0 = time.time()
            data = sock.recv(4096)  # EOF cuando el servidor corta
            elapsed = time.time() - t0
            self.assertEqual(data, b"")
            self.assertLess(elapsed, 4.0)
        finally:
            sock.close()

    def test_too_many_headers_connection_closed(self):
        sock = socket.create_connection(("127.0.0.1", self.http_port),
                                        timeout=5)
        try:
            req = b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            for i in range(100):  # el techo es HTTP_MAX_HEADERS = 64
                req += f"X-Basura-{i}: 1\r\n".encode()
            req += b"\r\n"
            sock.sendall(req)
            data = b""
            try:
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            except (ConnectionResetError, OSError):
                pass  # cierre abrupto: también es rechazo válido
            self.assertEqual(data, b"")  # sin respuesta: conexión cerrada
        finally:
            sock.close()

    def test_max_clients_rejects_excess_connection(self):
        # Con max_clients=2: A y B ocupan los slots (keep-alive abiertas);
        # la tercera conexión se cierra de inmediato, sin respuesta.
        conns = []
        try:
            for _ in range(2):
                s = socket.create_connection(("127.0.0.1", self.http_port),
                                             timeout=5)
                conns.append(s)
                s.sendall(b"GET /health HTTP/1.1\r\n"
                          b"Host: 127.0.0.1\r\n\r\n")
                s.settimeout(5)
                first = s.recv(4096)
                self.assertTrue(first.startswith(b"HTTP/1.1 200"))
            extra = socket.create_connection(("127.0.0.1", self.http_port),
                                             timeout=5)
            conns.append(extra)
            extra.sendall(b"GET /health HTTP/1.1\r\n"
                          b"Host: 127.0.0.1\r\n\r\n")
            extra.settimeout(5)
            data = b""
            try:
                data = extra.recv(4096)
            except (ConnectionResetError, OSError):
                pass  # RST también es un cierre válido
            self.assertEqual(data, b"")  # rechazada sin respuesta
        finally:
            for s in conns:
                try:
                    s.close()
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()
