"""test_e2e_v17.py — E2E del motor de mediciones (v1.7.0).

Ciclo MCP completo (stdio JSON-RPC como cualquier cliente IA) de las
nueve herramientas de medición: measure_entity, measure_selection,
measure_geometry, get_model_measurements, validate_measurements,
classify_entity, set_entity_metadata, get_entity_metadata y
find_unclassified_entities.

Corpus del ROADMAP §11.5 ejecutado a través del protocolo: cubo 1x1x1 m
construido con draw_face dentro de un grupo (cáscara cerrada → volumen
certificado 1 m³), pavimento 5x4 m (20 m²), contrato de medición con
identificadores/procedencia, paginación, clasificación con sugerencias
que nunca se autoaplican, validación y rechazo de unidades inválidas.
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
MOCK_PORT = 9907
PYTHON = sys.executable

# 1 m en pulgadas (unidad interna de SketchUp)
M = 1000.0 / 25.4

# Cubo 1x1x1 m: 6 caras orientadas hacia fuera (cáscara cerrada),
# mismas quads que el test de Ruby puro (test_measurements.rb).
CUBE_FACES = [
    [[0, 0, 0], [0, M, 0], [M, M, 0], [M, 0, 0]],            # fondo -z
    [[0, 0, M], [M, 0, M], [M, M, M], [0, M, M]],             # tapa +z
    [[0, 0, 0], [M, 0, 0], [M, 0, M], [0, 0, M]],             # y=0
    [[M, M, 0], [0, M, 0], [0, M, M], [M, M, M]],             # y=1
    [[0, 0, 0], [0, 0, M], [0, M, M], [0, M, 0]],             # x=0
    [[M, 0, 0], [M, M, 0], [M, M, M], [M, 0, M]],             # x=1
]


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"El puerto {port} no se abrió a tiempo.")


class TestMeasurementsE2E(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 700
    group_ref = None
    floor_ref = None

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env("v17")
        cls.proc_mock = subprocess.Popen(
            [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"), str(MOCK_PORT)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        wait_port(MOCK_PORT)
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
            "clientInfo": {"name": "test-v17", "version": "1.7.0"},
        })
        assert "result" in result, result
        cls._rpc("notifications/initialized")

        # El resto de setUpClass puede fallar: no dejar huérfanos (un mock
        # vivo con puerto tomado rompería la siguiente ejecución con
        # bad_mac, porque el puerto lo tendría un almacén antiguo).
        try:
            cls._build_model()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def _build_model(cls):
        # Modelo: grupo-cubo cerrado (1 m³) + pavimento 5x4 m (20 m²)
        steps = [{"command": "add_group", "args": {"name": "Cubo"}}]
        for pts in CUBE_FACES:
            steps.append({
                "command": "draw_face",
                "args": {"points": pts, "parent": {"$ref": 0}},
            })
        batch = cls._payload(cls._tool("run_batch", {"commands": steps}))
        assert len(batch["results"]) == 7, batch
        cls.group_ref = batch["results"][0]["result"]

        floor = cls._payload(cls._tool(
            "draw_rectangle",
            {"origin": [10 * M, 0, 0], "width": 5 * M, "height": 4 * M}))
        cls.floor_ref = floor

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

    @classmethod
    def _tool(cls, name, arguments=None):
        return cls._rpc("tools/call", {"name": name,
                                       "arguments": arguments or {}})

    @staticmethod
    def _payload(result):
        assert "result" in result, result
        assert not result["result"].get("isError"), result
        return json.loads(result["result"]["content"][0]["text"])

    def _error_payload(self, result):
        assert "result" in result, result
        assert result["result"].get("isError"), result
        return result["result"]["content"][0]["text"]

    # ------------------------------------------------------------------

    def test_01_cube_group_volume_certified_1m3(self):
        """Cubo 1x1x1 m dentro de un grupo → volumen certificado 1 m³ con
        el contrato completo (método, confianza, unidades, persistent_id)."""
        data = self._payload(self._tool(
            "measure_entity", {"entity_id": self.group_ref, "unit": "m"}))
        vol = next(m for m in data["metrics"] if m["metric"] == "volume")
        self.assertAlmostEqual(vol["value"], 1.0, delta=1e-4)
        self.assertEqual(vol["unit"], "m3")
        self.assertEqual(vol["method"], "divergence_closed_shell")
        self.assertEqual(vol["status"], "measured")
        self.assertEqual(vol["confidence"], "verified")
        self.assertIsNone(vol["rule_id"])
        self.assertEqual(vol["warnings"], [])
        self.assertAlmostEqual(vol["value_internal"], M ** 3, delta=1e-6)
        self.assertTrue(data["closed_shell"])
        width = next(m for m in data["metrics"] if m["metric"] == "bbox_width")
        self.assertAlmostEqual(width["value"], 1.0, delta=1e-4)
        self.assertTrue(data["entity"]["persistent_id"])
        self.assertEqual(data["entity"]["type"], "group")

    def test_02_floor_area_20m2(self):
        """Pavimento 5x4 m: área neta 20 m² y perímetro 18 m."""
        data = self._payload(self._tool(
            "measure_entity", {"entity_id": self.floor_ref, "unit": "m"}))
        net = next(m for m in data["metrics"] if m["metric"] == "area_net")
        self.assertAlmostEqual(net["value"], 20.0, delta=1e-4)
        gross = next(m for m in data["metrics"] if m["metric"] == "area_gross")
        self.assertAlmostEqual(gross["value"], 20.0, delta=1e-4)
        per = next(m for m in data["metrics"] if m["metric"] == "perimeter")
        self.assertAlmostEqual(per["value"], 18.0, delta=1e-4)
        self.assertEqual(net["unit"], "m2")

    def test_03_model_measurements_totals(self):
        """Hoja del modelo: 26 m² de caras, 1 m³ certificado, bbox 5x4x1 m,
        desglose por material frontal/trasero y capa."""
        data = self._payload(self._tool(
            "get_model_measurements", {"unit": "m"}))
        self.assertAlmostEqual(data["totals"]["face_area_net"], 26.0, delta=1e-3)
        self.assertAlmostEqual(data["totals"]["volume_certified"], 1.0, delta=1e-3)
        # bbox del MODELO: cubo en 0..1 m + pavimento en x=10..15 m
        self.assertAlmostEqual(data["dimensions"]["width"], 15.0, delta=1e-3)
        self.assertAlmostEqual(data["dimensions"]["depth"], 4.0, delta=1e-3)
        self.assertAlmostEqual(data["dimensions"]["height"], 1.0, delta=1e-3)
        self.assertAlmostEqual(data["elevations"]["min_z"], 0.0, delta=1e-3)
        self.assertAlmostEqual(data["elevations"]["max_z"], 1.0, delta=1e-3)
        front = next(r for r in data["by_material"]
                     if r["side_material"] == "front:none")
        self.assertAlmostEqual(front["area"], 26.0, delta=1e-3)
        self.assertEqual(data["provenance"]["area_unit"], "m2")
        self.assertEqual(data["counts"]["face"], 7)
        self.assertEqual(data["counts"]["group"], 1)
        self.assertEqual(data["duplicate_geometry_sets"], 0)

    def test_04_measure_geometry_pagination(self):
        """Extracción detallada con filtros + paginación por cursor."""
        all_faces = self._payload(self._tool(
            "measure_geometry", {"unit": "m", "type": "face"}))
        self.assertEqual(all_faces["total"], 7)
        page1 = self._payload(self._tool(
            "measure_geometry", {"unit": "m", "type": "face", "limit": 3}))
        self.assertEqual(len(page1["records"]), 3)
        self.assertTrue(page1["truncated"])
        self.assertIsNotNone(page1["next_cursor"])
        page2 = self._payload(self._tool(
            "measure_geometry", {"unit": "m", "type": "face", "limit": 3,
                                 "after": page1["next_cursor"]}))
        self.assertEqual(len(page2["records"]), 3)
        ids1 = {r["entity"]["id"] for r in page1["records"]}
        ids2 = {r["entity"]["id"] for r in page2["records"]}
        self.assertFalse(ids1 & ids2, "las páginas no se solapan")
        # Vértices solo bajo petición explícita (extracción compacta §7.1)
        self.assertNotIn("vertices", page2["records"][0])
        with_verts = self._payload(self._tool(
            "measure_geometry", {"unit": "m", "type": "face", "limit": 1,
                                 "include_vertices": True}))
        self.assertIsInstance(with_verts["records"][0]["vertices"], list)

    def test_05_classification_with_provenance(self):
        """classify_entity escribe el diccionario con procedencia y fecha."""
        res = self._payload(self._tool(
            "classify_entity",
            {"entity_id": self.group_ref, "classification": "wall",
             "discipline": "arquitectura", "level": "PB", "zone": "A",
             "system": "mamposteria"}))
        self.assertEqual(res["updated"], 1)
        self.assertEqual(res["rule_id"], "manual")
        meta = self._payload(self._tool(
            "get_entity_metadata", {"entity_id": self.group_ref}))
        self.assertEqual(meta["classification"], "wall")
        self.assertEqual(meta["metadata"]["discipline"], "arquitectura")
        self.assertEqual(meta["metadata"]["level"], "PB")
        self.assertEqual(meta["metadata"]["include"], True)
        self.assertEqual(meta["metadata"]["review_state"], "confirmed")
        self.assertTrue(meta["metadata"]["classified_at"])

    def test_06_classification_catalog_enforced(self):
        """Clasificaciones fuera de catálogo → error accionable."""
        err = self._error_payload(self._tool(
            "classify_entity", {"entity_id": self.floor_ref,
                                "classification": "ovni"}))
        self.assertIn("wall", err)

    def test_07_find_unclassified_with_suggestions(self):
        """Las caras siguen sin clasificar; las sugerencias por nombre solo
        aparecen para grupos/instancias con nombre coincidente."""
        res = self._payload(self._tool("find_unclassified_entities",
                                       {"suggest": True}))
        self.assertGreaterEqual(res["total"], 7)  # 7 caras (el muro ya está)
        self.assertTrue(res["entities"][0]["entity"]["persistent_id"])
        self.assertTrue(any(r["rule_id"] == "name_heuristic_v1"
                            for r in res["rules"]))
        # Un grupo llamado 'Muro norte' debe traer sugerencia NO aplicada
        grp = self._payload(self._tool(
            "add_group", {"name": "Muro norte"}))
        res2 = self._payload(self._tool("find_unclassified_entities",
                                        {"suggest": True}))
        muro = next(e for e in res2["entities"]
                    if e["name"] == "Muro norte")
        self.assertEqual(muro["suggestion"]["classification"], "wall")
        meta = self._payload(self._tool(
            "get_entity_metadata", {"entity_id": grp}))
        self.assertIsNone(meta["classification"],
                          "la sugerencia jamás se aplica en silencio")

    def test_08_set_metadata_rejects_unknown_keys(self):
        """Claves permitidas sí, desconocidas no (con explicación)."""
        res = self._payload(self._tool(
            "set_entity_metadata",
            {"entity_id": self.floor_ref,
             "metadata": {"zone": "B", "color": "rojo"}}))
        self.assertEqual(res["applied"], ["zone"])
        self.assertEqual(len(res["rejected"]), 1)
        self.assertEqual(res["rejected"][0]["key"], "color")

    def test_09_validate_measurements_passes(self):
        """La validación del modelo sane pasa sin errores (ni manifold ni
        duplicados)."""
        res = self._payload(self._tool("validate_measurements",
                                       {"unit": "m"}))
        self.assertTrue(res["passed"], res["issues"])
        self.assertEqual(res["stats"]["faces_checked"], 7)
        self.assertEqual(res["errors"], 0)

    def test_10_measure_selection_totals(self):
        """Selección del grupo + pavimento: totales aditivos derivados."""
        self._payload(self._tool(
            "select_entities",
            {"entity_ids": [self.group_ref, self.floor_ref]}))
        res = self._payload(self._tool("measure_selection", {"unit": "m"}))
        self.assertEqual(res["count"], 2)
        net = next(t for t in res["totals"] if t["metric"] == "area_net")
        self.assertAlmostEqual(net["value"], 20.0, delta=1e-3)
        vol = next(t for t in res["totals"] if t["metric"] == "volume")
        self.assertAlmostEqual(vol["value"], 1.0, delta=1e-3)
        self.assertEqual(net["status"], "derived")
        self.assertEqual(net["method"], "aggregate_sum")

    def test_11_invalid_unit_rejected(self):
        """Unidad inválida → error con la lista de unidades válidas."""
        err = self._error_payload(self._tool(
            "measure_entity", {"entity_id": self.floor_ref,
                               "unit": "leguas"}))
        self.assertIn("mm", err)
        self.assertIn("m2", err)

    def test_12_versions_v170(self):
        """get_versions reporta el plugin 1.10.0."""
        versions = self._payload(self._tool("get_versions"))
        self.assertEqual(versions["plugin"], sec_helper.PLUGIN_VERSION)


if __name__ == "__main__":
    unittest.main()
