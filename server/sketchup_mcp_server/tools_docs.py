"""tools_docs.py — Documentación de proyecto e interoperabilidad (v1.10.0).

Cuatro herramientas (ROADMAP §10):

- ``generate_project_documentation``: el ASISTENTE. Recopila del
  modelo y de los registros de la sesión (mediciones, partidas,
  auditoría, revisiones) y compone con doc_engine un informe Markdown
  reproducible. Recopilar es fallar con mensajes claros: una fuente
  ausente no aborta el documento, se declara (nada se inventa).
- ``export_classification_schema``: diccionario de datos ABIERTO de la
  clasificación v1.7 (interop.py) con el estado de validación IFC
  explícito por clase (schema_validated a nivel de esquema).
- ``get_interop_status``: qué es PROBADO, qué depende de la
  instalación de SketchUp y qué es INVESTIGACIÓN (sin promesas BIM).
- ``validate_ifc_mapping``: ejecuta el plan §5 de
  docs/INTEROPERABILIDAD.md sobre el modelo VIVO (snapshot → IFC4 por
  IfcOpenShell → lectura independiente → informe con desvíos).
"""

from __future__ import annotations

import tempfile
from typing import Any

from .bridge import BridgeError, bridge
from .core import mcp
from .doc_engine import assemble_documentation
from .ifc_validation import ifc_availability, run_ifc_validation
from .interop import classification_schema, interop_status
from .tools_qto import _capture_snapshot, _get_report, _get_snapshot, _utc_now
from .tools_revisions import _STORE
from .qto_engine import snapshot_hash


@mcp.tool
def generate_project_documentation(
    title: str | None = None,
    author: str | None = None,
    description: str | None = None,
    snapshot_id: str | None = None,
    report_id: str | None = None,
    include_audit: bool = True,
) -> dict[str, Any]:
    """Genera la DOCUMENTACIÓN del proyecto (informe Markdown
    reproducible que ensambla el estado real del modelo, las
    mediciones, las partidas, la auditoría y el historial de
    revisiones).

    Cada sección cita su fuente; lo que falta se declara «No
    disponible» con la forma de conseguirlo — el asistente redacta,
    nunca inventa datos. Devuelve ``markdown`` completo, las
    ``sections`` por separado y las ``warnings``.

    Args:
        title: Título del documento (por defecto el del modelo).
        author: Autor declarado para el documento.
        description: Párrafo de alcance (quédalo para el objeto).
        snapshot_id: Snapshot registrado para las mediciones; si se
            omite se captura el modelo al vuelo.
        report_id: Informe de cantidades registrado
            (run_quantity_takeoff) para la sección de partidas.
        include_audit: Ejecutar validate_model (solo lectura) para la
            sección de auditoría.
    """
    # -- estado del modelo --------------------------------------------
    model: dict[str, Any] | None = None
    model_error = None
    try:
        model = bridge.call("get_model_stats", {})
    except BridgeError as exc:
        model_error = str(exc)

    # -- mediciones ----------------------------------------------------
    measurements: dict[str, Any] | None = None
    measurement_hash: str | None = None
    measurement_source = "get_model_measurements al vuelo (sin hash: " \
        "pasa snapshot_id para reproducibilidad completa)"
    if snapshot_id is not None:
        snapshot = _get_snapshot(snapshot_id)
        measurements = snapshot.get("measurements")
        measurement_hash = snapshot_hash(snapshot)
        measurement_source = f"snapshot:{snapshot.get('snapshot_id')}"
    else:
        try:
            measurements = bridge.call("get_model_measurements",
                                       {"unit": "m"})
        except BridgeError as exc:
            model_error = f"{model_error}; get_model_measurements: {exc}" \
                if model_error else str(exc)

    # -- partidas ------------------------------------------------------
    report: dict[str, Any] | None = None
    report_provenance: dict[str, Any] | None = None
    if report_id is not None:
        report = _get_report(report_id)
        repro = report.get("reproducibility") or {}
        report_provenance = {
            "report_id": report.get("report_id"),
            "profile_hash": repro.get("profile_hash"),
            "params_hash": repro.get("params_hash"),
        }

    # -- auditoría (solo lectura) --------------------------------------
    audit: dict[str, Any] | None = None
    if include_audit:
        try:
            audit = bridge.call("validate_model", {})
        except BridgeError as exc:
            model_error = f"{model_error}; validate_model: {exc}" \
                if model_error else str(exc)

    # -- revisiones ------------------------------------------------------
    revisions = _STORE.list_summaries()

    # -- clasificación ----------------------------------------------------
    schema = classification_schema(
        observed=_observed_counts(
            (measurements or {}).get("by_classification")),
        source=measurement_source)

    parts: dict[str, Any] = {
        "title": title or (model or {}).get("title") or "Proyecto SketchUp",
        "author": author,
        "date": _utc_now(),
        "description": description,
        "model": model,
        "measurements": measurements,
        "qto_report": report,
        "audit": audit,
        "revisions": revisions,
        "classification_schema": schema,
        "provenance": {
            "measurement_hash": measurement_hash,
            "report": report_provenance,
            "plugin_version": (measurements or {}).get("provenance", {}) \
            .get("plugin"),
        },
        "limits": [],
    }
    if model_error:
        parts["limits"].append(f"fuentes_no_disponibles: {model_error}")
    if measurements and (measurements.get("truncated")):
        parts["limits"].append(
            "mediciones truncadas por paginación: el modelo supera el "
            "límite de registros por snapshot")
    document = assemble_documentation(parts)
    return document


@mcp.tool
def export_classification_schema(
    snapshot_id: str | None = None) -> dict[str, Any]:
    """Exporta el DICCIONARIO DE DATOS de la clasificación v1.7 como
    esquema JSON abierto (interoperabilidad sin servicios externos).

    Incluye: las 13 clases con definición bilingüe, los campos de
    metadatos con tipos, los conteos observados (opcional) y el mapeo
    IFC4 por clase con su estado de validación EXPLÍCITO —
    ``schema_validated`` desde la ejecución del plan §5 (validado a
    nivel de esquema IFC4 con lector independiente; el flujo SketchUp
    Pro sigue sin probar): no es una promesa de compatibilidad BIM
    (docs/INTEROPERABILIDAD.md).

    Args:
        snapshot_id: Snapshot registrado; sus conteos por clase se
            añaden como «observed» con trazabilidad de la fuente.
    """
    observed: dict[str, int] | None = None
    source = None
    if snapshot_id is not None:
        snapshot = _get_snapshot(snapshot_id)
        observed = _observed_counts(
            (snapshot.get("measurements") or {})
            .get("by_classification"))
        source = f"snapshot:{snapshot.get('snapshot_id')}"
    schema = classification_schema(observed=observed, source=source)
    return {"schema": schema}


def _observed_counts(by_classification: Any) -> dict[str, int]:
    """Conteos por clase desde by_classification del plugin (LISTA de
    {classification, area, volume, count}; también acepta un dict)."""
    counts: dict[str, int] = {}
    if isinstance(by_classification, dict):
        return {str(k): int(v) if isinstance(v, (int, float)) else 0
                for k, v in by_classification.items()}
    for row in by_classification or []:
        if isinstance(row, dict):
            cls = str(row.get("classification") or "other")
            count = row.get("count")
            counts[cls] = counts.get(cls, 0) + (
                int(count) if isinstance(count, (int, float)) else 0)
    return counts


@mcp.tool
def get_interop_status() -> dict[str, Any]:
    """Estado HONESTO de la interoperabilidad del proyecto.

    Tres niveles separados: capacidades PROBADAS (con pruebas:
    CSV/JSON/XLSX, revisiones Markdown/JSON/CSV, diccionario de
    clasificación, validación del mapeo IFC a nivel de esquema),
    capacidades DEPENDIENTES DE LA INSTALACIÓN (el exportador .ifc de
    SketchUp Pro: no probado aquí) e INVESTIGACIÓN con alcance
    preciso (mapeo schema_validated; flujo SketchUp Pro sin validar).
    """
    return interop_status()


@mcp.tool
def validate_ifc_mapping(
    snapshot_id: str | None = None,
    output_path: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Valida el MAPEO clase→IFC4 del modelo vivo ejecutando el plan
    §5 de docs/INTEROPERABILIDAD.md (con el alcance declarado allí):

    captura un snapshot de medición v1.7 (volúmenes certificados),
    genera un archivo IFC4 real con IfcOpenShell (implementación
    open-source del estándar), lo reabre de forma independiente y
    verifica: matriz de entidades por clase, PredefinedType,
    NetVolume frente al volumen certificado, agregación por
    IfcBuildingStorey y conservación de los property sets de
    procedencia §8.1, además de las reglas EXPRESS de IFC4.

    ALCANCE HONESTO: esto valida el MAPEO a nivel de esquema IFC4; el
    exportador de SketchUp Pro (paso 2 del plan) sigue SIN probar y no
    se promete roundtrip BIM. IfcOpenShell es opcional: si no está
    instalado, la respuesta indica cómo instalarlo sin errores
    crípticos.

    Args:
        snapshot_id: Snapshot registrado en base métrica 'm'; si se
            omite, se captura el modelo al vuelo.
        output_path: Ruta (dentro de las raíces de exportación) donde
            escribir el ``.ifc`` de referencia con la política de
            archivos v1.6 y auditoría; sin ella, el SHA-256 del
            archivo queda en el informe.
        overwrite: Autorizar la sobrescritura del archivo existente.
    """
    availability = ifc_availability()
    if not availability.get("available"):
        return {
            "available": False,
            "reason": availability["reason"],
            "install": availability["install"],
            "hint": "la validación IFC es opcional y local; el resto "
                    "del proyecto funciona sin ella",
        }
    if snapshot_id is not None:
        snapshot = _get_snapshot(snapshot_id)
    else:
        snapshot = _capture_snapshot("m", include_hidden=False)
    if snapshot.get("unit_base") != "m":
        return {
            "available": True,
            "error": "el snapshot debe estar en base métrica 'm' "
                     f"(recibido: {snapshot.get('unit_base')!r}); "
                     "captúralo de nuevo con unit='m'",
        }
    with tempfile.TemporaryDirectory(prefix="skmcp-ifc-") as workdir:
        report = run_ifc_validation(snapshot, workdir)
        if output_path is not None:
            ifc_path = report["ifc"]["path"]
            content = open(ifc_path, encoding="utf-8").read()
            try:
                written = bridge.call("write_report_file", {
                    "path": output_path, "format": "ifc",
                    "content": content, "overwrite": overwrite})
            except BridgeError as exc:
                report["write"] = {"ok": False, "error": str(exc)}
            else:
                report["write"] = {"ok": True, **written}
        # el informe lleva la ruta temporal de trabajo; se elimina para
        # no filtrar rutas internas (el SHA-256 queda para reproducir)
        report["ifc"] = {
            k: v for k, v in report["ifc"].items() if k != "path"}
        if output_path is None:
            report["ifc"]["inline_hint"] = (
                "sin output_path el archivo vive solo durante la "
                "llamada; su SHA-256 queda en el informe para "
                "reproducirlo")
        return report
