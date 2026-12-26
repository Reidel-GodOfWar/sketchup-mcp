"""test_e2e_v110.py — E2E de Professional Workflow (v1.10.0).

Ciclo MCP completo (stdio JSON-RPC) sobre el mock de SketchUp, como
lo haría un cliente IA real en su trabajo diario:

  • Biblioteca de sistemas constructivos (§10): catálogo con enlace a
    reglas; muro con aberturas y habitación completa creados por
    BATCH ATÓMICO encadenado con $ref+path (extensión v1.10 del
    protocolo de batch), piezas clasificadas v1.7 sin pasos extra.
  • Historial de revisiones: save → list → get; duplicados por hash;
    el almacén persiste en disco local (sin servicios externos).
  • Comparación de revisiones por PLANTA, ZONA y PARTIDA con
    atribución explícita de los cambios de reglas (§8.7) cuando los
    parámetros cambian entre revisiones.
  • Comparación de revisiones de REGLAS (perfiles).
  • Informes exportables (Markdown/CSV/JSON) inline y escritos por el
    plugin con la política de archivos (raíces, sobrescritura,
    auditoría); extensión .md admitida por write_report_file.
  • Asistente de documentación de proyecto con TODAS las secciones
    alimentadas del modelo vivo; lo que falta se declara.
  • Interoperabilidad: diccionario de clasificación abierto y estado
    honesto (probado vs dependiente de la instalación vs
    investigación IFC sin promesas BIM).
"""

from __future__ import annotations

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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sec_helper  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
SERVER_DIR = os.path.join(PROJECT_DIR, "server")
RUBY = os.environ.get("RUBY_BIN", "ruby")
MOCK_PORT = 9916
PYTHON = sys.executable
IN3_TO_M3 = 0.0254 ** 3

sys.path.insert(0, SERVER_DIR)
from sketchup_mcp_server.qto_engine import snapshot_hash  # noqa: E402


def wait_port(port: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"El puerto {port} no se abrió a tiempo.")


class TestV110E2E(unittest.TestCase):
    proc_mcp = None
    proc_mock = None
    _next_id = 9000
    muro = None
    habitacion = None
    forjado = None
    estructura = None
    snap1 = None
    report1 = None
    snap2 = None
    report2 = None
    report2b = None
    rev1 = None
    rev2 = None
    rev2b = None
    rev_med = None

    @classmethod
    def setUpClass(cls):
        sec_dir = sec_helper.prepare_security_env("v110")
        # El almacén de revisiones del servidor vive en un tmpdir de
        # ESTA ejecución (criterio §10: disco local, sin servicios).
        cls.rev_dir = tempfile.mkdtemp(prefix="skmcp-revisions-")
        os.environ["SKETCHUP_MCP_REVISIONS_DIR"] = cls.rev_dir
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
        env["SKETCHUP_MCP_REVISIONS_DIR"] = cls.rev_dir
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
            "clientInfo": {"name": "test-v110", "version": "1.10.0"},
        })
        assert "result" in result, result
        cls._rpc("notifications/initialized")

        try:
            cls._phase_1_revisions_con_sistema()
            cls._phase_2_comparaciones()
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

    @staticmethod
    def _rules(report):
        return {r["rule_id"]: r for r in report["partidas"]}

    # ------------------------------------------------------------------
    # Fase 1: biblioteca de sistemas + revisiones iniciales
    # ------------------------------------------------------------------

    @classmethod
    def _phase_1_revisions_con_sistema(cls):
        # Catálogo declarativo con enlace a reglas (§10).
        catalogo = cls._payload(cls._tool("list_construction_systems"))
        cls.catalogo = catalogo
        ids = [s["id"] for s in catalogo["systems"]]
        assert "muro_aberturas" in ids and "habitacion_matriz" in ids, ids
        muro_sys = next(s for s in catalogo["systems"]
                        if s["id"] == "muro_aberturas")
        assert muro_sys["qto"]["profile"] == "albanileria"

        # Nivel de edificio para etiquetar la planta de las piezas.
        cls._payload(cls._tool("create_building_level", {
            "elevation": 0.0, "height": 2.7, "name": "N1", "unit": "m"}))

        # Sistema 1: muro con puerta y 2 ventanas en UNA llamada batch.
        cls.muro = cls._payload(cls._tool("build_construction_system", {
            "system": "muro_aberturas",
            "params": {"origin": [0, 0, 0], "length": 6, "height": 2.7,
                       "thickness": 0.15, "windows_count": 2,
                       "level": "N1", "zone": "Ala norte"},
            "unit": "m"}))
        executed = cls.muro["executed"]
        assert executed["executed"] == 4, executed  # muro+2 ventanas+puerta
        wall_step = executed["results"][0]["result"]
        # el volumen del batch viene en in³ crudos (unidad interna)
        wall_m3 = wall_step["volume"] * IN3_TO_M3
        assert abs(wall_m3 - 6 * 2.7 * 0.15) < 1e-3, wall_step
        cls.muro_entity = wall_step["entity"]

        # Sistema 2: habitación completa (4 muros + suelo + aberturas).
        cls.habitacion = cls._payload(cls._tool("build_construction_system", {
            "system": "habitacion_matriz",
            "params": {"origin": [0, 10, 0], "width": 4, "depth": 3,
                       "height": 2.7, "wall_thickness": 0.15,
                       "floor_thickness": 0.12, "windows_count": 1,
                       "level": "N1", "zone": "Dormitorio"},
            "unit": "m"}))

        # Cadena v1.7: las piezas del sistema entran en las mediciones
        # SIN pasos extra (criterio de aceptación v1.9 ampliado).
        snap = cls._payload(cls._tool("capture_measurement_snapshot",
                                      {"unit": "m"}))
        cls.snap1 = snap["snapshot_id"]
        report = cls._payload(cls._tool("run_quantity_takeoff", {
            "profile_id": "albanileria", "snapshot_id": cls.snap1}))
        cls.report1 = report["report_id"]
        rules = cls._rules(report)
        assert rules["wall_net_area"]["value"] > 0.0  # muros del sistema

        # Revisión 1: el trabajo inicial queda persistido y trazable.
        saved = cls._payload(cls._tool("save_revision", {
            "name": "Inicial con muro y habitación",
            "description": "Primera entrega del sobrante",
            "author": "Estudio ARQ",
            "snapshot_id": cls.snap1, "report_id": cls.report1}))
        cls.rev1 = saved["saved"]["revision_id"]
        assert cls.rev1 == "REV-0001", cls.rev1
        assert "duplicate_of" not in saved

    # ------------------------------------------------------------------
    # Fase 2: segunda revisión tras ampliar el modelo
    # ------------------------------------------------------------------

    @classmethod
    def _phase_2_comparaciones(cls):
        # Sistemas 3 y 4 del catálogo: forjado y estructura de plantas.
        cls.forjado = cls._payload(cls._tool("build_construction_system", {
            "system": "forjado_vigado",
            "params": {"origin": [10, 0, 3.0], "width": 5, "depth": 4,
                       "thickness": 0.15, "level": "N1",
                       "zone": "Terraza"},
            "unit": "m"}))
        executed = cls.forjado["executed"]
        assert executed["executed"] == 5, executed  # losa + 4 vigas
        cls.estructura = cls._payload(cls._tool("build_construction_system", {
            "system": "estructura_plantas",
            "params": {"origin": [20, 0, 0], "width": 3, "depth": 3,
                       "levels_count": 2, "level_height": 3.0,
                       "level_prefix": "T"},
            "unit": "m"}))
        executed = cls.estructura["executed"]
        assert executed["executed"] == 4, executed  # 2 niveles + 2 losas

        snap = cls._payload(cls._tool("capture_measurement_snapshot",
                                      {"unit": "m"}))
        cls.snap2 = snap["snapshot_id"]
        report = cls._payload(cls._tool("run_quantity_takeoff", {
            "profile_id": "albanileria", "snapshot_id": cls.snap2}))
        cls.report2 = report["report_id"]

        saved = cls._payload(cls._tool("save_revision", {
            "name": "Ampliación con forjado y estructura",
            "author": "Estudio ARQ",
            "snapshot_id": cls.snap2, "report_id": cls.report2}))
        cls.rev2 = saved["saved"]["revision_id"]
        assert cls.rev2 == "REV-0002", cls.rev2

        # Re-execución del MISMO snapshot con OTRAS REGLAS (parámetros
        # con fuente): tercera revisión con la misma geometría.
        report2b = cls._payload(cls._tool("run_quantity_takeoff", {
            "profile_id": "albanileria", "snapshot_id": cls.snap2,
            "param_overrides": {"mortar_per_m2": {
                "value": 0.015, "source": "pliego de obra",
                "author": "jefe de obra", "date": "2026-12-26",
                "notes": "dosificación 1:4"}}}))
        cls.report2b = report2b["report_id"]
        saved2b = cls._payload(cls._tool("save_revision", {
            "name": "Reglas de mortero actualizadas",
            "snapshot_id": cls.snap2, "report_id": cls.report2b}))
        cls.rev2b = saved2b["saved"]["revision_id"]
        assert cls.rev2b == "REV-0003", cls.rev2b

        # Revisión SOLO de mediciones (sin informe): distinta por hash.
        saved_med = cls._payload(cls._tool("save_revision", {
            "name": "Solo mediciones",
            "snapshot_id": cls.snap2}))
        cls.rev_med = saved_med["saved"]["revision_id"]

    # ------------------------------------------------------------------
    # Biblioteca de sistemas (§10)
    # ------------------------------------------------------------------

    def test_01_sistema_muro_certificado_y_encadenado(self):
        executed = self.muro["executed"]["results"]
        # ventanas y puerta atraviesan el muro por $ref+path, cada una
        # certificada por volumen (in³ crudos → m³)
        expected_wall = 6 * 2.7 * 0.15
        expected_openings = {"window": 2 * (1.2 * 1.5 * 0.15),
                             "door": 0.9 * 2.1 * 0.15}
        removed = {"window": 0.0, "door": 0.0}
        for step in executed[1:]:
            result = step["result"]
            self.assertTrue(result["verified"],
                            f"abertura sin verificar: {result}")
            removed_m3 = result["expected_removed"] * IN3_TO_M3
            self.assertGreater(removed_m3, 0.0)
            self.assertIsNotNone(result["opening"])
            removed[result["opening_type"]] += removed_m3
        for kind, expected in expected_openings.items():
            self.assertAlmostEqual(removed[kind], expected, delta=1e-4,
                                   msg=f"extracción de {kind} incorrecta")
        self.assertAlmostEqual(
            executed[-1]["result"]["volume_after"] * IN3_TO_M3,
            expected_wall - sum(expected_openings.values()), delta=1e-3)
        # el muro (recreado por la resta) HEREDÓ la clasificación wall
        wall_step = executed[0]["result"]
        self.assertEqual(wall_step["classification"], "wall")
        self.assertEqual(self.muro_entity["type"], "group")

    def test_02_piezas_del_sistema_entran_en_las_mediciones(self):
        # criterio v1.9: sin pasos extra. La revisión 1 lleva las
        # piezas del sistema en su resumen de medición.
        snap = self._payload(self._tool("get_revision", {
            "revision_id": self.rev1}))["revision"]
        self.assertGreater(snap["measurement"]["entity_count"], 0)
        totals = snap["measurement"]["totals"]
        self.assertGreater(totals["volume_certified"], 0.0)
        self.assertGreater(totals["face_area_net"], 0.0)

    def test_03_habitacion_matriz_completa(self):
        room_step = self.habitacion["executed"]["results"][0]["result"]
        self.assertEqual(room_step["tool"], "create_room")
        self.assertEqual(len(room_step["walls"]), 4)
        self.assertIsNotNone(room_step["floor"])
        self.assertTrue(room_step["manifold"])
        # los pasos 2 y 3 abrieron la puerta y la ventana en los muros
        # correctos del array (walls.0 y walls.2)
        door = self.habitacion["executed"]["results"][1]["result"]
        window = self.habitacion["executed"]["results"][2]["result"]
        self.assertEqual(door["opening_type"], "door")
        self.assertEqual(door["classification"], "wall")  # heredada
        self.assertEqual(window["opening_type"], "window")

    # ------------------------------------------------------------------
    # Historial de revisiones (§10)
    # ------------------------------------------------------------------

    def test_10_list_revisions_ordenado_y_persistido(self):
        listed = self._payload(self._tool("list_revisions"))
        ids = [r["revision_id"] for r in listed["revisions"]]
        self.assertEqual(ids, ["REV-0001", "REV-0002", "REV-0003",
                               "REV-0004"])
        self.assertEqual(listed["count"], 4)
        self.assertTrue(listed["store_dir"].startswith("/"), "ruta local")
        # la cuarta es la de SOLO mediciones: qto ausente y visible
        rev_med = [r for r in listed["revisions"]
                   if r["revision_id"] == "REV-0004"][0]
        self.assertIsNone(rev_med["qto"])
        # ...y NO es duplicado de REV-0002 (el hash difiere por el QTO)
        self.assertNotEqual(
            rev_med["provenance"]["revision_hash"],
            [r for r in listed["revisions"]
             if r["revision_id"] == "REV-0002"][0]["provenance"]
            ["revision_hash"])

    def test_11_archivo_de_revision_en_disco(self):
        """El almacén es evidencia en disco: el archivo existe y su hash
        de contenido es verificable desde fuera."""
        path = os.path.join(self.rev_dir, "REV-0002.json")
        self.assertTrue(os.path.exists(path), path)
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["revision_id"], "REV-0002")
        self.assertIn("embedded", data)
        # el hash del snapshot del archivo es EL MISMO que anuncia la
        # procedencia de la revisión (integridad del almacén en disco)
        self.assertEqual(
            data["provenance"]["hashes"]["snapshot_hash"],
            snapshot_hash(data["embedded"]["snapshot"]))
        self.assertEqual(data["name"], "Ampliación con forjado y estructura")

    def test_12_get_revision_detalle_publico(self):
        detail = self._payload(self._tool("get_revision", {
            "revision_id": "REV-0001"}))["revision"]
        self.assertEqual(detail["author"], "Estudio ARQ")
        self.assertIn("revision_hash", detail["provenance"])
        self.assertNotIn("embedded", detail)  # el snapshot no viaja
        self.assertTrue(detail["embedded_available"])

    def test_13_revision_duplicada_detectada(self):
        """Re-guardar el MISMO contenido avisa en lugar de fingir avance."""
        saved = self._payload(self._tool("save_revision", {
            "name": "Re-check tras el correo",
            "snapshot_id": self.snap2, "report_id": self.report2b}))
        self.assertEqual(saved["duplicate_of"], "REV-0003")
        self.assertIn("no cambió nada", saved["warning"])

    def test_14_comparar_consigo_misma_rechazada(self):
        error = self._error_text(self._tool("compare_revisions", {
            "old_revision_id": "REV-0001", "new_revision_id": "REV-0001"}))
        self.assertIn("DISTINTAS", error)

    # ------------------------------------------------------------------
    # Comparaciones: por partida, planta y zona
    # ------------------------------------------------------------------

    def test_20_comparacion_geometrica_por_planta_zona_partida(self):
        comparison = self._payload(self._tool("compare_revisions", {
            "old_revision_id": "REV-0001",
            "new_revision_id": "REV-0002"}))
        summary = comparison["summary"]
        self.assertFalse(summary["same_geometry"])
        # forjado (losa + 4 vigas) + 2 losas de la estructura de plantas
        # (los registros incluyen caras: el recuento es de nivel récord)
        self.assertGreater(summary["geometry_added"], 40)
        # HONESTIDAD DEL INFORME: entre estas revisiones se añadieron
        # losas y vigas pero NINGÚN muro → las partidas de ALBAÑILERIA
        # NO cambian. El informe lo dice así (changed vacío) en lugar
        # de inventar diferencias.
        partida_changes = comparison["partida_changes"]
        self.assertIsNotNone(partida_changes)
        self.assertEqual(partida_changes["changed"], [])
        self.assertGreater(partida_changes["unchanged_count"], 0)
        self.assertEqual(summary["partidas_changed"], 0)
        # por planta y zona, al nivel de PIEZA: la Terraza (forjado)
        # suma 5 piezas nuevas; T1/T2 una losa cada una
        zones = {(b["level"], b["zone"]): b
                 for b in comparison["by_level_zone"]}
        self.assertIn(("N1", "Terraza"), zones)
        terraza = zones[("N1", "Terraza")]
        self.assertEqual(terraza["pieces_added"], 5)
        self.assertGreater(terraza["volume_delta"], 0.0)
        self.assertIn(("T1", "(sin zona)"), zones)
        self.assertIn(("T2", "(sin zona)"), zones)
        self.assertEqual(zones[("T1", "(sin zona)")]["pieces_added"], 1)
        self.assertEqual(zones[("T2", "(sin zona)")]["pieces_added"], 1)
        # mismas reglas → sin cambios de reglas (comparación limpia)
        self.assertEqual(comparison["rule_changes"], [])

    def test_21_comparacion_atribuye_cambios_de_reglas(self):
        comparison = self._payload(self._tool("compare_revisions", {
            "old_revision_id": "REV-0002",
            "new_revision_id": "REV-0003"}))
        # MISMA geometría (mismo snapshot): todo el cambio es de reglas
        self.assertTrue(comparison["summary"]["same_geometry"])
        self.assertTrue(comparison["rule_changes"])
        self.assertTrue(any("params_hash" in c
                            for c in comparison["rule_changes"]))
        self.assertTrue(any("§8.7" in w for w in comparison["warnings"]))
        # la partida de mortero pasó de omitida a ejecutada
        changes = comparison["partida_changes"]
        mortar = {c["rule_id"]: c for c in changes["changed"]}.get(
            "mortar_volume")
        self.assertIsNotNone(mortar, "falta la partida de mortero")
        self.assertIsNone(mortar["old"])
        self.assertGreater(mortar["new"], 0.0)

    def test_22_comparacion_sin_qto_advierte(self):
        comparison = self._payload(self._tool("compare_revisions", {
            "old_revision_id": "REV-0002",
            "new_revision_id": "REV-0004"}))
        self.assertIsNone(comparison["partida_changes"])
        self.assertTrue(any("cantidades" in w
                            for w in comparison["warnings"]))

    def test_23_bases_distintas_no_comparables(self):
        # captura en pies → la revisión no es comparable con las de m
        snap_ft = self._payload(self._tool("capture_measurement_snapshot",
                                           {"unit": "ft"}))
        saved = self._payload(self._tool("save_revision", {
            "name": "En pies", "snapshot_id": snap_ft["snapshot_id"]}))
        error = self._error_text(self._tool("compare_revisions", {
            "old_revision_id": "REV-0001",
            "new_revision_id": saved["saved"]["revision_id"]}))
        self.assertIn("unit_base", error)

    # ------------------------------------------------------------------
    # Exportación de revisiones (política de archivos v1.6 + .md)
    # ------------------------------------------------------------------

    def test_30_exportar_comparacion_markdown_inline(self):
        exported = self._payload(self._tool("export_revision_report", {
            "format": "markdown",
            "old_revision_id": "REV-0001",
            "new_revision_id": "REV-0002"}))
        md = exported["content"]
        self.assertIn("Informe de cambios entre revisiones", md)
        self.assertIn("Cambios por partida", md)
        self.assertIn("Cambios por planta y zona", md)
        self.assertEqual(
            hashlib.sha256(exported["content"].encode()).hexdigest(),
            exported["sha256"])

    def test_31_exportar_comparacion_csv_y_json(self):
        csv_out = self._payload(self._tool("export_revision_report", {
            "format": "csv", "old_revision_id": "REV-0001",
            "new_revision_id": "REV-0002"}))
        self.assertIn("vista;clave", csv_out["content"])
        json_out = self._payload(self._tool("export_revision_report", {
            "format": "json", "old_revision_id": "REV-0001",
            "new_revision_id": "REV-0002"}))
        parsed = json.loads(json_out["content"])
        self.assertGreater(parsed["summary"]["geometry_added"], 40)
        zones = {(b["level"], b["zone"])
                 for b in parsed["by_level_zone"]}
        self.assertIn(("N1", "Terraza"), zones)

    def test_32_exportar_dossier_a_disco_con_politica(self):
        tmp = tempfile.mkdtemp(prefix="skmcp_rev_")
        path = os.path.join(tmp, "cambios.md")
        written = self._payload(self._tool("export_revision_report", {
            "format": "markdown", "revision_id": "REV-0002",
            "path": path}))
        self.assertEqual(written["write"]["bytes"], written["bytes"])
        with open(path, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("# Revisión REV-0002", content)
        # sobrescribir sin autorizar → rechazo limpio
        error = self._error_text(self._tool("export_revision_report", {
            "format": "markdown", "revision_id": "REV-0002",
            "path": path}))
        self.assertIn("overwrite", error.lower())
        overwritten = self._payload(self._tool("export_revision_report", {
            "format": "markdown", "revision_id": "REV-0002",
            "path": path, "overwrite": True}))
        self.assertEqual(overwritten["write"]["bytes"],
                         overwritten["bytes"])

    # ------------------------------------------------------------------
    # Asistente de documentación (§10)
    # ------------------------------------------------------------------

    def test_40_documentacion_del_proyecto(self):
        doc = self._payload(self._tool("generate_project_documentation", {
            "title": "Vivienda modelo — sobante v1.10",
            "author": "Estudio ARQ",
            "snapshot_id": self.snap2,
            "report_id": self.report2b}))
        md = doc["markdown"]
        for key in ("objeto", "modelo", "mediciones", "partidas",
                    "revisiones", "clasificacion", "auditoria",
                    "procedencia", "advertencias"):
            self.assertIn(key, doc["sections"], key)
        self.assertIn("Vivienda modelo", md)
        self.assertIn("REV-0001", md)          # historial incluido
        self.assertIn("albanileria", md)       # perfil citado
        self.assertIn("model_modified=no", md)  # auditoría de solo lectura
        # trazabilidad: el hash del snapshot viaja con el documento
        self.assertIn("measurement_hash", md)

    def test_41_documentacion_declarando_lo_faltante(self):
        doc = self._payload(self._tool("generate_project_documentation", {
            "title": "Mínimo"}))
        self.assertTrue(doc["warnings"])
        self.assertIn("No disponible", doc["markdown"])

    # ------------------------------------------------------------------
    # Interoperabilidad (§10): sin promesas BIM
    # ------------------------------------------------------------------

    def test_50_esquema_de_clasificacion_abierto(self):
        out = self._payload(self._tool("export_classification_schema", {
            "snapshot_id": self.snap2}))
        schema = out["schema"]
        self.assertEqual(len(schema["classes"]), 13)
        # el mapeo IFC4 viaja con su estado de validación EXPLÍCITO:
        # schema_validated (plan §5 ejecutado), nunca «validated» a secas
        self.assertTrue(all(c["ifc_candidate_status"] ==
                            "schema_validated"
                            for c in schema["classes"]))
        self.assertFalse(schema["ifc_research"]["validated"],
                         "el plan COMPLETO (paso 2: SketchUp Pro) "
                         "sigue pendiente")
        self.assertFalse(schema["ifc_research"]["roundtrip_tested"])
        self.assertEqual(
            schema["ifc_research"]["mapping_validation"]["level"],
            "schema")
        self.assertTrue(schema["observed"]["counts"])  # conteos del modelo
        self.assertIn("snapshot:", schema["observed"]["source"] or "")

    def test_51_estado_interop_honesto(self):
        status = self._payload(self._tool("get_interop_status"))
        self.assertIn("proven", status)
        self.assertIn("markdown", status["proven"]["revision_formats"])
        self.assertFalse(status["installation_dependent"]["verified_here"])
        # alcance exacto: schema_validated, pero sin flujo SketchUp Pro
        # ni roundtrip (plan §5 de docs/INTEROPERABILIDAD.md)
        self.assertEqual(status["research"]["ifc"]["status"],
                         "schema_validated")
        self.assertFalse(status["research"]["ifc"]
                         ["sketchup_pro_export_tested"])
        self.assertTrue(status["explicit_non_promises"])
        joined = " ".join(status["explicit_non_promises"])
        self.assertIn("BIM", joined)
        self.assertIn("roundtrip", joined)
        self.assertIn("SketchUp Pro", joined)

    # ------------------------------------------------------------------
    # Comparación de reglas (§10)
    # ------------------------------------------------------------------

    def test_60_compare_qto_profiles_iguales(self):
        diff = self._payload(self._tool("compare_qto_profiles", {
            "old_profile_id": "albanileria"}))
        self.assertTrue(diff["compatible"])
        self.assertEqual(diff["partidas"]["changed"], [])

    def test_61_compare_qto_profiles_con_cambios(self):
        alba = self._rules_profile("albanileria")
        alba["params"]["mortar_per_m2"]["value"] = 0.018
        alba["params"]["mortar_per_m2"]["source"] = "pliego revisado"
        diff = self._payload(self._tool("compare_qto_profiles", {
            "old_profile_id": "albanileria", "new_profile": alba}))
        params_changed = {c["param"]: c for c in diff["params"]["changed"]}
        self.assertIn("mortar_per_m2", params_changed)
        self.assertTrue(params_changed["mortar_per_m2"]["provenance_changed"])
        self.assertTrue(diff["markdown"].startswith("# Comparación"))

    def _rules_profile(self, profile_id):
        """Trae el perfil integrado COMPLETO para modificarlo inline."""
        return self._payload(self._tool("get_qto_profile", {
            "profile_id": profile_id}))

    # ------------------------------------------------------------------
    # Herramientas nuevas registradas en el servidor MCP
    # ------------------------------------------------------------------

    def test_70_once_herramientas_nuevas_registradas(self):
        result = self._rpc("tools/list", {})
        names = {t["name"] for t in result["result"]["tools"]}
        for tool in ("save_revision", "list_revisions", "get_revision",
                     "compare_revisions", "export_revision_report",
                     "compare_qto_profiles",
                     "list_construction_systems",
                     "build_construction_system",
                     "generate_project_documentation",
                     "export_classification_schema",
                     "get_interop_status"):
            self.assertIn(tool, names, tool)


if __name__ == "__main__":
    unittest.main()
