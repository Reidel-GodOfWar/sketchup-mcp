"""tools_revisions.py — Herramientas MCP de revisiones (v1.10.0).

Seis herramientas (ROADMAP §10) sobre el almacén persistente de
`qto_revisions`. La cadena profesional completa:

    capturar/medir (v1.7) → ejecutar partidas (v1.8) →
    save_revision (persiste snapshot+informe con hashes) →
    [trabajar el modelo] → save_revision (nueva) →
    compare_revisions (cambios por planta/zona/partida) →
    export_revision_report (informe Markdown/JSON/CSV auditable).

Los snapshots y los informes de la sesión v1.8 son VOLÁTILES (LRU de
20 en memoria); las revisiones PERSISTEN en disco local y son
reproducibles sin el modelo vivo. `save_revision` acepta los
identificadores de la sesión o captura al vuelo.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from .bridge import BridgeError, bridge
from .core import mcp, measurement_base
from .qto_compare import (
    compare_profiles,
    profile_changes_markdown,
)
from .qto_engine import QtoError
from .qto_profiles import builtin_index
from .qto_revisions import (
    RevisionError,
    RevisionStore,
    build_revision,
    compare_revisions as _compare_revisions_fn,
    comparison_csv,
    comparison_markdown,
    revision_markdown,
    _classification_rows,
)
from .tools_qto import (
    _capture_snapshot,
    _get_report,
    _get_snapshot,
    _resolve_profile,
    _utc_now,
)

# Un único almacén por proceso; el directorio se resuelve en la primera
# escritura (variable de entorno SKETCHUP_MCP_REVISIONS_DIR o perfil
# local del usuario).
_STORE = RevisionStore()


def _strip_embedded(revision: dict[str, Any]) -> dict[str, Any]:
    """Copia pública de la revisión (sin el snapshot incrustado, que
    puede pesar megas; compare_revisions la lee del almacén)."""
    out = dict(revision)
    out.pop("embedded", None)
    out["embedded_available"] = True  # el almacén la conserva completa
    return out


@mcp.tool
def save_revision(
    name: str,
    description: str | None = None,
    author: str | None = None,
    snapshot_id: str | None = None,
    report_id: str | None = None,
    unit: str | None = None,
    include_hidden: bool = False,
) -> dict[str, Any]:
    """Guarda una REVISIÓN persistente del estado de mediciones y
    cantidades del proyecto (paso de 'trabajo terminado').

    Incrusta el snapshot de medición completo y (opcionalmente) el
    informe de cantidades con sus hashes de reproducibilidad: la
    revisión sobrevive al reinicio del servidor y se puede comparar
    con revisiones futuras sin el modelo abierto. Si detecta que el
    contenido es IDÉNTICO a una revisión previa (mismo hash), lo
    reporta como `duplicate_of` en lugar de fingir un avance.

    Args:
        name: Nombre corto de la revisión (p. ej. 'Sobante N1 ante
            cliente').
        description: Notas de qué representa esta revisión.
        author: Autor (documentación del historial).
        snapshot_id: Snapshot registrado (capture_measurement_snapshot
            o run_quantity_takeoff). Si se omite, se captura al vuelo.
        report_id: Informe registrado por run_quantity_takeoff; si se
            omite, la revisión es solo de mediciones.
        unit: Base de la captura al vuelo (m, cm, mm, ft, in).
        include_hidden: Incluir entidades ocultas en la captura al vuelo.
    """
    if not name or not name.strip():
        raise QtoError("La revisión necesita un nombre (name) no vacío.")
    if snapshot_id is not None:
        snapshot = _get_snapshot(snapshot_id)
    else:
        measurement_base(unit)  # valida antes de capturar
        snapshot = _capture_snapshot(unit, include_hidden)
    report = _get_report(report_id) if report_id is not None else None
    if report is not None:
        # La revisión debe saber de QUÉ snapshot salió el informe.
        if report.get("snapshot_id") not in (None, snapshot.get("snapshot_id")):
            raise QtoError(
                f"El informe '{report_id}' corresponde al snapshot "
                f"'{report.get('snapshot_id')}' y la revisión usa "
                f"'{snapshot.get('snapshot_id')}': pásale el snapshot "
                "correcto para no mezclar estados."
            )
    model_title = None
    model_stats_error = None
    try:
        stats = bridge.call("get_model_stats", {})
        model_title = stats.get("title") if isinstance(stats, dict) else None
    except BridgeError as exc:
        model_stats_error = str(exc)
    revision = build_revision(name, snapshot, report,
                              description=description, author=author,
                              model_title=model_title)
    saved = _STORE.save(revision, created_at=_utc_now())
    stored = saved["revision"]
    result: dict[str, Any] = {
        "saved": _strip_embedded(stored),
        "store_dir": str(_STORE.dir),
    }
    if saved["duplicate_of"]:
        result["duplicate_of"] = saved["duplicate_of"]
        result["warning"] = (
            f"el contenido coincide EXACTAMENTE con la revisión "
            f"'{saved['duplicate_of']}' (mismo hash): no cambió nada "
            "entre ambas; esta revisión registra el momento, no un "
            "cambio."
        )
    if model_stats_error:
        result["warnings"] = [
            f"model_stats_unavailable: {model_stats_error} (la revisión "
            "se guardó sin título del modelo)"]
    return result


@mcp.tool
def list_revisions() -> dict[str, Any]:
    """Lista las revisiones guardadas en el almacén persistente.

    Devuelve, por revisión: identificador, secuencia, nombre, autor,
    fecha, modelo, resumen de medición (base, entidades, totales) y
    resumen de cantidades (perfil, partidas), más los hashes de
    reproducibilidad. Las ilegibles (corruptas o manipuladas) se
    señalan con `unreadable: true` — no se ocultan.
    """
    revisions = _STORE.list_summaries()
    return {"revisions": revisions, "count": len(revisions),
            "store_dir": str(_STORE.dir)}


@mcp.tool
def get_revision(revision_id: str) -> dict[str, Any]:
    """Recupera una revisión guardada (detalle completo público).

    Devuelve identidad, modelo, resumen de medición y de cantidades y
    TODOS los hashes de procedencia. El snapshot/incrustado no viaja en
    la respuesta (puede pesar mucho): compare_revisions y
    export_revision_report lo leen del almacén.

    Args:
        revision_id: Identificador de la revisión (REV-0001...).
    """
    revision = _STORE.get(revision_id)
    return {"revision": _strip_embedded(revision)}


@mcp.tool
def compare_revisions(old_revision_id: str,
                      new_revision_id: str) -> dict[str, Any]:
    """Compara dos revisiones: informe de cambios por PLANTA, ZONA y
    PARTIDA (§10), con atribución explícita de los cambios de reglas.

    Devuelve:
    - ``model_changes``: entidades nuevas/eliminadas/modificadas y
      totales (heredado de §8.7, misma base de unidades exigida).
    - ``partida_changes``: partidas añadidas/eliminadas/cambiadas con
      diferencias absolutas y porcentuales.
    - ``by_level_zone``: cambios agregados por planta y zona (altas,
      bajas, modificadas y deltas de área/volumen/longitud).
    - ``rule_changes``: si el perfil o los parámetros cambiaron entre
      revisiones, se lista ANTES de interpretar el resto.

    Args:
        old_revision_id: Revisión de referencia.
        new_revision_id: Revisión nueva.
    """
    if old_revision_id == new_revision_id:
        raise RevisionError(
            "Compara dos revisiones DISTINTAS: si buscas certificar que "
            "nada cambió, guarda una nueva y compárala con la anterior.")
    old = _STORE.get(old_revision_id)
    new = _STORE.get(new_revision_id)
    return _compare_revisions_fn(old, new)


@mcp.tool
def export_revision_report(
    format: str,
    revision_id: str | None = None,
    old_revision_id: str | None = None,
    new_revision_id: str | None = None,
    path: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Exporta una revisión o una comparación a Markdown, JSON o CSV.

    Sin `path` devuelve el contenido inline con su SHA-256; con `path`
    lo escribe el PLUGIN dentro de las raíces de exportación (política
    de archivos v1.6: raíces autorizadas, anti traversal/symlinks,
    sobrescritura solo con overwrite=true y permiso files.overwrite) y
    queda AUDITADO.

    Args:
        format: markdown | json | csv.
        revision_id: Dossier de UNA revisión (estado, contenido y
            procedencia).
        old_revision_id: Con new_revision_id: informe de cambios entre
            ambas (plantas/zonas/partidas).
        new_revision_id: Revisión nueva de la comparación.
        path: Ruta de destino (dentro de las raíces de exportación).
        overwrite: Autorizar la sobrescritura si el archivo existe.
    """
    fmt = format.lower().strip()
    if fmt not in ("markdown", "json", "csv"):
        raise QtoError("Formato inválido. Usa markdown, json o csv")
    if revision_id is None and (old_revision_id is None
                                or new_revision_id is None):
        raise QtoError(
            "Falta el objeto: pasa 'revision_id' (dossier de una "
            "revisión) o 'old_revision_id'+'new_revision_id' (informe "
            "de cambios)."
        )
    if revision_id is not None:
        revision = _STORE.get(revision_id)
        if fmt == "markdown":
            content = revision_markdown(revision)
        elif fmt == "json":
            content = json.dumps(revision, sort_keys=True,
                                 ensure_ascii=False, indent=1)
        else:
            content = _revision_dossier_csv(revision)
        provenance = revision.get("provenance") or {}
    else:
        old = _STORE.get(old_revision_id or "")
        new = _STORE.get(new_revision_id or "")
        comparison = _compare_revisions_fn(old, new)
        if fmt == "markdown":
            content = comparison_markdown(comparison)
        elif fmt == "json":
            content = json.dumps(comparison, sort_keys=True,
                                 ensure_ascii=False, indent=1)
        else:
            content = comparison_csv(comparison)
        provenance = {
            "old_revision": (comparison.get("old_revision") or {})
            .get("revision_hash"),
            "new_revision": (comparison.get("new_revision") or {})
            .get("revision_hash"),
        }
    payload = content.encode("utf-8")
    sha256 = hashlib.sha256(payload).hexdigest()
    result: dict[str, Any] = {
        "format": fmt,
        "bytes": len(payload),
        "sha256": sha256,
        "provenance": provenance,
    }
    if path is not None:
        ext = "md" if fmt == "markdown" else fmt
        written = bridge.call("write_report_file", {
            "path": path, "format": ext, "overwrite": overwrite,
            "content": content,
        })
        result["write"] = written
        return result
    result["content"] = content
    return result


def _revision_dossier_csv(revision: dict[str, Any]) -> str:
    """CSV resumido de una revisión (identidad + totales)."""
    measurement = revision.get("measurement") or {}
    rows = [["campo", "valor"]]
    rows.append(["revision_id", revision.get("revision_id")])
    rows.append(["name", revision.get("name")])
    rows.append(["created_at", revision.get("created_at")])
    rows.append(["unit_base", measurement.get("unit_base")])
    rows.append(["entity_count", measurement.get("entity_count")])
    rows.append(["revision_hash",
                 (revision.get("provenance") or {}).get("revision_hash")])
    for metric, value in sorted((measurement.get("totals") or {}).items()):
        rows.append([f"total_{metric}", value])
    for cls, value in _classification_rows(
            measurement.get("by_classification")):
        rows.append([f"area_{cls}", value])
    out = []
    for row in rows:
        cells = []
        for cell in row:
            if cell is None:
                cells.append("")
            elif isinstance(cell, float):
                cells.append(f"{cell:.9f}".rstrip("0").rstrip("."))
            else:
                text = str(cell)
                if ";" in text or '"' in text or "\n" in text:
                    text = '"' + text.replace('"', '""') + '"'
                cells.append(text)
        out.append(";".join(cells))
    return "\n".join(out) + "\n"


@mcp.tool
def compare_qto_profiles(old_profile_id: str,
                         old_version: str | None = None,
                         new_profile_id: str | None = None,
                         new_version: str | None = None,
                         new_profile: dict[str, Any] | None = None
                         ) -> dict[str, Any]:
    """Compara dos revisiones de REGLAS de cantidades (perfiles).

    Reporta partidas añadidas/eliminadas/cambiadas (fórmula, unidad,
    tipo), parámetros con cambios de valor O DE PROCEDENCIA (fuente,
    autor, fecha: §8.1) y si un informe ejecutado con la revisión
    antigua puede re-ejecutarse con la nueva (`compatible`).

    Args:
        old_profile_id: Perfil de referencia (integrado o de usuario).
        old_version: Versión exacta (por defecto la última disponible).
        new_profile_id: Perfil nuevo; por defecto el MISMO id que el
            antiguo (comparación entre versiones).
        new_version: Versión nueva.
        new_profile: Alternativa: el perfil nuevo pasado inline (p. ej.
            uno que aún no has creado con create_qto_profile).
    """
    old = _resolve_profile(old_profile_id, old_version)
    new_id = new_profile_id or old_profile_id
    if new_profile is not None:
        new = new_profile
    else:
        new = _resolve_profile(new_id, new_version)
    diff = compare_profiles(old, new)
    diff["markdown"] = profile_changes_markdown(diff)
    diff["available_profiles"] = builtin_index()
    return diff
