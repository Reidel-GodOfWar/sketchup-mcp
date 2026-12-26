"""tools_docs.py — Documentación de proyecto e interoperabilidad (v1.10.0).

Tres herramientas (ROADMAP §10):

- ``generate_project_documentation``: el ASISTENTE. Recopila del
  modelo y de los registros de la sesión (mediciones, partidas,
  auditoría, revisiones) y compone con doc_engine un informe Markdown
  reproducible. Recopilar es fallar con mensajes claros: una fuente
  ausente no aborta el documento, se declara (nada se inventa).
- ``export_classification_schema``: diccionario de datos ABIERTO de la
  clasificación v1.7 (interop.py) con las candidaturas IFC
  etiquetadas como investigación no validada.
- ``get_interop_status``: qué es PROBADO, qué depende de la
  instalación de SketchUp y qué es INVESTIGACIÓN (sin promesas BIM).
"""

from __future__ import annotations

from typing import Any

from .bridge import BridgeError, bridge
from .core import mcp
from .doc_engine import assemble_documentation
from .interop import classification_schema, interop_status
from .tools_qto import _get_report, _get_snapshot, _utc_now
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
    metadatos con tipos, los conteos observados (opcional) y la
    candidatura IFC4 por clase —etiquetada explícitamente como
    ``unvalidated``: es investigación documentada, no una promesa de
    compatibilidad BIM (docs/INTEROPERABILIDAD.md).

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
    clasificación), capacidades DEPENDIENTES DE LA INSTALACIÓN (el
    exportador .ifc de SketchUp Pro: no probado aquí) e INVESTIGACIÓN
    (mapeo clase→IFC4 como candidatura NO validada; sin promesas BIM
    antes de validar con lectores reales).
    """
    return interop_status()
