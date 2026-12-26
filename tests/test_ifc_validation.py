"""test_ifc_validation.py — Validación REAL del mapeo IFC4 (§5 de
docs/INTEROPERABILIDAD.md), v1.10.0.

Contrato bajo test:

- **Corpus de referencia (§5.1):** las 13 clases v1.7 construidas con
  herramientas MCP REALES sobre el mock (muro con aberturas incluidas,
  cubierta a dos aguas, columna circular, escalera maciza, habitación,
  retícula/niveles como datums...), con volúmenes CERTIFICADOS por el
  teorema de la divergencia del motor v1.7.
- **validate_ifc_mapping (ciclo MCP stdio completo):** genera un IFC4
  real con IfcOpenShell, lo reabre de forma independiente y las cinco
  verificaciones pasan (reglas EXPRESS, matriz 13/13 con
  PredefinedType, NetVolume vs certificado, agregación por
  IfcBuildingStorey, PSets de procedencia §8.1). El informe declara
  los desvíos y NO promete BIM: sketchup_pro_export_tested=false.
- **Determinismo (§8.6):** mismo corpus → mismos bytes (SHA-256
  reproducible); la EVIDENCIA versionada en
  tests/fixtures/ifc_validation/ se reproduce byte a byte con la
  misma versión de IfcOpenShell (receta:
  ``python tests/test_ifc_validation.py --regenerate-fixture``).
- **Anti-manipulación:** un NetVolume alterado en el archivo IFC se
  DETECTA (las cantidades re-leídas no cuadran con el snapshot).
- **Sin IfcOpenShell:** la disponibilidad responde con instrucciones;
  los tests de validación saltan limpiamente (la dependencia es
  opcional: el resto del proyecto no la exige, criterio §10).
"""

from __future__ import annotations

import json
import os
import shutil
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
FIXTURES_DIR = os.path.join(TESTS_DIR, "fixtures", "ifc_validation")
RUBY = os.environ.get("RUBY_BIN", "ruby")
MOCK_PORT = 9917
PYTHON = sys.executable

sys.path.insert(0, SERVER_DIR)
sys.path.insert(0, TESTS_DIR)
import sec_helper  # noqa: E402

from sketchup_mcp_server import ifc_validation as IV  # noqa: E402
from sketchup_mcp_server.interop import MAPPING_VALIDATION  # noqa: E402

IFC_AVAILABLE = IV.ifcopenshell is not None
skip_if_no_ifc = unittest.skipUnless(
    IFC_AVAILABLE,
    "IfcOpenShell no está instalado: dependencia opcional de la "
    "validación IFC (pip install 'sketchup-mcp-server[ifc]')")

# Las 13 clases del vocabulario v1.7 (espejo del contrato Ruby).
ALL_CLASSES = [
    "wall", "floor", "roof", "ceiling", "door", "window", "beam",
    "column", "slab", "staircase", "room", "furniture", "other",
]


def _fixture_report() -> dict:
    with open(os.path.join(FIXTURES_DIR, "validation_report.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def _wait_port(port: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port),
                                          timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"El puerto {port} no se abrió a tiempo.")


# ----------------------------------------------------------------------
# Corpus de referencia §5.1 (mismo para E2E y para regenerar evidencia)
# ----------------------------------------------------------------------

def corpus_calls() -> list[tuple[str, dict]]:
    """Secuencia ESTABLE de herramientas MCP que construye el corpus de
    las 13 clases. El orden es parte del contrato: determina ids y
    bytes del archivo de referencia (§8.6)."""
    lvl1 = "N1 (+0.00 m)"
    lvl2 = "N2 (+3.00 m)"
    calls: list[tuple[str, dict]] = [
        ("create_building_level",
         {"elevation": 0.0, "height": 3.0, "name": "N1", "unit": "m"}),
        ("create_building_level",
         {"elevation": 3.0, "height": 3.0, "name": "N2", "unit": "m"}),
        # datum 'other' (retícula, include=false)
        ("create_grid", {"origin": [0, 0, 0], "cols": 3, "rows": 3,
                         "col_spacing": 4.0, "row_spacing": 4.0,
                         "name": "Retícula", "level": lvl1,
                         "unit": "m"}),
        # muro 5×3×0.15 (certificado 2,25 m³ menos aberturas)
        ("create_wall", {"origin": [0, 0, 0], "length": 5.0,
                         "height": 3.0, "thickness": 0.15,
                         "direction": "x", "name": "Muro fachada",
                         "level": lvl1, "zone": "Zona A",
                         "system": "bloque", "unit": "m"}),
    ]
    return calls


def corpus_openings() -> list[tuple[str, dict]]:
    """Aberturas del muro (§6: ventanas primero, puerta al final). Van
    aparte porque cada una referencia el muro recreado anterior. Los
    marcadores HEREDAN level/zone del muro (comportamiento del plugin,
    parte del contrato v1.9)."""
    return [
        ("create_opening", {"entity_id": "WALL_REF", "opening_type":
                            "window", "width": 1.0, "height": 1.2,
                            "sill": 0.9, "offset": 1.0, "unit": "m"}),
        ("create_opening", {"entity_id": "WALL_REF", "opening_type":
                            "door", "width": 0.9, "height": 2.1,
                            "centered": True, "unit": "m"}),
    ]


def corpus_rest() -> list[tuple[str, dict]]:
    """Resto del corpus (suelo, techo, losa, viga, columna, escalera,
    cubierta, habitación, mobiliario y su reclasificación)."""
    lvl1 = "N1 (+0.00 m)"
    lvl2 = "N2 (+3.00 m)"
    return [
        ("create_floor", {"origin": [0, 0, -0.025], "width": 6.0,
                          "depth": 5.0, "thickness": 0.025,
                          "name": "Suelo N1", "level": lvl1,
                          "zone": "Zona A", "system": "hormigón",
                          "unit": "m"}),
        # techo: losa reclasificada como ceiling (sin herramienta
        # específica: reclasificar es parte del contrato v1.7)
        ("create_slab", {"origin": [0, 0, 3.0], "width": 6.0,
                         "depth": 5.0, "thickness": 0.025,
                         "name": "Techo N1", "level": lvl1,
                         "zone": "Zona A", "system": "pladur",
                         "unit": "m"}),
        ("classify_entity", {"entity_id": "CEILING_REF",
                             "classification": "ceiling",
                             "level": lvl1, "zone": "Zona A",
                             "source": "manual"}),
        ("create_slab", {"origin": [0, 0, 3.0], "width": 6.0,
                         "depth": 5.0, "thickness": 0.2,
                         "name": "Losa N1", "level": lvl1,
                         "zone": "Zona A", "system": "hormigón",
                         "unit": "m"}),
        ("create_beam", {"origin": [0, -0.3, 3.2], "length": 6.0,
                         "width": 0.2, "height": 0.3, "direction": "x",
                         "name": "Viga V-1", "level": lvl1,
                         "zone": "Zona A", "system": "hormigón",
                         "unit": "m"}),
        ("create_column", {"origin": [5.5, 4.5, 3.0], "width": 0.15,
                           "depth": 0.15, "height": 3.0,
                           "shape": "circular", "radius": 0.12,
                           "segments": 24, "name": "Columna C-1",
                           "level": lvl2, "zone": "Zona B",
                           "system": "hormigón", "unit": "m"}),
        ("create_staircase", {"origin": [1, -2, 0], "width": 1.0,
                              "total_rise": 3.0, "steps": 8,
                              "step_run": 0.4, "direction": "y",
                              "name": "Escalera", "level": lvl1,
                              "zone": "Zona A", "system": "hormigón",
                              "unit": "m"}),
        ("create_roof", {"origin": [-0.3, -0.3, 6.0], "width": 6.6,
                         "depth": 5.6, "roof_type": "gable",
                         "height": 1.5, "overhang": 0,
                         "name": "Cubierta", "level": lvl2,
                         "zone": "Zona A", "system": "teja",
                         "unit": "m"}),
        ("create_room", {"origin": [8, 0, 3.0], "width": 4.0,
                         "depth": 3.5, "height": 2.5,
                         "wall_thickness": 0.125,
                         "floor_thickness": 0.025,
                         "name": "Habitación N2", "level": lvl2,
                         "zone": "Zona B", "system": "drywall",
                         "unit": "m"}),
        ("create_slab", {"origin": [8.4, 0.5, 3.03], "width": 1.2,
                         "depth": 0.8, "thickness": 0.75,
                         "name": "Mesa de trabajo", "level": lvl2,
                         "zone": "Zona B", "system": "madera",
                         "unit": "m"}),
        ("classify_entity", {"entity_id": "FURNITURE_REF",
                             "classification": "furniture",
                             "level": lvl2, "zone": "Zona B",
                             "source": "manual"}),
        ("set_entity_metadata", {"entity_id": "FURNITURE_REF",
                                 "metadata": {"material": "madera"}}),
    ]


class CorpusClient:
    """Ciclo MCP stdio completo sobre el mock (patrón de los E2E del
    proyecto): la validación pasa por las herramientas REALES."""

    def __init__(self) -> None:
        self.sec_dir = sec_helper.prepare_security_env("ifc")
        self.proc_mock = subprocess.Popen(
            [RUBY, os.path.join(TESTS_DIR, "sketchup_mock.rb"),
             str(MOCK_PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        _wait_port(MOCK_PORT)
        sec_helper.default_credentials(self.sec_dir)
        env = dict(os.environ)
        env["SKETCHUP_MCP_PORT"] = str(MOCK_PORT)
        env["PYTHONPATH"] = SERVER_DIR
        self.proc_mcp = subprocess.Popen(
            [PYTHON, "-m", "sketchup_mcp_server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, env=env, bufsize=1)
        self._next_id = 0
        self.rpc("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "test-ifc-validation",
                           "version": "1.10.0"}})
        self.rpc("notifications/initialized")

    def close(self) -> None:
        if self.proc_mcp.poll() is None:
            self.proc_mcp.stdin.close()
            try:
                self.proc_mcp.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc_mcp.kill()
        self.proc_mcp.stdout.close()
        if self.proc_mock.poll() is None:
            self.proc_mock.send_signal(signal.SIGINT)
            try:
                self.proc_mock.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc_mock.kill()

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc_mcp.stdin.write(json.dumps(msg) + "\n")
        self.proc_mcp.stdin.flush()
        while True:
            line = self.proc_mcp.stdout.readline()
            if not line:
                raise RuntimeError("El servidor MCP cerró la conexión.")
            data = json.loads(line)
            if data.get("id") == self._next_id:
                return data

    def tool(self, name: str, arguments: dict | None = None) -> dict:
        return self.rpc("tools/call", {"name": name,
                                       "arguments": arguments or {}})

    def payload(self, result: dict) -> dict:
        assert "result" in result, result
        assert not result["result"].get("isError"), result
        return json.loads(result["result"]["content"][0]["text"])


def build_reference_corpus(client: CorpusClient) -> None:
    """Construye el corpus §5.1 con herramientas MCP reales."""
    wall_id = None
    for name, args in corpus_calls():
        result = client.payload(client.tool(name, args))
        if name == "create_wall":
            wall_id = result["entity"]["id"]
    # aberturas encadenadas: cada create_opening recrea el muro (§6:
    # ventanas primero, puerta al final)
    assert wall_id is not None
    for name, args in corpus_openings():
        args = dict(args)
        if args.get("entity_id") == "WALL_REF":
            args["entity_id"] = wall_id
        result = client.payload(client.tool(name, args))
        wall_id = result["entity"]["id"]
    ceiling_id = None
    furniture_id = None
    for name, args in corpus_rest():
        args = dict(args)
        if name == "create_slab":
            result = client.payload(client.tool(name, args))
            if args.get("name") == "Techo N1":
                ceiling_id = result["entity"]["id"]
            elif args.get("name") == "Mesa de trabajo":
                furniture_id = result["entity"]["id"]
            continue
        if args.get("entity_id") == "CEILING_REF":
            assert ceiling_id is not None, "Techo N1 debe crearse antes"
            args["entity_id"] = ceiling_id
        elif args.get("entity_id") == "FURNITURE_REF":
            assert furniture_id is not None, \
                "Mesa de trabajo debe crearse antes"
            args["entity_id"] = furniture_id
        client.payload(client.tool(name, args))


# ----------------------------------------------------------------------
# 1. Disponibilidad y contrato del estado (sin IfcOpenShell también)
# ----------------------------------------------------------------------

class TestDisponibilidadYContrato(unittest.TestCase):

    def test_disponibilidad_accionable(self):
        availability = IV.ifc_availability()
        self.assertIn("available", availability)
        if availability["available"]:
            self.assertEqual(availability["schema"], "IFC4")
            self.assertTrue(availability["version"])
        else:
            self.assertIn("install", availability)
            self.assertIn("ifcopenshell", availability["install"])

    def test_estado_interop_declara_alcance_exacto(self):
        from sketchup_mcp_server.interop import interop_status
        status = interop_status()
        ifc = status["research"]["ifc"]
        self.assertEqual(ifc["status"], "schema_validated")
        self.assertFalse(ifc["validated"], "el plan completo NO está "
                                        "validado (falta SketchUp Pro)")
        self.assertFalse(ifc["sketchup_pro_export_tested"])
        self.assertEqual(ifc["candidate_status"], "schema_validated")
        self.assertEqual(ifc["mapping_validation"]["status"], "validated")
        self.assertEqual(ifc["mapping_validation"]["level"], "schema")

    def test_evidencia_versionada_existe_y_cuadra(self):
        """El corpus de referencia y su informe están en el repositorio
        (§5.4) y el SHA-256 del informe coincide con el archivo."""
        ifc_path = os.path.join(FIXTURES_DIR, "reference_corpus.ifc")
        self.assertTrue(os.path.isfile(ifc_path),
                        f"falta la evidencia {ifc_path}")
        report = _fixture_report()
        self.assertEqual(report["verdict"], "validated")
        self.assertEqual(report["corpus"]["classes_passed"], 13)
        self.assertFalse(report["sketchup_pro_export_tested"])
        self.assertFalse(report["bim_promise"])
        with open(ifc_path, "rb") as fh:
            import hashlib
            sha = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(sha, report["ifc"]["sha256"])

    def test_mapping_validation_no_promete_bim(self):
        self.assertFalse(MAPPING_VALIDATION["sketchup_pro_export_tested"])
        self.assertFalse(MAPPING_VALIDATION["bim_promise"])
        self.assertIn("docs/INTEROPERABILIDAD.md §5",
                      MAPPING_VALIDATION["plan"])
        for check in MAPPING_VALIDATION["checks_passed"]:
            self.assertGreaterEqual(len(check), 8)


# ----------------------------------------------------------------------
# 2. Unitaria con snapshot sintético (requiere IfcOpenShell)
# ----------------------------------------------------------------------

def _synthetic_snapshot() -> dict:
    """Snapshot mínimo con 4 clases y volúmenes certificados
    declarados (representa la salida del motor v1.7; los E2E prueban el
    motor real)."""
    def record(eid, name, cls, level, volume, bbox, include=True):
        metrics = []
        if volume is not None:
            metrics.append({"metric": "volume", "value": volume,
                            "unit": "m3", "value_internal": volume,
                            "internal_unit": "in3",
                            "method": "divergence_closed_shell",
                            "status": "measured", "confidence": "verified",
                            "rule_id": None, "warnings": []})
        if bbox is not None:
            for key, value in zip(("bbox_width", "bbox_depth",
                                   "bbox_height"), bbox):
                metrics.append({"metric": key, "value": value,
                                "unit": "m", "value_internal": value,
                                "internal_unit": "in",
                                "status": "measured",
                                "confidence": "verified"})
        return {
            "entity": {"type": "group", "id": eid, "name": name,
                       "persistent_id": f"pid-{eid}",
                       "instance_path": []},
            "name": name, "type": "group", "layer": "Layer0",
            "hidden": False, "classification": cls,
            "metadata": {"classification": cls, "discipline": None,
                         "level": level, "zone": "Zona A",
                         "system": "bloque", "include": include,
                         "review_state": "confirmed",
                         "source": "manual",
                         "classified_at": "2026-12-26T00:00:00Z"},
            "metrics": metrics, "closed_shell": volume is not None,
        }
    entities = [
        record(1001, "Muro sintético", "wall", "N1 (+0.00 m)",
               2.25, (5.0, 0.15, 3.0)),
        record(1002, "Losa sintética", "slab", "N1 (+0.00 m)",
               6.0, (4.0, 5.0, 0.3)),
        record(1003, "Habitación sintética", "room", "N1 (+0.00 m)",
               None, (4.0, 3.5, 2.5), include=False),
        record(1004, "Puerta marcador", "door", "N1 (+0.00 m)",
               None, (0.9, 0.0, 2.1), include=False),
        record(1005, "Viga sintética", "beam", "N2 (+3.00 m)",
               0.36, (6.0, 0.2, 0.3)),
    ]
    return {
        "snapshot_id": "snap-synth", "captured_at": "2026-12-26T00:00:00Z",
        "unit_base": "m", "include_hidden": False,
        "plugin_version": "1.10.0",
        "measurements": {"totals": {"volume": 8.61},
                         "by_classification": [
                             {"classification": cls, "area": 0,
                              "volume": 0, "count": 1}
                             for cls in ("wall", "slab", "beam")],
                         "warnings": []},
        "entities": entities, "entity_count": len(entities),
        "truncated": False, "warnings": [], "qto_context": {},
    }


@skip_if_no_ifc
class TestUnitariaSintetica(unittest.TestCase):

    def setUp(self):
        self.workdir = tempfile.mkdtemp(prefix="skmcp-ifc-unit-")
        self.addCleanup(shutil.rmtree, self.workdir, ignore_errors=True)

    def test_validacion_completa_pasa(self):
        report = IV.run_ifc_validation(_synthetic_snapshot(), self.workdir)
        self.assertEqual(report["verdict"], "validated")
        checks = report["checks"]
        self.assertTrue(checks["schema_validation"]["passed"])
        self.assertEqual(checks["schema_validation"]["error_count"], 0)
        self.assertEqual(checks["entity_matrix"]["classes_expected"], 5)
        self.assertEqual(checks["entity_matrix"]["classes_passed"], 5)
        self.assertEqual(checks["quantities"]["compared"], 3)
        self.assertEqual(checks["quantities"]["mismatch_count"], 0)
        self.assertTrue(checks["spatial_aggregation"]["passed"])
        self.assertTrue(checks["property_sets"]["passed"])
        self.assertEqual(len(checks["spatial_aggregation"]["storeys"]), 2)
        # desvíos declarados siempre visibles
        self.assertTrue(report["declared_differences"])
        self.assertFalse(report["sketchup_pro_export_tested"])

    def test_determinismo_de_bytes(self):
        r1 = IV.run_ifc_validation(_synthetic_snapshot(),
                                    os.path.join(self.workdir, "a"))
        r2 = IV.run_ifc_validation(_synthetic_snapshot(),
                                    os.path.join(self.workdir, "b"))
        self.assertEqual(r1["ifc"]["sha256"], r2["ifc"]["sha256"])
        self.assertEqual(r1["content_hash"], r2["content_hash"])
        # un cambio de contenido cambia el hash
        changed = _synthetic_snapshot()
        changed["entities"][0]["metrics"][0]["value"] = 2.5
        r3 = IV.run_ifc_validation(changed, os.path.join(self.workdir, "c"))
        self.assertNotEqual(r1["ifc"]["sha256"], r3["ifc"]["sha256"])

    def test_manipulacion_de_cantidades_detectada(self):
        report = IV.run_ifc_validation(_synthetic_snapshot(), self.workdir)
        ifc_path = report["ifc"]["path"]
        tampered = os.path.join(self.workdir, "tampered.ifc")
        import ifcopenshell
        file = ifcopenshell.open(ifc_path)
        for quantity in file.by_type("IfcQuantityVolume"):
            quantity[3] = float(quantity[3]) * 1.05  # ±5 %: fuera de 1e-9
        file.write(tampered)
        generated = IV.generate_reference_ifc(_synthetic_snapshot(),
                                              os.path.join(self.workdir,
                                                           "gen.ifc"))
        checks = IV.verify_reference_ifc(tampered, _synthetic_snapshot(),
                                         generated)
        self.assertFalse(checks["quantities"]["passed"])
        self.assertGreater(checks["quantities"]["mismatch_count"], 0)

    def test_base_no_metrica_rechazada(self):
        snapshot = _synthetic_snapshot()
        snapshot["unit_base"] = "in"
        with self.assertRaises(ValueError):
            IV.generate_reference_ifc(
                snapshot, os.path.join(self.workdir, "x.ifc"))

    def test_sin_entidades_clasificadas_rechazado(self):
        snapshot = _synthetic_snapshot()
        snapshot["entities"] = [
            {"entity": {"type": "edge", "id": 1}, "metrics": []}]
        with self.assertRaises(ValueError):
            IV.generate_reference_ifc(
                snapshot, os.path.join(self.workdir, "y.ifc"))

    def test_vocabulario_de_cantidades_contra_plantillas_oficiales(self):
        """Cada Qto_* usado existe, aplica a la entidad y sus
        propiedades son nombres reales de la plantilla IFC4."""
        self.assertEqual(IV._validate_qto_config(), [])


# ----------------------------------------------------------------------
# 3. E2E: corpus §5.1 por MCP + validate_ifc_mapping (§5.2-5.4)
# ----------------------------------------------------------------------

@skip_if_no_ifc
class TestCorpusReferenciaE2E(unittest.TestCase):

    client: CorpusClient | None = None
    report: dict | None = None

    @classmethod
    def setUpClass(cls):
        cls.client = CorpusClient()
        try:
            build_reference_corpus(cls.client)
            cls.report = cls.client.payload(cls.client.tool(
                "validate_ifc_mapping", {}))
        except Exception:
            cls.client.close()
            cls.client = None
            raise

    @classmethod
    def tearDownClass(cls):
        if cls.client is not None:
            cls.client.close()

    def test_01_herramienta_registrada(self):
        listing = self.client.rpc("tools/list", {})
        names = [t["name"] for t in listing["result"]["tools"]]
        self.assertIn("validate_ifc_mapping", names)

    def test_02_veredicto_validado_con_13_clases(self):
        report = self.report
        self.assertEqual(report["verdict"], "validated")
        self.assertEqual(report["mapping_level"], "schema")
        self.assertEqual(report["corpus"]["classes_passed"], 13)
        self.assertEqual(report["corpus"]["classes_expected"], 13)
        self.assertEqual(sorted(report["corpus"]["classes"]),
                         sorted(ALL_CLASSES))
        matrix = report["checks"]["entity_matrix"]["matrix"]
        for cls in ALL_CLASSES:
            self.assertEqual(matrix[cls]["expected"],
                             matrix[cls]["found"], cls)
            self.assertTrue(matrix[cls]["passed"], cls)
        self.assertEqual(matrix["floor"]["predefined_type"], "FLOOR")
        self.assertTrue(matrix["floor"]["predefined_passed"])
        self.assertEqual(matrix["ceiling"]["predefined_type"], "CEILING")
        self.assertTrue(matrix["ceiling"]["predefined_passed"])

    def test_03_cinco_verificaciones_y_desvios(self):
        checks = self.report["checks"]
        for name in ("schema_validation", "entity_matrix", "quantities",
                     "spatial_aggregation", "property_sets"):
            self.assertTrue(checks[name]["passed"], name)
        self.assertEqual(checks["schema_validation"]["error_count"], 0)
        self.assertGreaterEqual(checks["quantities"]["compared"], 14)
        self.assertEqual(checks["quantities"]["mismatch_count"], 0)
        self.assertGreaterEqual(len(checks["spatial_aggregation"]
                                    ["storeys"]), 2)
        self.assertFalse(self.report["sketchup_pro_export_tested"])
        self.assertFalse(self.report["bim_promise"])
        self.assertTrue(self.report["declared_differences"])
        # sin output_path: sin rutas internas en la respuesta
        self.assertNotIn("path", self.report["ifc"])
        self.assertIn("sha256", self.report["ifc"])

    def test_04_evidencia_reproducible_byte_a_byte(self):
        """El archivo generado en vivo coincide con la evidencia
        versionada (misma versión de IfcOpenShell). Con otra versión se
        exige que la validación siga pasando (test 03) y se declara la
        deriva de bytes."""
        fixture = _fixture_report()
        if IV.IFCOPENSHELL_VERSION != fixture["ifc"]["generator"].split()[-1]:
            self.skipTest(
                f"versión IfcOpenShell {IV.IFCOPENSHELL_VERSION} != "
                f"de la evidencia {fixture['ifc']['generator']}: "
                "reproducibilidad de bytes garantizada solo por versión")
        self.assertEqual(self.report["ifc"]["sha256"],
                         fixture["ifc"]["sha256"])

    def test_05_escritura_del_ifc_con_politica_de_archivos(self):
        out_dir = tempfile.mkdtemp(prefix="skmcp-ifc-out-")
        self.addCleanup(shutil.rmtree, out_dir, ignore_errors=True)
        path = os.path.join(out_dir, "referencia.ifc")
        report = self.client.payload(self.client.tool(
            "validate_ifc_mapping", {"output_path": path}))
        self.assertTrue(report["write"]["ok"], report.get("write"))
        self.assertEqual(report["write"]["format"], "ifc")
        with open(path, encoding="utf-8") as fh:
            header = fh.read(1500)
        self.assertIn("ISO-10303-21", header)
        self.assertIn("FILE_SCHEMA(('IFC4')", header)
        # sobrescribir sin autorizar → rechazo limpio, sin romper el
        # informe de validación
        blocked = self.client.payload(self.client.tool(
            "validate_ifc_mapping", {"output_path": path}))
        self.assertFalse(blocked["write"]["ok"])
        self.assertIn("overwrite", blocked["write"]["error"].lower())
        self.assertEqual(blocked["verdict"], "validated")
        overwritten = self.client.payload(self.client.tool(
            "validate_ifc_mapping", {"output_path": path,
                                     "overwrite": True}))
        self.assertTrue(overwritten["write"]["ok"])

    def test_06_escritura_auditada(self):
        audit = self.client.payload(self.client.tool("get_audit_log", {
            "event": "report.write", "limit": 20}))
        self.assertTrue(audit["chain_valid"])
        ifc_writes = [e for e in audit.get("events", [])
                     if str(e.get("data", {}).get("format")) == "ifc"]
        self.assertGreaterEqual(len(ifc_writes), 1,
                                "la escritura del .ifc queda auditada")


# ----------------------------------------------------------------------
# Receta de regeneración de la evidencia (documentada en
# docs/INTEROPERABILIDAD.md §5.1):
#   python tests/test_ifc_validation.py --regenerate-fixture
# ----------------------------------------------------------------------

def regenerate_reference_fixture() -> int:
    client = CorpusClient()
    try:
        build_reference_corpus(client)
        out_dir = tempfile.mkdtemp(prefix="skmcp-ifc-fix-")
        path = os.path.join(out_dir, "reference_corpus.ifc")
        report = client.payload(client.tool("validate_ifc_mapping",
                                           {"output_path": path}))
        if report.get("write", {}).get("ok") is False:
            raise SystemExit(f"la escritura falló: {report['write']}")
        # Evidencia versionada: sin rutas de la máquina que la generó
        # (queda la canónica del repositorio; el SHA-256 identifica los
        # bytes, no la localización).
        report.pop("write", None)
        report["ifc"]["path"] = "tests/fixtures/ifc_validation/" \
                                "reference_corpus.ifc"
        os.makedirs(FIXTURES_DIR, exist_ok=True)
        shutil.copy(path, os.path.join(FIXTURES_DIR,
                                      "reference_corpus.ifc"))
        with open(os.path.join(FIXTURES_DIR, "validation_report.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False,
                     sort_keys=True)
        print("veredicto:", report["verdict"])
        print("clases:", report["corpus"]["classes_passed"], "/",
              report["corpus"]["classes_expected"])
        print("sha256:", report["ifc"]["sha256"])
        print("evidencia regenerada en", FIXTURES_DIR)
        return 0 if report["verdict"] == "validated" else 1
    finally:
        client.close()


if __name__ == "__main__":
    if "--regenerate-fixture" in sys.argv:
        raise SystemExit(regenerate_reference_fixture())
    unittest.main()
