"""test_e2e_v19.py — E2E de Advanced Modeling & Quality (v1.9.0).

Ciclo MCP completo (stdio JSON-RPC como cualquier cliente IA) sobre el
mock de SketchUp de las familias v1.9:

  • Arquitectura (§9.1): nivel de edificio, muro 5×3×0,15 m del corpus
    §11.5 (2,25 m³ certificados) con abertura de ventana verificada
    (1,2×1,5 m, antepecho 1 m → 0,27 m³ extraídos), suelo, losa, viga,
    columna circular, cubierta a dos aguas, escalera (volumen
    expected == medido), habitación sin esquinas duplicadas, retícula
    datum excluida de mediciones y patrón de copias con herencia de
    clasificación.
  • Cadena v1.7/v1.8: las piezas creadas entran en get_model_measurements
    SIN pasos extra (metadatos consistentes, criterio de aceptación).
  • Calidad (§9.3): auditorías de solo lectura (model_modified=false),
    validate_model con sugerencias de clasificación, preview_operation
    == repair_model sin autorizar y reparación autorizada (purga de
    materiales, clasificación proposed, borrado de duplicados).
  • Motor híbrido (§9.2): get_boolean_engine_status (matriz viva),
    engine=native con error claro cuando la instalación no lo expone y
    booleana CSG por contrato explícito.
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
MOCK_PORT = 9913
PYTHON = sys.executable

M = 1000.0 / 25.4  # metros -> pulgadas (unidad interna)


def wait_port(port: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"El puerto {port} no se abrió a tiempo.")


class TestV19E2E(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 5000
    level = None
    wall = None
    opening = None
    floor = None
    slab = None
    beam = None
    column = None
    column2 = None
    roof = None
    staircase = None
    room = None
    grid = None
    pattern = None

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env("v19")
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
            "clientInfo": {"name": "test-v19", "version": "1.9.0"},
        })
        assert "result" in result, result
        cls._rpc("notifications/initialized")

        try:
            cls._build_model()
        except Exception:
            cls.tearDownClass()
            raise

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

    @classmethod
    def _build_model(cls):
        # Nivel de edificio: la elevación es metadato, no desplazamiento.
        cls.level = cls._payload(cls._tool("create_building_level", {
            "elevation": 3.0, "height": 2.7, "name": "N1", "unit": "m"}))
        # Muro del corpus §11.5: 5×3×0,15 m -> 2,25 m³ certificados.
        cls.wall = cls._payload(cls._tool("create_wall", {
            "origin": [0, 0, 0], "length": 5, "height": 3, "thickness": 0.15,
            "level": "N1", "zone": "Ala norte", "unit": "m"}))
        # Ventana 1,2×1,5 m con antepecho de 1 m, centrada.
        cls.opening = cls._payload(cls._tool("create_opening", {
            "entity_id": cls.wall["entity"], "opening_type": "window",
            "width": 1.2, "height": 1.5, "sill": 1.0, "centered": True,
            "unit": "m"}))
        cls.floor = cls._payload(cls._tool("create_floor", {
            "origin": [10, 0, 0], "width": 5, "depth": 4, "thickness": 0.1,
            "level": "N1", "unit": "m"}))
        cls.slab = cls._payload(cls._tool("create_slab", {
            "origin": [10, 10, 0], "width": 3, "depth": 3, "thickness": 0.2,
            "unit": "m"}))
        cls.beam = cls._payload(cls._tool("create_beam", {
            "origin": [20, 0, 3], "length": 4, "width": 0.2, "height": 0.4,
            "unit": "m"}))
        cls.column = cls._payload(cls._tool("create_column", {
            "origin": [30, 0, 0], "width": 0.3, "depth": 0.3, "height": 2.7,
            "shape": "circular", "radius": 0.15, "segments": 24, "unit": "m"}))
        cls.roof = cls._payload(cls._tool("create_roof", {
            "origin": [40, 0, 0], "width": 6, "depth": 4, "roof_type": "gable",
            "height": 1.5, "overhang": 0.5, "unit": "m"}))
        cls.staircase = cls._payload(cls._tool("create_staircase", {
            "origin": [50, 0, 0], "width": 1.1, "total_rise": 2.7, "steps": 12,
            "step_run": 0.28, "unit": "m"}))
        cls.room = cls._payload(cls._tool("create_room", {
            "origin": [0, 20, 0], "width": 4, "depth": 5, "height": 2.7,
            "wall_thickness": 0.15, "floor_thickness": 0.1, "unit": "m"}))
        cls.grid = cls._payload(cls._tool("create_grid", {
            "origin": [0, 40, 0], "cols": 5, "rows": 4, "col_spacing": 6,
            "row_spacing": 6, "unit": "m"}))
        cls.column2 = cls._payload(cls._tool("create_column", {
            "origin": [60, 0, 0], "width": 0.3, "depth": 0.3, "height": 2.7,
            "shape": "circular", "radius": 0.15, "unit": "m"}))
        cls.pattern = cls._payload(cls._tool("create_array_pattern", {
            "entity_id": cls.column2["entity"], "pattern": "linear", "count": 3,
            "col_spacing": 2.0, "unit": "m"}))

    # ------------------------------------------------------------------
    # §9.1 — Contrato de las herramientas arquitectónicas
    # ------------------------------------------------------------------

    def test_01_nivel_y_muro(self):
        self.assertEqual(self.level["layer"]["name"], "N1 (+3.00 m)")
        self.assertAlmostEqual(self.level["elevation_m"], 3.0, places=5)
        # el muro: grupo clasificado con metadatos y volumen certificado
        w = self.wall
        self.assertEqual(w["classification"], "wall")
        self.assertTrue(w["manifold"])
        self.assertAlmostEqual(w["volume_m3"], 2.25, places=6)
        md = w["metadata"]
        self.assertEqual(md["classification"], "wall")
        self.assertEqual(md["level"], "N1")
        self.assertEqual(md["zone"], "Ala norte")
        self.assertEqual(md["source"], "tool:create_wall")
        self.assertEqual(md["review_state"], "confirmed")
        # el nivel avisa de que la elevación no es un desplazamiento
        self.assertTrue(any("level=" in x for x in self.level["warnings"]))

    def test_02_abertura_verificada(self):
        o = self.opening
        self.assertTrue(o["verified"], "la resta debe cuadrar exactamente")
        self.assertAlmostEqual(o["expected_removed_m3"], 0.27, places=6)
        self.assertAlmostEqual(
            o["volume_before_m3"] - o["volume_after_m3"], 0.27, places=6)
        self.assertEqual(o["opening_type"], "window")
        self.assertTrue(o["opening"])
        # el muro resultante sigue clasificado y el marcador hereda nivel
        self.assertEqual(o["classification"], "wall")
        md = self._payload(self._tool("get_entity_metadata", {
            "entity_id": o["opening"]}))
        self.assertEqual(md["classification"], "window")
        self.assertFalse(md["metadata"]["include"],
                         "una cara plana no aporta volumen")

    def test_03_piezas_certificadas(self):
        for piece, vol, cls_name in (
            (self.floor, 5 * 4 * 0.1, "floor"),
            (self.slab, 3 * 3 * 0.2, "slab"),
            (self.beam, 4 * 0.2 * 0.4, "beam"),
            (self.roof, (6 + 1) * (4 + 1) * 1.5 / 2, "roof"),
        ):
            self.assertEqual(piece["classification"], cls_name, cls_name)
            self.assertTrue(piece["manifold"], cls_name)
            self.assertAlmostEqual(piece["volume_m3"], vol, places=5,
                                    msg=cls_name)
        # columna circular: prisma regular de 24 lados (volumen analítico)
        n, r, h = 24, 0.15, 2.7
        ngon = 0.5 * n * r * r * __import__("math").sin(2 * __import__("math").pi / n) * h
        self.assertTrue(self.column["manifold"])
        self.assertAlmostEqual(self.column["volume_m3"], ngon, places=5)
        # escalera: el volumen certificado coincide con el medido
        s = self.staircase
        expected = 0.28 * 1.1 * (2.7 / 12) * 12 * 13 / 2
        self.assertTrue(s["manifold"])
        self.assertAlmostEqual(s["expected_volume_m3"], expected, places=5)
        self.assertAlmostEqual(s["volume_m3"], expected, places=5)
        # cubierta: el caballete va paralelo al eje mayor de la huella
        self.assertTrue(any("caballete" in x for x in self.roof["warnings"]))

    def test_04_habitacion_reticula_patron(self):
        r = self.room
        self.assertEqual(r["classification"], "room")
        self.assertEqual(len(r["walls"]), 4)
        self.assertTrue(r["floor"])
        expected = (2 * (4 * 0.15 * 2.7) + 2 * (0.15 * (5 - 0.3) * 2.7)
                    + 4 * 5 * 0.1)
        self.assertAlmostEqual(r["volume_m3"], expected, places=5,
                               msg="esquinas acuadas una sola vez")
        self.assertFalse(r["metadata"]["include"],
                         "el contenedor de la habitación no se mide")
        # retícula: datum fuera de los cómputos
        g = self.grid
        self.assertEqual(g["lines"], 11)
        self.assertEqual(g["labels"], 11)
        self.assertEqual(g["classification"], "other")
        self.assertFalse(g["metadata"]["include"])
        # patrón: hereda la clasificación del original en cada copia
        p = self.pattern
        self.assertEqual(p["count"], 3)
        self.assertEqual(p["classification"], "column")

    def test_05_cadena_v17_sin_pasos_extra(self):
        meas = self._payload(self._tool("get_model_measurements", {
            "unit": "m"}))
        by_cls = {e["classification"]: e for e in meas["by_classification"]}
        self.assertIn("wall", by_cls, by_cls)
        self.assertGreater(by_cls["wall"]["volume"], 2.0,
                           "el muro del corpus entra en los agregados")
        self.assertIn("staircase", by_cls)
        self.assertAlmostEqual(by_cls["staircase"]["volume"],
                               0.28 * 1.1 * (2.7 / 12) * 78, places=4)
        # columnas: la original + la base del patrón + sus 3 copias
        self.assertEqual(by_cls["column"]["count"], 5)
        # datum, contenedores y marcadores quedan excluidos (include=false)
        self.assertGreaterEqual(meas["excluded_by_flag"], 4,
                                meas["excluded_by_flag"])

    # ------------------------------------------------------------------
    # §9.2 — Motor booleano híbrido
    # ------------------------------------------------------------------

    def test_06_estado_y_errores_del_motor(self):
        st = self._payload(self._tool("get_boolean_engine_status"))
        # el mock NO expone booleanas nativas: la matriz lo dice en vivo
        self.assertFalse(st["native"]["available"])
        self.assertTrue(all(v is False for v in st["native"]["methods"].values()))
        self.assertTrue(st["csg"]["invariants"])
        self.assertIn("híbrido", st["policy"])
        self.assertEqual(st["corpus"]["regression"], "tests/test_solid_ops_v19.rb")
        # engine=native sin nativo: error claro, nada se toca
        err = self._error_text(self._tool("boolean_union", {
            "entity_a": self.floor["entity"], "entity_b": self.slab["entity"],
            "engine": "native"}))
        self.assertIn("no expone las booleanas nativas", err)
        # engine inválido: rechazado de raíz
        err = self._error_text(self._tool("boolean_union", {
            "entity_a": self.floor["entity"], "entity_b": self.slab["entity"],
            "engine": "turbo"}))
        self.assertIn("engine inválido", err)

    def test_07_booleana_csg_explicita(self):
        a = self._payload(self._tool("create_wall", {
            "origin": [80, 0, 0], "length": 2, "height": 1, "thickness": 1,
            "unit": "m"}))
        b = self._payload(self._tool("create_wall", {
            "origin": [81, 0, 0], "length": 2, "height": 1, "thickness": 1,
            "unit": "m"}))
        res = self._payload(self._tool("boolean_union", {
            "entity_a": a["entity"], "entity_b": b["entity"],
            "engine": "csg"}))
        self.assertEqual(res["engine_used"], "csg")
        self.assertTrue(res["manifold"])
        self.assertAlmostEqual(res["volume_m3"], 3.0, places=5,
                               msg="2+2−1 de solape")
        self.assertTrue(res["validated"])
        self.assertFalse(res["originals_preserved"])

    # ------------------------------------------------------------------
    # §9.3 — Auditoría y reparación
    # ------------------------------------------------------------------

    def test_08_auditorias_de_solo_lectura(self):
        vs = self._payload(self._tool("validate_solids", {}))
        self.assertGreaterEqual(vs["solids"], 10, vs["solids"])
        # el mock pierde los anillos de agujero al reconstruir caras
        # (punch_hole documenta la limitación): el muro con hueco y el
        # marcador plano aparecen como no sólidos — información honesta,
        # no defecto de las auditorías.
        self.assertLessEqual(vs["non_solids"], 2, vs["non_solids"])
        self.assertIn("Ventana",
                      {e["name"] for e in vs["non_solids_list"]})
        self.assertFalse(vs["model_modified"])
        oe = self._payload(self._tool("find_open_edges", {}))
        self.assertFalse(oe["model_modified"])
        st = self._payload(self._tool("inspect_model_structure", {}))
        self.assertFalse(st["model_modified"])
        self.assertGreater(st["nodes"], 10)
        self.assertGreaterEqual(st["by_type"]["group"], 8)
        cx = self._payload(self._tool("analyze_model_complexity", {}))
        self.assertFalse(cx["model_modified"])
        self.assertGreaterEqual(cx["faces"], 50)
        self.assertGreaterEqual(cx["groups"], 8)
        uc = self._payload(self._tool("find_unused_components"))
        self.assertFalse(uc["model_modified"])
        um = self._payload(self._tool("find_unassigned_materials"))
        self.assertFalse(um["model_modified"])
        dg = self._payload(self._tool("find_duplicate_geometry"))
        self.assertFalse(dg["model_modified"])
        self.assertTrue(dg["note"].find("NO implica error") > 0)

    def test_09_validate_model_y_clasificacion_sugerida(self):
        # grupo SIN clasificar (heurística de nombre sugiere 'wall')
        batch = self._tool("run_batch", {"commands": [
            {"command": "add_group", "args": {"name": "Muro de prueba"}}]})
        unclassified = self._payload(batch)["results"][0]["result"]
        before = self._payload(self._tool("validate_model", {}))
        self.assertFalse(before["model_modified"])
        codes = [i["code"] for i in before["issues"]]
        self.assertIn("unclassified_entity", codes)
        # el resultado de la UNIÓN booleana también aparece (sin clase,
        # contrato explícito); el de 'Muro de prueba' trae la sugerencia
        issue = next(i for i in before["issues"]
                     if i["code"] == "unclassified_entity"
                     and i["entity"]["name"] == "Muro de prueba")
        self.assertIn("wall", issue["detail"],
                      "la heurística de nombre sugiere la clase")
        self.assertEqual(issue["severity"], "warning",
                         "un aviso no invalida el modelo")
        # el marcador plano include=false es info, jamás un error que
        # invalide el modelo (un datum/marcador nunca es un defecto)
        marker_issues = [i for i in before["issues"]
                         if i.get("entity", {}).get("name") == "Ventana"]
        self.assertTrue(marker_issues)
        self.assertTrue(all(i["severity"] == "info"
                            for i in marker_issues), marker_issues)
        # preview de la reparación == repair sin autorizar
        preview = self._payload(self._tool("preview_operation", {
            "operation": "apply_classification_suggestions"}))
        preview2 = self._payload(self._tool("repair_model", {
            "operations": ["apply_classification_suggestions"]}))
        self.assertFalse(preview2["authorized"])
        self.assertFalse(preview2["model_modified"])
        self.assertEqual(preview["affected_count"],
                         preview2["plans"][0]["affected_count"])
        self.assertEqual(preview["steps"][0]["classification"], "wall")
        # la entidad sigue sin clasificar tras el preview
        md = self._payload(self._tool("get_entity_metadata", {
            "entity_id": unclassified}))
        self.assertIsNone(md["classification"])
        # autorizada: se aplica como PROPOSED (nunca confirmada en silencio)
        fixed = self._payload(self._tool("repair_model", {
            "operations": ["apply_classification_suggestions"],
            "authorize": True}))
        self.assertTrue(fixed["authorized"])
        self.assertEqual(fixed["operations"][0]["applied"], 1)
        self.assertIn("PROPOSED", fixed["operations"][0]["note"])
        md = self._payload(self._tool("get_entity_metadata", {
            "entity_id": unclassified}))
        self.assertEqual(md["classification"], "wall")
        self.assertEqual(md["metadata"]["review_state"], "proposed")
        after = self._payload(self._tool("validate_model", {}))
        # 'Muro de prueba' ya está clasificado; el resultado de la UNIÓN
        # de test_07 sigue a la espera de classify_entity (contrato)
        self.assertLessEqual(after["summary"]["unclassified"], 1,
                             after["summary"]["unclassified"])
        self.assertFalse(any(
            i["entity"]["name"] == "Muro de prueba"
            for i in after["issues"]
            if i["code"] == "unclassified_entity"))

    def test_10_reparacion_purga_y_duplicados(self):
        # material sin usar → preview no lo quita; authorize sí
        self._payload(self._tool("create_material", {
            "name": "Verde v19", "color": "#3fa34d"}))
        um = self._payload(self._tool("find_unassigned_materials"))
        self.assertEqual(um["unassigned_count"], 1)
        plan = self._payload(self._tool("preview_operation", {
            "operation": "purge_unused_materials"}))
        self.assertEqual(plan["affected_count"], 1)
        held = self._payload(self._tool("repair_model", {
            "operations": ["purge_unused_materials"]}))
        self.assertFalse(held["model_modified"], "sin authorize no toca nada")
        self.assertEqual(
            self._payload(self._tool("find_unassigned_materials"))
            ["unassigned_count"], 1)
        fixed = self._payload(self._tool("repair_model", {
            "operations": ["purge_unused_materials"], "authorize": True}))
        self.assertEqual(fixed["operations"][0]["removed"], 1)
        self.assertEqual(
            self._payload(self._tool("find_unassigned_materials"))
            ["unassigned_count"], 0)
        # duplicados: detectar, confirmar y borrar SOLO lo planificado
        a = self._payload(self._tool("create_wall", {
            "origin": [90, 0, 0], "length": 2, "height": 1, "thickness": 0.2,
            "unit": "m"}))
        b = self._payload(self._tool("create_wall", {
            "origin": [90, 0, 0], "length": 2, "height": 1, "thickness": 0.2,
            "unit": "m"}))
        dg = self._payload(self._tool("find_duplicate_geometry"))
        self.assertGreaterEqual(dg["duplicate_groups"], 1)
        deleted = self._payload(self._tool("repair_model", {
            "operations": ["delete_entities"], "entity_ids": [b["entity"]],
            "authorize": True}))
        self.assertEqual(deleted["operations"][0]["deleted"], 1)
        info = self._payload(self._tool("get_entity_info", {
            "entity_id": a["entity"]}))
        self.assertEqual(info["type"], "group", "el gemelo conservado sigue")

    def test_11_negativos_de_contrato(self):
        err = self._error_text(self._tool("create_wall", {
            "origin": [0, 0, 0], "length": 1, "height": 1, "thickness": 1,
            "direction": "z", "unit": "m"}))
        self.assertIn("Dirección inválida", err)
        err = self._error_text(self._tool("create_staircase", {
            "origin": [0, 0, 0], "width": 1, "total_rise": 2.7, "steps": 1,
            "step_run": 0.28, "unit": "m"}))
        self.assertIn("steps debe estar entre 2 y 50", err)
        err = self._error_text(self._tool("create_column", {
            "origin": [0, 0, 0], "width": 1, "depth": 1, "height": 1,
            "shape": "circular", "radius": 0.15, "segments": 500, "unit": "m"}))
        self.assertIn("segments", err)
        err = self._error_text(self._tool("create_opening", {
            "entity_id": self.opening["entity"], "opening_type": "door",
            "width": 1.0, "height": 2.1, "sill": 0.2, "unit": "m"}))
        self.assertIn("puerta arranca en el suelo", err)
        err = self._error_text(self._tool("create_opening", {
            "entity_id": self.opening["entity"], "opening_type": "door",
            "width": 12.0, "height": 2.1, "offset": 0, "unit": "m"}))
        self.assertIn("se sale del muro", err)
        # una referencia que NO resuelve (ni id ni nombre conocidos) da
        # error claro, no un nil silencioso confuso
        err = self._error_text(self._tool("create_opening", {
            "entity_id": {"type": "group", "name": "Entidad ya borrada"},
            "opening_type": "door",
            "width": 1.0, "height": 2.1, "unit": "m"}))
        self.assertIn("No se encontró la entidad", err)
        err = self._error_text(self._tool("preview_operation", {
            "operation": "borra_todo"}))
        self.assertIn("operación inválida", err)
        err = self._error_text(self._tool("repair_model", {
            "operations": ["delete_entities"], "authorize": True}))
        self.assertIn("entity_ids", err)
        err = self._error_text(self._tool("create_grid", {
            "origin": [0, 0, 0], "cols": 99, "rows": 1, "col_spacing": 1,
            "row_spacing": 1, "unit": "m"}))
        self.assertIn("cols y rows", err)
        err = self._error_text(self._tool("create_array_pattern", {
            "entity_id": self.column2["entity"], "pattern": "linear",
            "count": 500, "col_spacing": 1, "unit": "m"}))
        self.assertIn("máximo es 200", err)

    def test_12_modelo_sano_tras_reparaciones(self):
        """El modelo sigue sólido y auditable después de reparar."""
        vs = self._payload(self._tool("validate_solids", {}))
        self.assertGreaterEqual(vs["solids"], 10)
        self.assertFalse(vs["model_modified"])
        dg = self._payload(self._tool("find_duplicate_geometry"))
        self.assertEqual(dg["duplicate_groups"], 0,
                         "el gemelo se borró en la reparación")
        vm = self._payload(self._tool("validate_model", {}))
        unclassified_names = {i["entity"]["name"] for i in vm["issues"]
                               if i["code"] == "unclassified_entity"}
        # el único sin clasificar puede ser el resultado de la UNIÓN
        # booleana de test_07: un sólido NUEVO no hereda clase de sus
        # operandos (contrato explícito: clasifícalo con classify_entity)
        self.assertLessEqual(vm["summary"]["unclassified"], 1,
                             unclassified_names)
        self.assertLessEqual(unclassified_names,
                             {"Unión Muro + Muro"}, unclassified_names)
        self.assertTrue(all(i["severity"] != "error" or
                            i["entity"]["name"] == "Muro con hueco"
                            for i in vm["issues"]),
                        "los errores restantes son solo el artefacto del "
                        "mock (agujeros no repunchados)")


if __name__ == "__main__":
    unittest.main()
