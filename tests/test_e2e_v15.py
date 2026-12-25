"""test_e2e_v15.py — Tests E2E de las novedades v1.5 contra el mock de
SketchUp:

1. Cancelación cooperativa por TCP: {"cancel": id} a mitad de un batch →
   ok=false, cancelled=true y el modelo revierte entero (atomicidad).
2. Endpoint POST /cancel del transporte HTTP: auth por token, validación
   del cuerpo y cancelación real de un batch en curso vía
   bridge.cancel_inflight().
3. Transporte HTTPS/TLS real para la LAN: certificado autofirmado, health,
   comandos, verificación estricta con cafile y rechazo de HTTP plano.
4. Panel de estado: comando show_status_panel (abrir/cerrar) sin errores.
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")

sys.path.insert(0, SERVER_DIR)

from sketchup_mcp_server.bridge import BridgeError, SketchupBridge  # noqa: E402

TOKEN = "token-v15-de-prueba"


import sec_helper


def start_mock(port: int, http_port: int | None = None, token: str | None = None,
               cert: str | None = None, key: str | None = None) -> subprocess.Popen:
    sec_dir = sec_helper.prepare_security_env('v15')
    argv = [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)]
    if http_port and token:
        argv += [str(http_port), token]
        if cert and key:
            argv += [cert, key]
    argv += ['--http-client', 'default']
    proc = subprocess.Popen(
        argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    # El puerto TCP abre un instante antes que el HTTP/TLS: hay que reintentar
    # CON pausas. El bucle antiguo giraba 50 veces sin dormir cuando el TCP
    # ya respondía pero el HTTP aún no (carrera), y agotaba el contador en
    # milisegundos («no abrió el puerto a tiempo» intermitente en CI).
    for _ in range(150):
        ready = False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                if http_port:
                    # El servidor HTTP (TLS o no) debe aceptar conexiones TCP.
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
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if proc.stdout:
        proc.stdout.close()


def batch_steps(n: int) -> list[dict]:
    """n pasos de draw_face (4 vértices) — batch atómico largo."""
    return [
        {"command": "draw_face",
         "args": {"points": [[0.0, 0.0, 0.0], [12.0, 0.0, 0.0],
                             [12.0, 12.0, 0.0], [0.0, 12.0, 0.0]]}}
        for _ in range(n)
    ]


def read_json_line(sock: socket.socket, timeout: float = 30.0) -> dict:
    sock.settimeout(timeout)
    buf = bytearray()
    while True:
        byte = sock.recv(1)
        if not byte:
            raise ConnectionError("El servidor cerró la conexión.")
        if byte == b"\n":
            if buf:
                return json.loads(buf.decode("utf-8"))
            continue
        buf += byte


class TestCancelTCP(unittest.TestCase):
    """Cancelación cooperativa sobre el transporte TCP."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9901)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def _open(self):
        """Socket crudo con handshake v2; devuelve (sock, clave de sesión)."""
        sock = socket.create_connection(("127.0.0.1", 9901), timeout=10)
        key = sec_helper.handshake(
            sock, os.environ["SKETCHUP_MCP_CLIENT_ID"],
            os.environ["SKETCHUP_MCP_SECRET"])
        return sock, key

    def test_cancel_batch_midflight_reverts_model(self):
        sock, key = self._open()
        seq = 0

        def next_seq():
            nonlocal seq
            seq += 1
            return seq
        try:
            request = sec_helper.command_line(
                key, next_seq(), 41, "batch",
                {"commands": batch_steps(30000)}, progress=True)
            sock.sendall(request)
            # Esperar la primera notificación de progreso y cancelar: así el
            # batch está garantizado en vuelo (3000 pasos ≫ quantum del
            # planificador de Ruby, el hilo lector siempre se programa a
            # mitad de ejecución). v1.6: la cancelación va FIRMADA.
            response = None
            deadline = time.time() + 60
            while time.time() < deadline:
                data = read_json_line(sock)
                if "progress" in data and "id" not in data:
                    sock.sendall(sec_helper.cancel_line(key, next_seq(), 41))
                    continue
                response = data
                break
            self.assertIsNotNone(response, "No llegó respuesta del batch")
            self.assertFalse(response.get("ok"))
            self.assertTrue(response.get("cancelled"),
                            f"El batch no se canceló: {response}")
            self.assertIn("cancelada", response.get("error", ""))
        finally:
            sock.close()
        # El modelo revierte ENTERO: el batch era atómico.
        bridge = SketchupBridge(port=9901, heartbeat_interval=0)
        ctx = bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0,
                         "El batch cancelado dejó geometría sin revertir")

    def test_cancel_before_dispatch(self):
        sock, key = self._open()
        try:
            # La cancelación firmada llega ANTES de encolar el comando: el
            # lector la procesa primero y dispatch lo detecta al sacarlo.
            sock.sendall(sec_helper.cancel_line(key, 1, 77))
            sock.sendall(sec_helper.command_line(key, 2, 77, "ping", {}))
            response = read_json_line(sock)
            while "id" not in response or response.get("id") != 77:
                response = read_json_line(sock)
            self.assertFalse(response.get("ok"))
            self.assertTrue(response.get("cancelled"))
            self.assertIn("antes de ejecutarse", response.get("error", ""))
        finally:
            sock.close()

    def test_ping_still_works_after_cancel(self):
        bridge = SketchupBridge(port=9901, heartbeat_interval=0)
        bridge.call("ping")
        self.assertTrue(bridge.is_connected())


class TestCancelHTTP(unittest.TestCase):
    """Endpoint POST /cancel del servidor HTTP (LAN)."""

    @classmethod
    def setUpClass(cls):
        cls.http_port = 9902
        cls.proc = start_mock(9903, http_port=cls.http_port, token=TOKEN)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def _post(self, path: str, body: dict | None = None,
              token: str | None = TOKEN) -> http.client.HTTPResponse:
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        conn.request("POST", path, body=json.dumps(body or {}), headers=headers)
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp, payload

    def test_cancel_requires_token(self):
        resp, payload = self._post("/cancel", {"id": 1}, token=None)
        self.assertEqual(resp.status, 401)
        self.assertFalse(payload["ok"])

    def test_cancel_rejects_wrong_token(self):
        resp, payload = self._post("/cancel", {"id": 1}, token="token-erroneo")
        self.assertEqual(resp.status, 401)

    def test_cancel_requires_id(self):
        resp, payload = self._post("/cancel", {})
        self.assertEqual(resp.status, 400)
        self.assertIn("id", payload["error"])

    def test_cancel_unknown_id_is_harmless(self):
        resp, payload = self._post("/cancel", {"id": 123456})
        self.assertEqual(resp.status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["cancel_requested"], 123456)

    def test_bridge_cancel_inflight_over_http(self):
        bridge = SketchupBridge(
            port=self.http_port, transport="http", token=TOKEN,
            heartbeat_interval=0,
        )
        errors: list[Exception] = []
        cancelled = threading.Event()

        def run_batch():
            def on_progress(_info):
                # Cancelar en la PRIMERA notificación: el batch está
                # garantizado en vuelo (paso 1 de 3000).
                if not cancelled.is_set():
                    cancelled.set()
                    bridge.cancel_inflight()
            try:
                bridge.call("batch", {"commands": batch_steps(30000)},
                            on_progress=on_progress)
            except BridgeError as exc:
                errors.append(exc)

        worker = threading.Thread(target=run_batch)
        worker.start()
        worker.join(timeout=60)
        self.assertFalse(worker.is_alive())
        self.assertTrue(cancelled.is_set(),
                        "No llegó ninguna notificación de progreso")
        self.assertEqual(len(errors), 1, f"Esperaba exactamente un error: {errors}")
        self.assertIn("cancelada", str(errors[0]))
        # Reversión atómica: ninguna cara superviviente.
        ctx = bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0)


class TestTLSTransport(unittest.TestCase):
    """Transporte HTTPS/TLS real para la LAN (v1.5)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="skmcp-tls-")
        cls.cert = os.path.join(cls.tmp, "cert.pem")
        cls.key = os.path.join(cls.tmp, "key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048",
             "-keyout", cls.key, "-out", cls.cert, "-days", "30", "-nodes",
             "-subj", "/CN=SketchUp MCP test",
             "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"],
            check=True, capture_output=True,
        )
        cls.http_port = 9904
        cls.proc = start_mock(9905, http_port=cls.http_port, token=TOKEN,
                              cert=cls.cert, key=cls.key)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_health_over_https_reports_tls(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection("127.0.0.1", self.http_port,
                                           timeout=10, context=ctx)
        conn.request("GET", "/health")
        resp = conn.getresponse()
        payload = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["tls"], "/health debe informar tls=true")

    def test_bridge_https_command_roundtrip(self):
        bridge = SketchupBridge(
            port=self.http_port, transport="http", token=TOKEN,
            heartbeat_interval=0, use_tls=True,
        )
        ctx = bridge.call("get_context")
        self.assertIsInstance(ctx["entities_count"], int)
        # Un comando de modelado completo por HTTPS.
        res = bridge.call("add_box", {
            "origin": [0, 0, 0], "width": 10, "depth": 10, "height": 5,
        })
        self.assertEqual(res["type"], "face")

    def test_bridge_https_strict_cafile(self):
        bridge = SketchupBridge(
            port=self.http_port, transport="http", token=TOKEN,
            heartbeat_interval=0, use_tls=True, cafile=self.cert,
        )
        # Con el certificado como CA de confianza, la verificación estricta
        # (hostname incluido, SAN IP:127.0.0.1) debe pasar.
        self.assertLess(bridge.ping(), 5.0)

    def test_bridge_https_rejects_wrong_token(self):
        bridge = SketchupBridge(
            port=self.http_port, transport="http", token="token-equivocado",
            heartbeat_interval=0, use_tls=True,
        )
        with self.assertRaises(BridgeError) as cm:
            bridge.call("ping")
        self.assertIn("401", str(cm.exception))

    def test_plain_http_rejected_by_tls_server(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=5)
        with self.assertRaises((ConnectionError, OSError)):
            conn.request("GET", "/health")
            conn.getresponse().read()
        conn.close()


class TestStatusPanel(unittest.TestCase):
    """Comando show_status_panel (panel HtmlDialog) sobre el mock."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9906)

    @classmethod
    def tearDownClass(cls):
        stop_mock(cls.proc)

    def test_show_and_hide_panel(self):
        bridge = SketchupBridge(port=9906, heartbeat_interval=0)
        res = bridge.call("show_status_panel", {})
        self.assertTrue(res["shown"])
        self.assertIn("Panel de estado", res.get("note", ""))
        # Cerrarlo no debe fallar (detiene el timer de refresco).
        res = bridge.call("show_status_panel", {"open": False})
        self.assertFalse(res["shown"])
        # Y se puede reabrir.
        res = bridge.call("show_status_panel", {})
        self.assertTrue(res["shown"])
        bridge.call("show_status_panel", {"open": False})

    def test_server_status_reports_new_fields(self):
        bridge = SketchupBridge(port=9906, heartbeat_interval=0)
        status = bridge.call("get_server_status")
        tcp = status.get("tcp", status)
        self.assertIn("uptime", tcp)
        self.assertIn("current_command", tcp)


if __name__ == "__main__":
    unittest.main()
