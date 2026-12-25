"""test_e2e_v18.py — E2E del motor de cantidades (v1.8.0).

Ciclo MCP completo (stdio JSON-RPC como cualquier cliente IA) de las
nueve herramientas QTO sobre el corpus del ROADMAP §11.5: muro sólido
5×3×0,15 m (volumen certificado 2,25 m³, superficie 32,4 m2), abertura
de ventana 1,2×1,5 m, pavimento 5×4 m (20 m2), puerta y tubería
clasificadas.

Verifica la cadena entera: clasificación v1.7 → snapshot (get_model_
measurements + measure_geometry con metadatos) → perfiles declarativos
(ADR-006: reglas que nunca son código) → informe trazable → exportación
CSV/JSON/XLSX por write_report_file (raíces de exportación, política de
sobrescritura, auditoría) y comparación de revisiones (§8.7).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sec_helper  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")
MOCK_PORT = 9912
PYTHON = sys.executable

# 1 m en pulgadas (unidad interna de SketchUp)
M = 1000.0 / 25.4

# Caja del muro 5 × 0,15 × 3 m (corpus §11.5): seis quads orientados
# hacia fuera, mismas convenciones que el cubo v1.7 (cáscara cerrada →
# volumen certificado 2,25 m³). El mock no implementa pushpull, así
# que el sólido se construye con caras explícitas.
WALL_L, WALL_H, WALL_T = 5.0, 0.15, 3.0


def wall_faces(l: float, h: float, t: float) -> list[list[list[float]]]:
    """6 caras de la caja [0..l, 0..h, 0..t] con normales hacia fuera."""
    m = M
    return [
        [[0, 0, 0], [0, h * m, 0], [l * m, h * m, 0], [l * m, 0, 0]],
        [[0, 0, t * m], [l * m, 0, t * m], [l * m, h * m, t * m],
         [0, h * m, t * m]],
        [[0, 0, 0], [l * m, 0, 0], [l * m, 0, t * m], [0, 0, t * m]],
        [[l * m, h * m, 0], [0, h * m, 0], [0, h * m, t * m],
         [l * m, h * m, t * m]],
        [[0, 0, 0], [0, 0, t * m], [0, h * m, t * m], [0, h * m, 0]],
        [[l * m, 0, 0], [l * m, h * m, 0], [l * m, h * m, t * m],
         [l * m, 0, t * m]],
    ]

# Caja del muro 5 × 0,15 × 3 m (corpus §11.5): seis quads orientados
# hacia fuera, mismas convenciones que el cubo v1.7 (cáscara cerrada →
# volumen certificado 2,25 m³). El mock no implementa pushpull, así
# que el sólido se construye con caras explícitas.
WALL_L, WALL_H, WALL_T = 5.0, 0.15, 3.0


def wall_faces(l: float, h: float, t: float) -> list[list[list[float]]]:
    """6 caras de la caja [0..l, 0..h, 0..t] con normales hacia fuera."""
    m = M
    return [
        [[0, 0, 0], [0, h * m, 0], [l * m, h * m, 0], [l * m, 0, 0]],
        [[0, 0, t * m], [l * m, 0, t * m], [l * m, h * m, t * m],
         [0, h * m, t * m]],
        [[0, 0, 0], [l * m, 0, 0], [l * m, 0, t * m], [0, 0, t * m]],
        [[l * m, h * m, 0], [0, h * m, 0], [0, h * m, t * m],
         [l * m, h * m, t * m]],
        [[0, 0, 0], [0, 0, t * m], [0, h * m, t * m], [0, h * m, 0]],
        [[l * m, 0, 0], [l * m, h * m, 0], [l * m, h * m, t * m],
         [l * m, 0, t * m]],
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


class TestQtoE2E(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 1500
    wall_ref = None
    window_ref = None
    floor_ref = None
    door_ref = None
    pipe_ref = None
    snapshot1 = None

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env("v18")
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
            "clientInfo": {"name": "test-v18", "version": "1.8.0"},
        })
        assert "result" in result, result
        cls._rpc("notifications/initialized")

        try:
            cls._build_model()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def _build_model(cls):
        # Muro sólido 5 × 0,15 × 3 m dentro de un grupo (corpus §11.5:
        # 2,25 m3 certificados; superficie 2×(0,75)+2×(15)+2×(0,45)=32,4).
        steps = [{"command": "add_group", "args": {"name": "Muro"}}]
        for pts in wall_faces(WALL_L, WALL_H, WALL_T):
            steps.append({"command": "draw_face",
                          "args": {"points": pts, "parent": {"$ref": 0}}})
        batch = cls._payload(cls._tool("run_batch", {"commands": steps}))
        cls.wall_ref = batch["results"][0]["result"]
        cls._payload(cls._tool("classify_entity", {
            "entity_id": cls.wall_ref, "classification": "wall",
            "level": "PB", "discipline": "arquitectura"}))

        # Abertura de ventana 1,2 × 1,5 m (panel clasificado).
        cls.window_ref = cls._payload(cls._tool("draw_face", {
            "points": [[20 * M, 0, 0], [21.2 * M, 0, 0],
                       [21.2 * M, 0, 1.5 * M], [20 * M, 0, 1.5 * M]]}))
        cls._payload(cls._tool("classify_entity", {
            "entity_id": cls.window_ref, "classification": "window"}))

        # Pavimento 5 × 4 m (20 m2, corpus §11.5).
        cls.floor_ref = cls._payload(cls._tool("draw_rectangle", {
            "origin": [10 * M, 0, 0], "width": 5 * M, "height": 4 * M}))
        cls._payload(cls._tool("classify_entity", {
            "entity_id": cls.floor_ref, "classification": "floor"}))

        # Puerta (grupo) y tubería (arista de instalaciones).
        batch = cls._payload(cls._tool("run_batch", {"commands": [
            {"command": "add_group", "args": {"name": "Puerta"}},
            {"command": "draw_rectangle", "args": {
                "origin": [30 * M, 0, 0], "width": 0.9 * M,
                "height": 2.1 * M, "parent": {"$ref": 0}}},
        ]}))
        cls.door_ref = batch["results"][0]["result"]
        cls._payload(cls._tool("classify_entity", {
            "entity_id": cls.door_ref, "classification": "door"}))
        cls.pipe_ref = cls._payload(cls._tool("draw_edge", {
            "start": [0, 40 * M, 0], "end": [0, 45 * M, 0]}))
        cls._payload(cls._tool("classify_entity", {
            "entity_id": cls.pipe_ref, "classification": "other",
            "discipline": "instalaciones", "system": "tuberia"}))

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

    def _error_text(self, result):
        assert "result" in result, result
        assert result["result"].get("isError"), result
        return result["result"]["content"][0]["text"]

    # ------------------------------------------------------------------

    def _rules(self, report):
        return {p["rule_id"]: p for p in report["partidas"]}

    def test_01_catalogo_perfiles(self):
        data = self._payload(self._tool("list_qto_profiles"))
        self.assertGreaterEqual(data["count"], 9)
        ids = {p["profile_id"] for p in data["profiles"]}
        for expected in ("albanileria", "hormigon_estructura",
                         "pavimentos_revestimientos", "presupuesto_analisis"):
            self.assertIn(expected, ids)

    def test_02_get_perfil_con_procedencia(self):
        data = self._payload(self._tool(
            "get_qto_profile", {"profile_id": "albanileria"}))
        self.assertEqual(data["version"], "1.0.0")
        self.assertIn("block_length", data["params"])
        self.assertTrue(data["params"]["block_length"]["source"],
                       "los parámetros por defecto declaran su fuente")
        self.assertEqual(data["source"], "builtin")
        partidas = {p["rule_id"] for p in data["partidas"]}
        self.assertIn("blocks_purchase", partidas)

    def test_03_validar_perfil_ciclico_rechazado(self):
        profile = {
            "profile_id": "ciclo", "name": "Ciclo", "version": "1.0.0",
            "author": "test", "created_at": "2026-12-26",
            "quantity_base": "m", "params": {},
            "partidas": [
                {"rule_id": "a", "name": "A", "quantity_type": "derived",
                 "unit": "m", "formula": {"qty": "b"}},
                {"rule_id": "b", "name": "B", "quantity_type": "derived",
                 "unit": "m", "formula": {"qty": "a"}},
            ],
        }
        data = self._payload(self._tool("validate_qto_profile",
                                        {"profile": profile}))
        self.assertFalse(data["valid"])
        self.assertTrue(any("cíclica" in i for i in data["issues"]),
                        data["issues"])

    def test_04_crear_perfil_de_usuario(self):
        profile = {
            "profile_id": "obra_v18", "name": "Obra de prueba",
            "version": "1.0.0", "author": "test-e2e",
            "created_at": "2026-12-26", "quantity_base": "m",
            "params": {
                "precio_muro_cup": {
                    "value": 500.0, "unit": "cup/m2", "type": "number",
                    "source": "presupuesto local 2026", "author": "test",
                    "date": "2026-12-01", "notes": "prueba E2E"}},
            "partidas": [{
                "rule_id": "coste_muros", "name": "Coste de muros",
                "quantity_type": "estimated", "unit": "cup",
                "formula": {"op": "mul", "args": [
                    {"metric": "area_net", "classification": "wall"},
                    {"param": "precio_muro_cup"}]}}],
        }
        data = self._payload(self._tool("create_qto_profile",
                                        {"profile": profile}))
        self.assertTrue(data["created"])
        self.assertEqual(data["partida_count"], 1)

    def test_05_capturar_snapshot(self):
        data = self._payload(self._tool(
            "capture_measurement_snapshot", {"unit": "m"}))
        self.__class__.snapshot1 = data["snapshot_id"]
        self.assertTrue(data["snapshot_id"].startswith("snap-"))
        self.assertGreater(data["entity_count"], 5)
        self.assertFalse(data["truncated"])
        self.assertEqual(len(data["snapshot_hash"]), 64)
        # Totales del modelo ya en base m (agregados por Ruby).
        self.assertAlmostEqual(data["totals"]["volume_certified"], 2.25,
                               delta=1e-4)
        self.assertAlmostEqual(data["totals"]["face_area_net"],
                               32.4 + 1.8 + 20.0 + 0.9 * 2.1,
                               delta=1e-3)

    def test_06_informe_albanileria(self):
        self.assertIsNotNone(self.snapshot1, "captura previa falló")
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "albanileria",
            "snapshot_id": self.snapshot1}))
        rules = self._rules(report)
        # Muro: superficie total de las caras heredadas del grupo (32,4).
        self.assertAlmostEqual(rules["wall_net_area"]["value"], 32.4,
                               delta=1e-3)
        # Aberturas: ventana 1,8 + panel de puerta 0,9×2,1=1,89 (la cara
        # del grupo clasificado 'door' hereda la clasificación).
        self.assertAlmostEqual(rules["openings_area"]["value"], 3.69,
                               delta=1e-3)
        self.assertEqual(rules["wall_net_area"]["quantity_type"],
                         "geometric_exact")
        # Bloques: 32,4 / ((0,415) × (0,215)) = 363,13 → compra ceil(×1,03) = 375.
        self.assertAlmostEqual(rules["blocks_estimate"]["value"], 363.1303,
                               delta=1e-2)
        self.assertAlmostEqual(rules["blocks_purchase"]["value"], 375.0,
                               delta=1e-6)
        # Mortero sin dosificación: omitido, NUNCA cero en silencio.
        self.assertTrue(rules["mortar_volume"]["omitted"])
        self.assertIsNone(rules["mortar_volume"]["value"])
        # Trazabilidad: la estimación hereda las caras del muro.
        self.assertGreater(rules["blocks_purchase"]["entity_ref_count"], 0)
        self.assertTrue(report["reproducibility"]["deterministic"])
        self.assertEqual(report["snapshot_id"], self.snapshot1)

    def test_07_overrides_con_fuente_activan_mortero(self):
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "albanileria",
            "snapshot_id": self.snapshot1,
            "param_overrides": {"mortar_per_m2": {
                "value": 0.015, "source": "pliego de obra",
                "author": "jefe", "date": "2026-12-26", "notes": "1:4"}}}))
        mortar = self._rules(report)["mortar_volume"]
        self.assertFalse(mortar["omitted"])
        self.assertAlmostEqual(mortar["value"], 32.4 * 0.015, delta=1e-3)
        self.assertEqual(mortar["params_used"][0]["source"], "pliego de obra")

    def test_08_override_sin_fuente_omite_la_partida(self):
        # Sin fuente no se rompe el informe: la partida se OMITE con la
        # advertencia param_without_source (nunca se inventa el dato).
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "albanileria",
            "snapshot_id": self.snapshot1,
            "param_overrides": {"mortar_per_m2": {"value": 0.02}}}))
        mortar = self._rules(report)["mortar_volume"]
        self.assertTrue(mortar["omitted"])
        self.assertIsNone(mortar["value"])
        self.assertTrue(any("param_without_source" in w
                            for w in mortar["warnings"]),
                        mortar["warnings"])

    def test_09_hormigon_y_acero(self):
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "hormigon_estructura", "unit": "m",
            "param_overrides": {"steel_kg_per_m": {
                "value": 0.888, "source": "tabla d12 proveedor",
                "author": "estructura", "date": "2026-10-01",
                "notes": ""}}}))
        rules = self._rules(report)
        self.assertAlmostEqual(
            rules["concrete_volume_certified"]["value"], 2.25, delta=1e-4)
        self.assertAlmostEqual(rules["concrete_purchase"]["value"], 3.0,
                               delta=1e-6)
        # §8.4: sin despiece modelado el acero NUNCA se cuantifica.
        self.assertTrue(rules["steel_rebar_length"]["omitted"])
        self.assertTrue(rules["steel_rebar_mass"]["omitted"])

    def test_10_perfil_de_usuario_y_recuentos(self):
        # Captura al vuelo (sin snapshot_id) + informe del perfil propio.
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "obra_v18", "unit": "m"}))
        coste = self._rules(report)["coste_muros"]
        self.assertAlmostEqual(coste["value"], 32.4 * 500.0, delta=1e-1)
        self.assertEqual(coste["unit"], "cup")
        self.assertEqual(report["profile"]["source"], "user")
        # Carpintería: la puerta es UNA unidad (grupo clasificado).
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "carpinteria_equipamiento", "unit": "m"}))
        rules = self._rules(report)
        self.assertAlmostEqual(rules["door_units"]["value"], 1.0)
        # Instalaciones: la tubería por disciplina+sistema (5 m).
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "instalaciones", "unit": "m"}))
        self.assertAlmostEqual(
            self._rules(report)["pipe_length"]["value"], 5.0, delta=1e-4)

    def test_11_comparar_revisiones(self):
        self.assertIsNotNone(self.snapshot1)
        # Cambio geométrico: añadimos un rectángulo 2×3 m (+6 m2 netos).
        self._payload(self._tool("draw_rectangle", {
            "origin": [50 * M, 0, 0], "width": 2 * M, "height": 3 * M}))
        snap2 = self._payload(self._tool(
            "capture_measurement_snapshot", {"unit": "m"}))
        diff = self._payload(self._tool("compare_measurement_snapshots", {
            "old_snapshot_id": self.snapshot1,
            "new_snapshot_id": snap2["snapshot_id"]}))
        self.assertFalse(diff["same_geometry"])
        self.assertGreater(len(diff["added"]), 0)
        self.assertIn("face_area_net", diff["totals_diff"])
        self.assertAlmostEqual(diff["totals_diff"]["face_area_net"]["abs"], 6.0,
                               delta=1e-3)
        # Sin contexto QTO en ninguna → nada de 'rule_changes'.
        self.assertEqual(diff["rule_changes"], [])

    def test_12_registrar_y_listar_informes(self):
        data = self._payload(self._tool("list_measurement_snapshots"))
        ids = [s["snapshot_id"] for s in data["snapshots"]]
        self.assertIn(self.snapshot1, ids)
        self.assertTrue(any(r.get("report_id") for r in data["reports"]),
                        "debe haber informes registrados")

    def test_13_exportar_csv_json_xlsx_inline(self):
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "albanileria",
            "snapshot_id": self.snapshot1}))
        report_id = report["report_id"]
        csv_out = self._payload(self._tool("export_qto_report", {
            "format": "csv", "report_id": report_id}))
        self.assertIn("wall_net_area", csv_out["content"])
        self.assertEqual(csv_out["bytes"],
                         len(csv_out["content"].encode("utf-8")))
        json_out = self._payload(self._tool("export_qto_report", {
            "format": "json", "report": report}))
        parsed = json.loads(json_out["content"])
        self.assertEqual(parsed["profile"]["profile_id"], "albanileria")
        xlsx_out = self._payload(self._tool("export_qto_report", {
            "format": "xlsx", "report_id": report_id}))
        raw = base64.b64decode(xlsx_out["content_base64"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), xlsx_out["sha256"])
        with zipfile.ZipFile(__import__("io").BytesIO(raw)) as zf:
            self.assertIsNone(zf.testzip())
            self.assertIn("[Content_Types].xml", zf.namelist())

    def test_14_exportar_a_archivo_con_politica_de_raices(self):
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "albanileria",
            "snapshot_id": self.snapshot1}))
        report_id = report["report_id"]
        tmp = tempfile.mkdtemp(prefix="skmcp_qto_")
        path = os.path.join(tmp, "informe.csv")

        written = self._payload(self._tool("export_qto_report", {
            "format": "csv", "report_id": report_id, "path": path}))
        self.assertEqual(written["write"]["path"], path)
        self.assertGreater(written["write"]["bytes"], 0)
        with open(path, "rb") as fh:
            content = fh.read()
        self.assertIn(b"wall_net_area", content)
        self.assertEqual(hashlib.sha256(content).hexdigest(),
                         written["write"]["sha256"])

        # Sobrescritura: denegada sin flag y autorizada con él.
        err = self._error_text(self._tool("export_qto_report", {
            "format": "csv", "report_id": report_id, "path": path}))
        self.assertIn("overwrite", err)
        again = self._payload(self._tool("export_qto_report", {
            "format": "csv", "report_id": report_id, "path": path,
            "overwrite": True}))
        self.assertEqual(again["write"]["bytes"], written["write"]["bytes"])

        # XLSX binario por base64 al mismo directorio.
        xlsx_path = os.path.join(tmp, "informe.xlsx")
        written = self._payload(self._tool("export_qto_report", {
            "format": "xlsx", "report_id": report_id, "path": xlsx_path}))
        with open(xlsx_path, "rb") as fh:
            raw = fh.read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         written["write"]["sha256"])
        with zipfile.ZipFile(__import__("io").BytesIO(raw)) as zf:
            self.assertIn("xl/worksheets/sheet2.xml", zf.namelist())

    def test_15_exportar_fuera_de_raices_rechazado(self):
        err = self._error_text(self._tool("export_qto_report", {
            "format": "csv", "report_id": "inexistente",
            "path": "/no_existe_dir_v18/informe.csv"}))
        # Primero falla el informe (no registrado), después la ruta.
        self.assertIn("informe", err.lower())
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "arquitectura", "unit": "m"}))
        err = self._error_text(self._tool("export_qto_report", {
            "format": "csv", "report_id": report["report_id"],
            "path": "/no_existe_dir_v18/informe.csv"}))
        self.assertIn("raíces", err)

    def test_16_extension_y_formato_validados(self):
        report = self._payload(self._tool("run_quantity_takeoff", {
            "profile_id": "arquitectura", "unit": "m"}))
        tmp = tempfile.mkdtemp(prefix="skmcp_qto_")
        # Formato incoherente con el contenido: el plugin lo rechaza.
        err = self._error_text(self._tool("export_qto_report", {
            "format": "xlsx", "report_id": report["report_id"],
            "path": os.path.join(tmp, "mal.json")}))
        self.assertIn("xtensión", err) or self.assertIn("formato", err.lower())
        err = self._error_text(self._tool("export_qto_report", {
            "format": "pdf", "report_id": report["report_id"]}))
        self.assertIn("csv, json o xlsx", err)

    def test_17_auditoria_de_exportaciones(self):
        data = self._payload(self._tool("get_audit_log", {
            "event": "report.write", "limit": 50}))
        self.assertTrue(data["chain_valid"])
        self.assertGreater(data["total_returned"], 0,
                           "cada exportación queda auditada como report.write")

    def test_18_perfil_inexistente_y_crear_duplicado(self):
        err = self._error_text(self._tool("run_quantity_takeoff", {
            "profile_id": "no_existe_nada"}))
        self.assertIn("no_existe_nada", err)
        # Crear la MISMA versión otra vez → error de versionado (§8.1).
        profile = {
            "profile_id": "obra_v18", "name": "Obra de prueba",
            "version": "1.0.0", "author": "test-e2e",
            "created_at": "2026-12-26", "quantity_base": "m",
            "params": {}, "partidas": [{
                "rule_id": "x", "name": "X", "quantity_type": "derived",
                "unit": "count", "formula": {"const": 1}}]}
        err = self._error_text(self._tool("create_qto_profile",
                                          {"profile": profile}))
        self.assertIn("versión", err)


if __name__ == "__main__":
    unittest.main()
