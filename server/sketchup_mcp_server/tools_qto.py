"""tools_qto.py — Herramientas de cantidades (Quantity Takeoff, v1.8.0).

Nueve herramientas (ROADMAP §8) sobre el motor declarativo ADR-006:
los perfiles y reglas son DATOS versionados con procedencia, nunca
código a evaluar. La cadena completa de una partida es:

    modelo clasificado (v1.7) → snapshot de medición →
    perfil (reglas + parámetros con fuente) → informe trazable →
    exportación CSV/JSON/XLSX con raíces de archivo auditadas.

Registros en memoria del proceso del servidor MCP (sesión): snapshots
de medición, informes ejecutados y perfiles de usuario. El snapshot
recuerda el último contexto QTO (perfil + hash de parámetros) para que
la comparación de revisiones distinga cambios de REGLAS de cambios
GEOMÉTRICOS (§8.7).
"""

from __future__ import annotations

import base64
import copy
import threading
from datetime import datetime, timezone
from typing import Any

from .bridge import bridge
from .core import mcp, measurement_base
from .qto_engine import (
    QtoError,
    canonical_hash,
    compare_snapshots,
    run_takeoff,
    snapshot_hash,
    validate_profile,
)
from .qto_profiles import builtin_index, get_builtin
from .qto_export import export_csv, export_json, export_xlsx

_PAGE_LIMIT = 500          # registros por página de measure_geometry
_MAX_PAGES = 40            # límite de páginas por captura (20.000 regs)
_MAX_REGISTRY = 20         # snapshots/informes conservados (LRU)

_SNAPSHOTS: dict[str, dict[str, Any]] = {}
_REPORTS: dict[str, dict[str, Any]] = {}
_USER_PROFILES: dict[str, dict[str, dict[str, Any]]] = {}  # id → {ver → perfil}
_LOCK = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _put(registry: dict[str, Any], key: str, value: Any) -> None:
    """Inserta con expulsión LRU del registro más antiguo."""
    with _LOCK:
        if key in registry:
            registry.pop(key, None)
        registry[key] = value
        while len(registry) > _MAX_REGISTRY:
            registry.pop(next(iter(registry)))


def _resolve_profile(profile_id: str, version: str | None) -> dict[str, Any]:
    """Perfil de usuario primero (personalización), integrado después."""
    with _LOCK:
        versions = _USER_PROFILES.get(profile_id)
        if versions:
            if version is not None:
                if version not in versions:
                    raise QtoError(
                        f"El perfil de usuario '{profile_id}' no tiene la "
                        f"versión '{version}'. Versiones: "
                        + ", ".join(sorted(versions))
                    )
                return copy.deepcopy(versions[version])
            latest = sorted(versions.keys())[-1]
            return copy.deepcopy(versions[latest])
    profile = get_builtin(profile_id, version)  # puede lanzar QtoError
    return copy.deepcopy(profile)


def _capture_snapshot(unit: str | None, include_hidden: bool) -> dict[str, Any]:
    """Captura un snapshot completo: agregados + registros por entidad."""
    base = measurement_base(unit)
    measurements = bridge.call("get_model_measurements", {
        "unit": base, "include_hidden": include_hidden})
    records: list[dict[str, Any]] = []
    cursor = None
    truncated = False
    for _page in range(_MAX_PAGES):
        args: dict[str, Any] = {"unit": base, "limit": _PAGE_LIMIT,
                                "include_hidden": include_hidden}
        if cursor is not None:
            args["after"] = cursor
        result = bridge.call("measure_geometry", args)
        page = result.get("records") or []
        records.extend(page)
        if not result.get("truncated"):
            break
        cursor = result.get("next_cursor")
        if cursor is None:
            break
    else:
        truncated = True
    warnings: list[str] = []
    if truncated:
        warnings.append(
            f"snapshot_truncated: se alcanzó el límite de "
            f"{_MAX_PAGES * _PAGE_LIMIT} registros; clasifica o divide el "
            "modelo para un informe completo")
    warnings.extend(measurements.get("warnings") or [])
    with _LOCK:
        number = len(_SNAPSHOTS) + 1
        snapshot_id = f"snap-{number:04d}"
    snapshot = {
        "snapshot_id": snapshot_id,
        "captured_at": _utc_now(),
        "unit_base": base,
        "include_hidden": include_hidden,
        "plugin_version": (measurements.get("provenance") or {}).get("plugin"),
        "measurements": measurements,
        "entities": records,
        "entity_count": len(records),
        "truncated": truncated,
        "warnings": warnings,
        "qto_context": {},
    }
    _put(_SNAPSHOTS, snapshot_id, snapshot)
    return snapshot


def _get_snapshot(snapshot_id: str) -> dict[str, Any]:
    with _LOCK:
        snapshot = _SNAPSHOTS.get(snapshot_id)
    if snapshot is None:
        raise QtoError(
            f"Snapshot '{snapshot_id}' no encontrado en esta sesión. "
            "Captura uno con capture_measurement_snapshot (o ejecuta "
            "run_quantity_takeoff sin snapshot_id para capturar al vuelo). "
            "Registros en memoria: no sobreviven al reinicio del servidor."
        )
    return copy.deepcopy(snapshot)


def _get_report(report_id: str) -> dict[str, Any]:
    with _LOCK:
        report = _REPORTS.get(report_id)
    if report is None:
        raise QtoError(
            f"Informe '{report_id}' no encontrado en esta sesión. Pasa el "
            "informe completo en 'report' o vuelve a ejecutar "
            "run_quantity_takeoff (es determinista: mismo resultado)."
        )
    return copy.deepcopy(report)


def _profile_source(profile_id: str) -> str:
    with _LOCK:
        return "user" if profile_id in _USER_PROFILES else "builtin"


# ----------------------------------------------------------------------
# Catálogo y perfiles
# ----------------------------------------------------------------------


@mcp.tool
def list_qto_profiles() -> dict[str, Any]:
    """Lista los perfiles de cantidades disponibles: los 9 integrados
    (arquitectura, albañilería, hormigón/estructura, encofrado,
    pavimentos y revestimientos, pintura e impermeabilización,
    carpintería y equipamiento, instalaciones, presupuesto) y los que
    hayas creado con create_qto_profile, con versión y número de
    partidas.
    """
    profiles = builtin_index()
    with _LOCK:
        for profile_id, versions in _USER_PROFILES.items():
            for version in sorted(versions):
                profile = versions[version]
                profiles.append({
                    "profile_id": profile_id,
                    "name": profile.get("name"),
                    "version": version,
                    "author": profile.get("author"),
                    "description": profile.get("description"),
                    "partida_count": len(profile.get("partidas") or []),
                    "builtin": False,
                })
    return {"count": len(profiles), "profiles": profiles}


@mcp.tool
def get_qto_profile(profile_id: str, version: str | None = None
                    ) -> dict[str, Any]:
    """Devuelve la DEFINICIÓN completa de un perfil (reglas declarativas,
    parámetros con procedencia y partidas). Es la forma de exportar o
    revisar las reglas; puedes clonarlo y adaptarlo con
    create_qto_profile.

    Args:
        profile_id: Identificador del perfil (ver list_qto_profiles).
        version: Versión exacta; por defecto la última disponible.
    """
    profile = _resolve_profile(profile_id, version)
    profile["source"] = _profile_source(profile_id)
    return profile


@mcp.tool
def validate_qto_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Valida un perfil SIN ejecutarlo: esquema, regla_id únicos,
    métricas conocidas, parámetros existentes, unidades compatibles en
    cada fórmula, unidad declarada de cada partida, ciclos entre reglas
    y que solo las métricas desnudas se declaren geométricas (§8.2).
    Úsalo antes de create_qto_profile para explicar el problema.

    Args:
        profile: Definición completa del perfil (mismo formato que
                 devuelve get_qto_profile).
    """
    issues = validate_profile(profile)
    return {"valid": not issues, "issues": issues}


@mcp.tool
def create_qto_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Registra (o versiona) un perfil de usuario en esta sesión. Las
    reglas son declarativas: fórmulas como árboles {op/const/param/
    metric/qty}, parámetros con fuente-autor-fecha (§8.1) y partidas
    con quantity_type separando medición, derivada, estimación y
    compra (§8.2). Nunca se acepta código a evaluar (ADR-006).

    El usuario personaliza reglas SIN editar código: clona un perfil
    integrado (get_qto_profile), ajusta fórmulas/parámetros con tus
    fuentes y regístralo con un nuevo profile_id o versión.

    Args:
        profile: Definición completa (validate_qto_profile para probarla).
    """
    issues = validate_profile(profile)
    if issues:
        raise QtoError("Perfil inválido: " + "; ".join(issues))
    profile_id = profile["profile_id"]
    version = profile["version"]
    with _LOCK:
        versions = _USER_PROFILES.setdefault(profile_id, {})
        if version in versions:
            raise QtoError(
                f"El perfil '{profile_id}' ya tiene la versión '{version}'; "
                "sube la versión para versionar el cambio (semver, §8.1)"
            )
        versions[version] = copy.deepcopy(profile)
    return {
        "created": True,
        "profile_id": profile_id,
        "version": version,
        "partida_count": len(profile["partidas"]),
    }


# ----------------------------------------------------------------------
# Snapshots y comparación (§8.7)
# ----------------------------------------------------------------------


@mcp.tool
def capture_measurement_snapshot(unit: str | None = None,
                                 include_hidden: bool = False) -> dict[str, Any]:
    """Congela una MEDICIÓN del modelo completo como snapshot para
    cantidades y comparaciones: agregados de get_model_measurements (los
    calcula Ruby; nada de malla por el cable) más los registros por
    entidad (mediciones, clasificación y metadatos) de measure_geometry.

    Los snapshots viven en la sesión del servidor MCP. El snapshot
    recuerda el último contexto QTO (perfil/parámetros) para que la
    comparación distinga cambios de reglas de cambios geométricos.

    Args:
        unit: mm, cm, m, in, ft (base del snapshot). Por defecto in.
        include_hidden: Incluir entidades ocultas (por defecto no).
    """
    measurement_base(unit)
    snapshot = _capture_snapshot(unit, include_hidden)
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "captured_at": snapshot["captured_at"],
        "unit_base": snapshot["unit_base"],
        "include_hidden": snapshot["include_hidden"],
        "entity_count": snapshot["entity_count"],
        "truncated": snapshot["truncated"],
        "snapshot_hash": snapshot_hash(snapshot),
        "warnings": snapshot["warnings"],
        "totals": (snapshot["measurements"].get("totals")),
    }


@mcp.tool
def list_measurement_snapshots() -> dict[str, Any]:
    """Snapshots e informes QTO registrados en esta sesión del servidor
    MCP (con su hash de reproducibilidad y el último perfil ejecutado).
    """
    with _LOCK:
        snapshots = [
            {
                "snapshot_id": s["snapshot_id"],
                "captured_at": s["captured_at"],
                "unit_base": s["unit_base"],
                "entity_count": s["entity_count"],
                "snapshot_hash": snapshot_hash(s),
                "qto_context": s.get("qto_context") or {},
                "truncated": s["truncated"],
            }
            for s in _SNAPSHOTS.values()
        ]
        reports = [
            {
                "report_id": r["report_id"],
                "profile": r.get("profile"),
                "snapshot_id": r.get("snapshot_id"),
                "partida_count": len(r.get("partidas") or []),
                "reproducibility": r.get("reproducibility"),
            }
            for r in _REPORTS.values()
        ]
    return {"snapshots": snapshots, "reports": reports}


@mcp.tool
def compare_measurement_snapshots(old_snapshot_id: str,
                                  new_snapshot_id: str) -> dict[str, Any]:
    """Compara dos snapshots de medición (§8.7): entidades nuevas,
    eliminadas y modificadas (por persistent_id, con respaldo en
    entityID), diferencias absolutas y porcentuales por métrica, cambios
    de clasificación y de los TOTALES del modelo.

    Si los snapshots ejecutaron perfiles QTO distintos (versión o
    parámetros), la sección rule_changes lo advierte: NO atribuyas esas
    diferencias a la geometría.

    Args:
        old_snapshot_id: Snapshot de referencia (capture/list).
        new_snapshot_id: Snapshot nuevo.
    """
    old = _get_snapshot(old_snapshot_id)
    new = _get_snapshot(new_snapshot_id)
    return compare_snapshots(old, new)


# ----------------------------------------------------------------------
# Ejecución y exportación
# ----------------------------------------------------------------------


@mcp.tool
def run_quantity_takeoff(profile_id: str,
                         snapshot_id: str | None = None,
                         version: str | None = None,
                         unit: str | None = None,
                         include_hidden: bool = False,
                         param_overrides: dict[str, Any] | None = None
                         ) -> dict[str, Any]:
    """Ejecuta un perfil de cantidades sobre el modelo y devuelve el
    INFORME completo: partidas con valor/unidad/tipo de cantidad,
    fórmula renderizada, parámetros con fuente-autor-fecha, entidades
    de origen (trazabilidad §8.7), advertencias, resumen por tipo/
    clasificación/planta/zona y hashes de reproducibilidad (mismo
    modelo+reglas+parámetros → mismo informe).

    Los parámetros que el perfil exige (dosificaciones, precios,
    formatos) se sobreescriben AQUÍ con su FUENTE obligatoria:
    {nombre: {value, source, author, date, notes}}.

    Args:
        profile_id: Perfil a ejecutar (list_qto_profiles).
        snapshot_id: Snapshot previo; si se omite, se captura uno al
                     vuelo (queda registrado para comparar después).
        version: Versión exacta del perfil (por defecto la última).
        unit: Solo para la captura al vuelo (base del snapshot).
        include_hidden: Incluir ocultas en la captura al vuelo.
        param_overrides: {param: {value, source, author, date, notes}}.
    """
    if snapshot_id is not None:
        snapshot = _get_snapshot(snapshot_id)
    else:
        measurement_base(unit)
        snapshot = _capture_snapshot(unit, include_hidden)
    profile = _resolve_profile(profile_id, version)
    profile_source = _profile_source(profile_id)
    report = run_takeoff(profile, snapshot, param_overrides)
    repro = report["reproducibility"]
    report_id = "qto-" + canonical_hash([
        repro["profile_hash"], repro["snapshot_hash"],
        repro["params_hash"]])[:16]
    report["report_id"] = report_id
    report["snapshot_id"] = snapshot["snapshot_id"]
    report["profile"]["source"] = profile_source
    # El snapshot recuerda el último contexto (§8.7): cambia el perfil
    # o los parámetros → la comparación lo señala como cambio de reglas.
    with _LOCK:
        current = _SNAPSHOTS.get(snapshot["snapshot_id"])
        if current is not None:
            current["qto_context"] = {
                "profile_id": profile_id,
                "profile_version": profile["version"],
                "params_hash": repro["params_hash"],
            }
    _put(_REPORTS, report_id, report)
    return report


@mcp.tool
def export_qto_report(format: str, report_id: str | None = None,
                     report: dict[str, Any] | None = None,
                     path: str | None = None,
                     overwrite: bool = False) -> dict[str, Any]:
    """Exporta un informe QTO a CSV, JSON o XLSX (§8.6).

    Sin path: devuelve el contenido inline (CSV/JSON en texto, XLSX en
    base64) con su SHA-256 para que lo guardes donde quieras. Con path:
    lo escribe el PLUGIN de SketchUp dentro de las raíces de exportación
    (política de archivos v1.6: raíces permitidas, anti traversal/
    symlinks, sobrescritura solo con overwrite=true y permiso
    files.overwrite) y queda AUDITADO como report.write.

    El CSV usa ';' y decimales '.' (Excel es-ES); el JSON es el formato
    máquina completo; el XLSX lleva 4 hojas (Resumen, Partidas,
    Parámetros, Advertencias). Mismo informe → mismos bytes.

    Args:
        format: csv | json | xlsx.
        report_id: Informe registrado por run_quantity_takeoff.
        report: Alternativa: el informe completo pasado inline.
        path: Ruta de destino (dentro de las raíces de exportación).
        overwrite: Autorizar la sobrescritura si el archivo existe.
    """
    fmt = format.lower().strip()
    if fmt not in ("csv", "json", "xlsx"):
        raise QtoError("Formato inválido. Usa csv, json o xlsx")
    if report is not None:
        data = report
    elif report_id is not None:
        data = _get_report(report_id)
    else:
        raise QtoError(
            "Falta el informe: pasa 'report_id' (registrado por "
            "run_quantity_takeoff) o el informe completo en 'report'"
        )
    if fmt == "csv":
        content = export_csv(data)
    elif fmt == "json":
        content = export_json(data)
    else:
        content = export_xlsx(data)
    is_binary = fmt == "xlsx"
    payload_bytes = content.encode("utf-8") if isinstance(content, str) \
        else content
    import hashlib
    sha256 = hashlib.sha256(payload_bytes).hexdigest()
    result: dict[str, Any] = {
        "format": fmt,
        "bytes": len(payload_bytes),
        "sha256": sha256,
        "report_id": data.get("report_id"),
        "reproducibility": data.get("reproducibility"),
    }
    if path is not None:
        args: dict[str, Any] = {
            "path": path, "format": fmt, "overwrite": overwrite,
        }
        if is_binary:
            args["content_base64"] = base64.b64encode(content).decode("ascii")
        else:
            args["content"] = content
        written = bridge.call("write_report_file", args)
        result["write"] = written
        return result
    if is_binary:
        result["content_base64"] = base64.b64encode(content).decode("ascii")
    else:
        result["content"] = content
    return result
