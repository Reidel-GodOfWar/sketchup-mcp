"""test_e2e_v14.py — Tests E2E de las novedades v1.4 contra el mock de
SketchUp: notificaciones de progreso en batch (TCP y HTTP), transporte HTTP
con token, comandos multi-modelo y fusión de caras coplanarias del motor
booleano (que también valida las aceleraciones por bounding boxes).
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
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
               token: str | None = None) -> subprocess.Popen:
    sec_dir = sec_helper.prepare_security_env('v14')
    argv = [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(port)]
    if http_port and token:
        argv += [str(http_port), token]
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


class TestBatchProgressTCP(unittest.TestCase):
    """Notificaciones de progreso del batch por el protocolo TCP."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9895)
        cls.bridge = SketchupBridge(port=9895, timeout=30.0,
                                    heartbeat_interval=0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

    def test_progress_notifications_ordered(self):
        events = []
        commands = [
            {"command": "add_box", "args": {"origin": [0, 0, 0],
                                            "width": 10, "depth": 10, "height": 10}},
            {"command": "add_box", "args": {"origin": [20, 0, 0],
                                            "width": 10, "depth": 10, "height": 10}},
            {"command": "add_box", "args": {"origin": [40, 0, 0],
                                            "width": 10, "depth": 10, "height": 10}},
            {"command": "add_box", "args": {"origin": [60, 0, 0],
                                            "width": 10, "depth": 10, "height": 10}},
        ]
        result = self.bridge.call("batch", {"commands": commands},
                                  on_progress=events.append)
        self.assertEqual(result["executed"], 4)
        self.assertEqual(len(events), 4)
        self.assertEqual([e["step"] for e in events], [1, 2, 3, 4])
        self.assertTrue(all(e["total"] == 4 for e in events))
        self.assertEqual([e["command"] for e in events],
                         ["add_box"] * 4)
        self.assertAlmostEqual(events[-1]["percent"], 75.0)

    def test_without_callback_no_progress_requested(self):
        # Sin callback no se pide progreso al plugin y el batch funciona igual.
        result = self.bridge.call("batch", {"commands": [
            {"command": "add_box", "args": {"origin": [0, 0, 0],
                                            "width": 5, "depth": 5, "height": 5}},
        ]})
        self.assertEqual(result["executed"], 1)


class TestHTTPTransport(unittest.TestCase):
    """Transporte HTTP con token: /health, /command, auth y progreso."""

    http_port = 9896
    tcp_port = 9897
    token = "token-de-prueba-v14"

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(cls.tcp_port, cls.http_port, cls.token)
        cls.bridge = SketchupBridge(port=cls.http_port, transport="http",
                                    token=cls.token, timeout=30.0,
                                    heartbeat_interval=0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

    def test_health_endpoint_no_auth(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=5)
        conn.request("GET", "/health")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["plugin"], "SketchUp MCP")

    def test_command_roundtrip(self):
        versions = self.bridge.call("get_versions")
        self.assertEqual(versions["plugin"], sec_helper.PLUGIN_VERSION)
        box = self.bridge.call("add_box", {"origin": [0, 0, 0], "width": 12,
                                           "depth": 12, "height": 12})
        self.assertEqual(box["type"], "face")

    def test_command_error_propagates(self):
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("comando_inexistente")
        self.assertIn("Comando desconocido", str(cm.exception))

    def test_unauthorized_without_token(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=5)
        conn.request("POST", "/command",
                     body=json.dumps({"command": "ping"}),
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 401)
        self.assertFalse(body["ok"])

    def test_wrong_token_rejected(self):
        bad = SketchupBridge(port=self.http_port, transport="http",
                             token="token-equivocado", timeout=5.0,
                             heartbeat_interval=0)
        with self.assertRaises(BridgeError) as cm:
            bad.call("ping")
        self.assertIn("Token", str(cm.exception))
        bad.close()

    def test_unknown_path_404(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.http_port, timeout=5)
        conn.request("GET", "/otra-cosa")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        self.assertEqual(resp.status, 404)

    def test_progress_over_http(self):
        events = []
        result = self.bridge.call(
            "batch",
            {"commands": [
                {"command": "add_box", "args": {"origin": [0, 0, 0],
                                                "width": 6, "depth": 6, "height": 6}},
                {"command": "add_box", "args": {"origin": [12, 0, 0],
                                                "width": 6, "depth": 6, "height": 6}},
                {"command": "add_box", "args": {"origin": [24, 0, 0],
                                                "width": 6, "depth": 6, "height": 6}},
            ]},
            on_progress=events.append,
        )
        self.assertEqual(result["executed"], 3)
        self.assertEqual([e["step"] for e in events], [1, 2, 3])

    def test_ping_latency(self):
        self.assertGreater(self.bridge.ping(), 0.0)

    def test_get_server_status_http_running(self):
        status = self.bridge.call("get_server_status")
        self.assertTrue(status["tcp"]["running"])
        self.assertTrue(status["http"]["running"])
        self.assertTrue(status["http_token_set"])
        self.assertEqual(status["versions"]["plugin"], sec_helper.PLUGIN_VERSION)


class TestMultiModel(unittest.TestCase):
    """list_models / activate_model / close_model sobre el mock."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9898)
        cls.bridge = SketchupBridge(port=9898, timeout=30.0,
                                    heartbeat_interval=0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

    def test_list_models(self):
        info = self.bridge.call("list_models")
        self.assertEqual(len(info["models"]), 1)
        model = info["models"][0]
        self.assertTrue(model["active"])
        self.assertEqual(info["active_index"], 0)
        self.assertTrue(info["multi_document"])
        self.assertIn("title", model)
        self.assertIn("modified", model)

    def test_activate_active_model_is_noop(self):
        res = self.bridge.call("activate_model", {"index": 0})
        self.assertTrue(res["activated"])
        self.assertTrue(res["already_active"])

    def test_activate_invalid_index(self):
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("activate_model", {"index": 7})
        self.assertIn("fuera de rango", str(cm.exception))

    def test_activate_requires_args(self):
        with self.assertRaises(BridgeError):
            self.bridge.call("activate_model", {})

    def test_close_active_model(self):
        # Modelo recién creado (sin cambios): cerrar deja uno nuevo vacío.
        res = self.bridge.call("close_model", {})
        self.assertTrue(res["closed"])
        self.assertTrue(res["was_active"])
        ctx = self.bridge.call("get_context")
        self.assertEqual(ctx["entities_count"], 0)

    def test_close_modified_requires_force(self):
        self.bridge.call("add_box", {"origin": [0, 0, 0], "width": 5,
                                     "depth": 5, "height": 5})
        with self.assertRaises(BridgeError) as cm:
            self.bridge.call("close_model", {})
        self.assertIn("cambios sin guardar", str(cm.exception))
        res = self.bridge.call("close_model", {"force": True})
        self.assertTrue(res["closed"])


class TestHeartbeat(unittest.TestCase):
    """Heartbeat del bridge: ping automático entre comandos."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9900)
        cls.bridge = SketchupBridge(port=9900, timeout=10.0,
                                    heartbeat_interval=0.5)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def test_heartbeat_keeps_connection_fresh(self):
        self.bridge.connect()
        time.sleep(1.6)  # al menos 2 latidos
        st = self.bridge.status()
        self.assertEqual(st["heartbeat_interval"], 0.5)
        self.assertEqual(st["dropouts_detected"], 0)
        self.assertIsNotNone(st["last_pong"])
        self.assertLess(st["last_pong_seconds_ago"], 1.2)
        self.assertTrue(st["connected"])
        # Los comandos siguen funcionando con el heartbeat activo.
        result = self.bridge.call("ping", timeout=5.0)
        self.assertTrue(result["pong"])

    def test_heartbeat_disabled_by_zero(self):
        b = SketchupBridge(port=9900, heartbeat_interval=0)
        b.connect()
        time.sleep(0.3)
        self.assertIsNone(b.status()["last_pong"])
        b.close()


class TestBooleanMerge(unittest.TestCase):
    """Fusión de caras coplanarias del resultado (v1.4)."""

    @classmethod
    def setUpClass(cls):
        cls.proc = start_mock(9899)
        cls.bridge = SketchupBridge(port=9899, timeout=120.0,
                                    heartbeat_interval=0)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.close()
        stop_mock(cls.proc)

    def setUp(self):
        self.bridge.call("new_model", {"discard_changes": True})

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

    def test_subtract_merge_on_by_default(self):
        # Placa atravesada por un prisma: la cara superior queda troceada
        # por las líneas de corte y la fusión la deja en UNA cara con agujero.
        a = self.solid_box("Placa", 0, 0, 0, 48, 48, 4)
        b = self.solid_box("Herram", 12, 12, -10, 36, 36, 10)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 48 * 48 * 4 - 24 * 24 * 4,
                               places=3)
        self.assertGreater(res["faces_merged"], 0)
        self.assertFalse(res["merge_reverted"])

    def test_subtract_merge_disabled(self):
        a = self.solid_box("Placa", 0, 0, 0, 48, 48, 4)
        b = self.solid_box("Herram", 12, 12, -10, 36, 36, 10)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
            "merge_faces": False,
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 48 * 48 * 4 - 24 * 24 * 4,
                               places=3)
        self.assertEqual(res["faces_merged"], 0)
        self.assertGreater(res["faces"], 12)  # sin fusión quedan los gajos

    def test_merge_preserves_volume_and_reduces_faces(self):
        a = self.solid_box("Placa", 0, 0, 0, 48, 48, 4)
        b = self.solid_box("Herram", 12, 12, -10, 36, 36, 10)
        merged = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        a = self.solid_box("Placa", 0, 0, 0, 48, 48, 4)
        b = self.solid_box("Herram", 12, 12, -10, 36, 36, 10)
        unmerged = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"], "merge_faces": False,
        })
        self.assertAlmostEqual(merged["volume"], unmerged["volume"], places=6)
        self.assertLess(merged["faces"], unmerged["faces"])

    def test_inner_cavity_no_merge_needed(self):
        # Caja dentro de caja (no se cruzan): nada que fusionar, pero el
        # resultado sigue siendo correcto y manifold.
        a = self.solid_box("A", 0, 0, 0, 48, 48, 48)
        b = self.solid_box("B", 12, 12, 12, 36, 36, 36)
        res = self.bridge.call("boolean_subtract", {
            "entity_a": a["id"], "entity_b": b["id"],
        })
        self.assertTrue(res["manifold"], res.get("warnings"))
        self.assertAlmostEqual(res["volume"], 48**3 - 24**3, places=3)
        self.assertEqual(res["faces_merged"], 0)
        self.assertEqual(res["faces"], 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
