"""test_qto_revisions.py — Tests unitarios del historial de revisiones
(v1.10.0).

Cubre el contrato §10 de Professional Workflow:

- Almacén persistente: guardado/listado/lectura con verificación de
  integridad (hash de contenido), escritura atómica, duplicados por
  hash, archivos corruptos SEÑALADOS (no ocultos).
- Determinismo de revision_hash: identidad (nombre/autor/fecha) fuera
  del contenido → misma captura + mismas reglas = mismo hash.
- Comparación por partida/planta/zona con atribución de cambios de
  reglas (§8.7 heredado) y guardas de comparabilidad (bases distintas,
  include_hidden, truncados).
- Informes Markdown/CSV reproducibles.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "server"))

from sketchup_mcp_server.qto_engine import run_takeoff  # noqa: E402
from sketchup_mcp_server.qto_revisions import (  # noqa: E402
    RevisionError,
    RevisionStore,
    build_revision,
    comparison_csv,
    comparison_markdown,
    compare_revisions,
    diff_partidas,
    entity_changes_by_level_zone,
    revision_markdown,
)


# ----------------------------------------------------------------------
# Fábricas sintéticas (mismas convenciones que test_qto_engine)
# ----------------------------------------------------------------------

def group(id_, pid, name, cls, metrics, **meta):
    metadata = {"level": "N1", "zone": "Salón",
                "source": "tool:create_wall",
                "review_state": "confirmed"}
    metadata.update(meta)
    return {
        "entity": {"id": id_, "persistent_id": pid, "instance_path": []},
        "name": name, "type": "group", "layer": "N1 (+0.00 m)",
        "hidden": False, "classification": cls, "metadata": metadata,
        "metrics": [{"metric": k, "value": v, "unit": "m"}
                    for k, v in metrics.items()],
    }


def make_snapshot(entities, snap_id="snap-0001", totals=None, base="m"):
    return {
        "snapshot_id": snap_id, "captured_at": "2026-12-26T00:00:00Z",
        "unit_base": base, "include_hidden": False,
        "plugin_version": "1.10.0",
        "measurements": {
            "totals": totals or {"area_net": sum(
                m["value"] for e in entities
                for m in e["metrics"] if m["metric"] == "area_net")},
            "counts": {"groups": len(entities)},
            "by_classification": {},
            "warnings": [],
        },
        "entities": entities, "entity_count": len(entities),
        "truncated": False, "warnings": [], "qto_context": {},
    }


PROFILE = {
    "profile_id": "prueba_rev", "name": "Prueba revisiones",
    "version": "1.0.0", "author": "test", "created_at": "2026-12-26",
    "quantity_base": "m",
    "params": {"consumo": {"value": 18.0, "unit": "kg/m2",
                             "type": "number",
                             "source": "test", "author": "t",
                             "date": "2026-12-26", "notes": ""}},
    "partidas": [
        {"rule_id": "revoco_muros", "name": "Revoco muros",
         "unit": "kg", "quantity_type": "estimated", "round_to": 0.001,
         "formula": {"op": "mul",
                     "args": [{"metric": "area_net",
                               "classification": "wall"},
                              {"param": "consumo"}]}},
    ],
}


def make_report(snapshot):
    report = run_takeoff(PROFILE, snapshot)
    report["report_id"] = "qto-test"
    report["snapshot_id"] = snapshot["snapshot_id"]
    return report


class TestAlmacen(unittest.TestCase):
    """Persistencia, integridad, duplicados y formato del almacén."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="rev-")
        self.store = RevisionStore(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _save(self, name="R1", entities=None):
        snapshot = make_snapshot(entities or [
            group(1, "p1", "Muro A", "wall", {"area_net": 12.0})])
        revision = build_revision(name, snapshot, make_report(snapshot))
        return self.store.save(revision, created_at="2026-12-26T10:00:00Z")

    def test_guardar_listar_leer(self):
        saved = self._save()["revision"]
        summaries = self.store.list_summaries()
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["revision_id"], "REV-0001")
        loaded = self.store.get("REV-0001")
        self.assertEqual(loaded["name"], "R1")
        self.assertEqual(
            loaded["provenance"]["revision_hash"],
            saved["provenance"]["revision_hash"])
        self.assertIn("embedded", loaded)  # incrustado persiste COMPLETO
        self.assertEqual(loaded["measurement"]["entity_count"], 1)

    def test_secuencia_incremental(self):
        self._save("R1")
        saved2 = self._save("R2")["revision"]
        self.assertEqual(saved2["revision_id"], "REV-0002")
        self.assertEqual(saved2["sequence"], 2)
        self.assertEqual(len(self.store.list_summaries()), 2)

    def test_duplicado_por_hash(self):
        self._save("Primera")
        result = self._save("Segunda")  # mismo contenido exacto
        self.assertEqual(result["duplicate_of"], "REV-0001")

    def test_nombre_no_afecta_hash(self):
        """Identidad fuera del contenido (§10: comparable y
        reproducible): dos revisiones del mismo estado con nombres
        distintos → mismo revision_hash → duplicado detectado."""
        r1 = self._save("Cliente")["revision"]
        r2 = self._save("Interna")["revision"]
        self.assertNotEqual(r1["name"], r2["name"])
        self.assertEqual(r1["provenance"]["revision_hash"],
                         r2["provenance"]["revision_hash"])

    def test_contenido_distinto_no_duplica(self):
        self._save("R1", entities=[
            group(1, "p1", "Muro A", "wall", {"area_net": 12.0})])
        r2 = self._save("R2", entities=[
            group(1, "p1", "Muro A", "wall", {"area_net": 13.0})])
        self.assertIsNone(r2["duplicate_of"])

    def test_corrupta_rechazada(self):
        self._save()
        path = os.path.join(self.dir, "REV-0001.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["measurement"]["totals"]["area_net"] = 999.0  # manipulación
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        with self.assertRaises(RevisionError):
            self.store.get("REV-0001")

    def test_corrupta_listada_no_oculta(self):
        self._save()
        with open(os.path.join(self.dir, "REV-0001.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{json roto")
        summaries = self.store.list_summaries()
        self.assertEqual(len(summaries), 1)
        self.assertTrue(summaries[0].get("unreadable"))

    def test_id_invalido_rechazado(self):
        with self.assertRaises(RevisionError):
            self.store.get("../../etc/passwd")

    def test_inexistente_error_claro(self):
        with self.assertRaises(RevisionError) as ctx:
            self.store.get("REV-0999")
        self.assertIn("list_revisions", str(ctx.exception))

    def test_escritura_atomica(self):
        """Después de guardar no quedan temporales .tmp."""
        self._save()
        leftovers = [f for f in os.listdir(self.dir)
                     if f.startswith(".rev-")]
        self.assertEqual(leftovers, [])


class TestComparacion(unittest.TestCase):
    """compare_revisions: partida/planta/zona y atribución §8.7."""

    def setUp(self):
        self.entities_v1 = [
            group(1, "p1", "Muro A", "wall", {"area_net": 12.0,
                                               "volume": 1.8}),
            group(2, "p2", "Muro B", "wall", {"area_net": 8.0}),
        ]
        self.entities_v2 = [
            group(1, "p1", "Muro A", "wall", {"area_net": 10.0,
                                               "volume": 1.5}),
            group(2, "p2", "Muro B", "wall", {"area_net": 8.0}),
            group(3, "p3", "Suelo", "floor", {"area_net": 20.0},
                  level="N1", zone="Salón"),
        ]
        self.snap1 = make_snapshot(self.entities_v1, "snap-0001")
        self.snap2 = make_snapshot(self.entities_v2, "snap-0002")
        self.rev1 = build_revision("V1", self.snap1,
                                   make_report(self.snap1))
        self.rev2 = build_revision("V2", self.snap2,
                                   make_report(self.snap2))
        self.rev1.update(revision_id="REV-0001", sequence=1,
                         created_at="2026-12-26T10:00:00Z")
        self.rev2.update(revision_id="REV-0002", sequence=2,
                         created_at="2026-12-26T11:00:00Z")

    def test_cambios_por_partida(self):
        comparison = compare_revisions(self.rev1, self.rev2)
        partida_changes = comparison["partida_changes"]
        self.assertIsNotNone(partida_changes)
        changed = {c["rule_id"]: c for c in partida_changes["changed"]}
        self.assertIn("revoco_muros", changed)
        # La regla multiplica el área de MUROS por el consumo (kg/m²):
        # el muro A pasó de 12 a 10 m² y el suelo nuevo es 'floor', que
        # no alimenta la partida (filtro por clasificación).
        expected = abs((10.0 + 8.0) * 18.0 - (12.0 + 8.0) * 18.0)
        self.assertAlmostEqual(changed["revoco_muros"]["abs"], expected)
        self.assertGreater(changed["revoco_muros"]["abs"], 0.0)
        self.assertIsNotNone(changed["revoco_muros"]["pct"])

    def test_cambios_por_planta_zona(self):
        comparison = compare_revisions(self.rev1, self.rev2)
        buckets = comparison["by_level_zone"]
        salón = [b for b in buckets if b["zone"] == "Salón"
                 and b["level"] == "N1"]
        self.assertEqual(len(salón), 1)
        bucket = salón[0]
        self.assertEqual(bucket["pieces_added"], 1)     # el suelo
        self.assertEqual(bucket["pieces_changed"], 1)   # el muro A
        self.assertAlmostEqual(bucket["area_net_delta"],
                               20.0 + (10.0 - 12.0))

    def test_misma_geometria(self):
        rev_b = build_revision("V1b", self.snap1)
        rev_b.update(revision_id="REV-0002", sequence=2,
                     created_at="2026-12-26T12:00:00Z")
        comparison = compare_revisions(self.rev1, rev_b)
        self.assertTrue(comparison["summary"]["same_geometry"])
        self.assertEqual(comparison["summary"]["geometry_changed"], 0)
        self.assertEqual(comparison["by_level_zone"], [])

    def test_atribucion_de_reglas(self):
        """Cambiar parámetros entre revisiones → rule_changes no vacío
        y advertencia explícita (no se disfraza de geometría)."""
        profile2 = json.loads(json.dumps(PROFILE))
        profile2["params"]["consumo"]["value"] = 5.0  # otra fuente
        snapshot = self.snap2
        report2 = run_takeoff(profile2, snapshot)
        report2["report_id"] = "qto-2"
        report2["snapshot_id"] = snapshot["snapshot_id"]
        rev2b = build_revision("V2b", snapshot, report2)
        rev2b.update(revision_id="REV-0003", sequence=3,
                     created_at="2026-12-26T13:00:00Z")
        comparison = compare_revisions(self.rev2, rev2b)
        self.assertTrue(comparison["rule_changes"])
        self.assertTrue(any("params_hash" in c
                            for c in comparison["rule_changes"]))
        self.assertTrue(any("§8.7" in w for w in comparison["warnings"]))

    def test_bases_distintas_no_comparables(self):
        snap_ft = make_snapshot(self.entities_v1, "snap-0003", base="ft")
        rev_ft = build_revision("V-ft", snap_ft)
        rev_ft.update(revision_id="REV-0003", sequence=3,
                     created_at="2026-12-26T14:00:00Z")
        with self.assertRaises(RevisionError) as ctx:
            compare_revisions(self.rev1, rev_ft)
        self.assertIn("unit_base", str(ctx.exception))

    def test_include_hidden_distinto_advierte(self):
        snap_h = make_snapshot(self.entities_v1, "snap-0004")
        snap_h["include_hidden"] = True
        rev_h = build_revision("V-h", snap_h)
        rev_h.update(revision_id="REV-0004", sequence=4,
                     created_at="2026-12-26T15:00:00Z")
        comparison = compare_revisions(self.rev1, rev_h)
        self.assertTrue(any("include_hidden" in w
                            for w in comparison["warnings"]))

    def test_revision_sin_qto_advierte(self):
        rev_med = build_revision("V-med", self.snap2)  # sin informe
        rev_med.update(revision_id="REV-0005", sequence=5,
                       created_at="2026-12-26T16:00:00Z")
        comparison = compare_revisions(self.rev1, rev_med)
        self.assertIsNone(comparison["partida_changes"])
        self.assertTrue(any("partidas" in w or "cantidades" in w
                             for w in comparison["warnings"]))

    def test_resumen_conteo(self):
        comparison = compare_revisions(self.rev1, self.rev2)
        summary = comparison["summary"]
        self.assertEqual(summary["geometry_added"], 1)
        self.assertEqual(summary["geometry_changed"], 1)
        self.assertEqual(summary["geometry_removed"], 0)
        self.assertEqual(summary["partidas_added"], 0)
        self.assertEqual(summary["partidas_changed"], 1)

    def test_entidad_eliminada(self):
        entities = [group(1, "p1", "Muro A", "wall", {"area_net": 12.0})]
        snap3 = make_snapshot(entities, "snap-0006")
        rev3 = build_revision("V3", snap3, make_report(snap3))
        rev3.update(revision_id="REV-0006", sequence=6,
                   created_at="2026-12-26T17:00:00Z")
        comparison = compare_revisions(self.rev2, rev3)
        self.assertEqual(comparison["summary"]["geometry_removed"], 2)
        bucket = comparison["by_level_zone"][0]
        self.assertEqual(bucket["pieces_removed"], 2)
        self.assertAlmostEqual(bucket["area_net_delta"],
                               -(8.0 + 20.0) - 10.0 + 12.0
                               - 0.0, delta=1e-6)

    def test_diff_partidas_none_sin_informes(self):
        self.assertIsNone(diff_partidas(None, {"partidas": []}))
        self.assertIsNone(diff_partidas({"partidas": []}, None))

    def test_partida_omitida_como_ausente(self):
        r_old = {"partidas": [
            {"rule_id": "a", "name": "A", "value": None,
             "unit": "m2", "quantity_type": "derived",
             "status": "skipped", "omitted": True},
            {"rule_id": "b", "name": "B", "value": 3.0, "unit": "m2",
             "quantity_type": "derived", "status": "ok"}]}
        r_new = {"partidas": [
            {"rule_id": "a", "name": "A", "value": 2.0, "unit": "m2",
             "quantity_type": "derived", "status": "ok"},
            {"rule_id": "b", "name": "B", "value": 3.0, "unit": "m2",
             "quantity_type": "derived", "status": "ok"}]}
        diff = diff_partidas(r_old, r_new)
        self.assertEqual(diff["changed"][0]["rule_id"], "a")
        self.assertIn("skipped", diff["changed"][0]["status_change"])
        self.assertEqual(diff["unchanged_count"], 1)

    def test_reclasificacion_por_planta(self):
        """Cambiar solo la planta de una entidad cuenta como cambio."""
        entities_a = [group(1, "p1", "Muro", "wall", {"area_net": 5.0})]
        entities_b = [group(1, "p1", "Muro", "wall", {"area_net": 5.0},
                            level="N2")]
        sa = make_snapshot(entities_a, "snap-0007")
        sb = make_snapshot(entities_b, "snap-0008")
        result = entity_changes_by_level_zone(sa, sb)
        changed = [b for b in result if b["pieces_changed"]]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["level"], "N2")


class TestInformes(unittest.TestCase):
    """Markdown y CSV: reproducibles y sin datos inventados."""

    def setUp(self):
        entities = [
            group(1, "p1", "Muro A", "wall", {"area_net": 12.0}),
            group(2, "p2", "Muro B", "wall", {"area_net": 8.0,
                                              "volume": 1.2}),
        ]
        self.snap = make_snapshot(entities, "snap-0001",
                                  totals={"area_net": 20.0, "volume": 1.2})
        self.rev = build_revision("Sobante N1", self.snap,
                                  make_report(self.snap),
                                  description="Entrega interina",
                                  author="Estudio")
        self.rev.update(revision_id="REV-0001", sequence=1,
                        created_at="2026-12-26T10:00:00Z")

    def test_markdown_dossier(self):
        md = revision_markdown(self.rev)
        self.assertIn("# Revisión REV-0001", md)
        self.assertIn("Sobante N1", md)
        self.assertIn("Estudio", md)
        self.assertIn("Entrega interina", md)
        self.assertIn("Totales del modelo", md)
        self.assertIn("area_net", md)
        self.assertIn("Cantidades", md)
        self.assertIn("prueba_rev", md)

    def test_markdown_sin_qto_declarado(self):
        rev = build_revision("Solo mediciones", self.snap)
        rev.update(revision_id="REV-0002", sequence=2,
                   created_at="2026-12-26T11:00:00Z")
        md = revision_markdown(rev)
        self.assertIn("sin informe de cantidades", md)

    def test_markdown_comparacion(self):
        entities2 = [group(1, "p1", "Muro A", "wall", {"area_net": 9.0}),
                     group(2, "p2", "Muro B", "wall", {"area_net": 8.0,
                                                       "volume": 1.2})]
        snap2 = make_snapshot(entities2, "snap-0002",
                              totals={"area_net": 17.0, "volume": 1.2})
        rev2 = build_revision("Post-cambio", snap2, make_report(snap2))
        rev2.update(revision_id="REV-0002", sequence=2,
                    created_at="2026-12-26T12:00:00Z")
        comparison = compare_revisions(self.rev, rev2)
        md = comparison_markdown(comparison)
        self.assertIn("Informe de cambios entre revisiones", md)
        self.assertIn("Cambios por partida", md)
        self.assertIn("revoco_muros", md)
        self.assertIn("Cambios por planta y zona", md)
        self.assertIn("Totales del modelo", md)
        self.assertIn("Resumen", md)

    def test_markdown_comparacion_con_reglas_primero(self):
        profile2 = json.loads(json.dumps(PROFILE))
        profile2["params"]["consumo"]["value"] = 6.0
        entities2 = [group(1, "p1", "Muro A", "wall", {"area_net": 12.0}),
                     group(2, "p2", "Muro B", "wall", {"area_net": 8.0,
                                                       "volume": 1.2})]
        snap2 = make_snapshot(entities2, "snap-0002",
                              totals={"area_net": 20.0, "volume": 1.2})
        report2 = run_takeoff(profile2, snap2)
        report2["report_id"] = "qto-2"
        report2["snapshot_id"] = snap2["snapshot_id"]
        rev2 = build_revision("Reglas nuevas", snap2, report2)
        rev2.update(revision_id="REV-0002", sequence=2,
                    created_at="2026-12-26T12:00:00Z")
        md = comparison_markdown(compare_revisions(self.rev, rev2))
        rule_pos = md.index("Cambios de reglas")
        partida_pos = md.index("Cambios por partida")
        self.assertLess(rule_pos, partida_pos)  # reglas ANTES de leer

    def test_csv_estable(self):
        entities2 = [group(1, "p1", "Muro A", "wall", {"area_net": 9.0}),
                     group(2, "p2", "Muro B", "wall", {"area_net": 8.0,
                                                       "volume": 1.2})]
        snap2 = make_snapshot(entities2, "snap-0002",
                              totals={"area_net": 17.0, "volume": 1.2})
        rev2 = build_revision("Post-cambio", snap2, make_report(snap2))
        rev2.update(revision_id="REV-0002", sequence=2,
                    created_at="2026-12-26T12:00:00Z")
        comparison = compare_revisions(self.rev, rev2)
        csv1 = comparison_csv(comparison)
        csv2 = comparison_csv(compare_revisions(self.rev, rev2))
        self.assertEqual(csv1, csv2)  # determinista
        self.assertIn("vista;clave", csv1)
        self.assertIn("partida", csv1)


class TestDirectorioPorEntorno(unittest.TestCase):
    """SKETCHUP_MCP_REVISIONS_DIR decide el almacén (criterio §10:
    operación local, sin servicio externo)."""

    def test_variable_entorno(self):
        from sketchup_mcp_server import qto_revisions
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("SKETCHUP_MCP_REVISIONS_DIR")
            os.environ["SKETCHUP_MCP_REVISIONS_DIR"] = tmp
            try:
                self.assertEqual(str(qto_revisions.revisions_dir()), tmp)
            finally:
                if old is None:
                    os.environ.pop("SKETCHUP_MCP_REVISIONS_DIR", None)
                else:
                    os.environ["SKETCHUP_MCP_REVISIONS_DIR"] = old


if __name__ == "__main__":
    unittest.main()
