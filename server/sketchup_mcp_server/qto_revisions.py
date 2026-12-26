"""qto_revisions.py — Historial de revisiones de mediciones y cantidades (v1.10.0).

Professional Workflow (ROADMAP §10): el trabajo profesional necesita
continuidad entre sesiones y comparaciones fiables. Este módulo
convierte los snapshots de medición (v1.7) y los informes de cantidades
(v1.8) —ambos volátiles, en memoria del proceso— en REVISIONES
persistentes y comparables:

- Cada revisión INCRUSTA el snapshot completo y (opcionalmente) el
  informe QTO: sobrevive al reinicio del servidor y es reproducible
  sin el modelo vivo (hashes canónicos de §8.7 heredados).
- `revision_hash` se calcula SOBRE EL CONTENIDO (no sobre nombre,
  autor ni marca de tiempo): dos capturas del mismo estado con las
  mismas reglas producen el mismo hash → detecta duplicados y permite
  certificar que «nada cambió».
- `compare_revisions` produce el informe de cambios por PLANTA, ZONA
  y PARTIDA (§10): cambios geométricos por entidad (heredando §8.7),
  diferencias por partida con importe absoluto y porcentual, y la
  atribución explícita de los cambios de REGLAS (perfil/parámetros)
  para no disfrazarlos de geometría.
- Persistencia en disco local (JSON por revisión, escritura atómica):
  ningún servicio externo obligatorio (criterio §10).

Integridad: al leer una revisión se recalcula su hash de contenido;
si no coincide (archivo editado a mano o corrupto) se rechaza con un
error claro, igual que la cadena de auditoría de Ruby (§7.8).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .qto_engine import (
    CONTAINER_TYPES,
    QtoError,
    canonical_hash,
    compare_snapshots,
    normalize_entities,
    snapshot_hash,
)

SCHEMA_VERSION = 1
REVISION_RE = re.compile(r"^REV-(\d{4,})$")
DEFAULT_DIR_ENV = "SKETCHUP_MCP_REVISIONS_DIR"
REVISION_ID_FMT = "REV-{:04d}"
_ENGINE = "qto_revisions/1.0"
# Diferencia porcentual a partir de la cual una partida cuenta como
# «cambiada» (tolerancia de redondeo de informes, no de geometría).
_TOL = 1e-9


class RevisionError(QtoError):
    """Revisión inexistente, corrupta o no comparable."""


# ----------------------------------------------------------------------
# Construcción de la revisión (pura: sin E/S)
# ----------------------------------------------------------------------

def _revision_content(model: dict[str, Any],
                      measurement: dict[str, Any],
                      qto: dict[str, Any] | None,
                      hashes: dict[str, Any]) -> dict[str, Any]:
    """Contenido protegido por revision_hash (sin campos de identidad)."""
    return {
        "engine": _ENGINE,
        "model": model,
        "measurement": measurement,
        "qto": qto,
        "hashes": hashes,
    }


def build_revision(name: str,
                   snapshot: dict[str, Any],
                   report: dict[str, Any] | None = None,
                   description: str | None = None,
                   author: str | None = None,
                   model_title: str | None = None,
                   model_path: str | None = None) -> dict[str, Any]:
    """Construye una revisión a partir de un snapshot y un informe QTO.

    El snapshot se incrusta COMPLETO (reproducibilidad sin el modelo
    vivo); el informe QTO es opcional (una revisión puede ser solo de
    mediciones). Los campos de identidad (nombre, autor, fechas, nº de
    secuencia) quedan FUERA del hash de contenido: dos revisiones del
    mismo estado son detectables como duplicadas por hash igual.
    """
    measurements = snapshot.get("measurements") or {}
    model: dict[str, Any] = {
        "title": model_title or measurements.get("model_title"),
        "path": model_path,
    }
    measurement: dict[str, Any] = {
        "snapshot_id": snapshot.get("snapshot_id"),
        "captured_at": snapshot.get("captured_at"),
        "unit_base": snapshot.get("unit_base"),
        "include_hidden": bool(snapshot.get("include_hidden")),
        "entity_count": snapshot.get("entity_count",
                                     len(snapshot.get("entities") or [])),
        "truncated": bool(snapshot.get("truncated")),
        "totals": measurements.get("totals") or {},
        "counts": measurements.get("counts") or {},
        "by_classification": measurements.get("by_classification") or {},
        "warnings_count": len(snapshot.get("warnings") or []),
    }
    qto: dict[str, Any] | None = None
    hashes: dict[str, Any] = {
        "snapshot_hash": snapshot_hash(snapshot),
    }
    if report is not None:
        repro = report.get("reproducibility") or {}
        hashes.update({
            "profile_hash": repro.get("profile_hash"),
            "params_hash": repro.get("params_hash"),
        })
        partidas = report.get("partidas") or []
        qto = {
            "report_id": report.get("report_id"),
            "profile_id": (report.get("profile") or {}).get("profile_id"),
            "profile_version": (report.get("profile") or {}).get("version"),
            "partida_count": len(partidas),
            "omitted_count": sum(1 for p in partidas if p.get("omitted")),
            "warnings_count": sum(len(p.get("warnings") or [])
                                  for p in partidas),
            "summary": report.get("summary") or {},
        }
        hashes["report_hash"] = canonical_hash({
            "partidas": partidas,
            "profile": report.get("profile"),
            "quantity_base": report.get("quantity_base"),
        })
    content = _revision_content(model, measurement, qto, hashes)
    revision = {
        "schema": SCHEMA_VERSION,
        "revision_id": None,          # lo asigna el almacén al guardar
        "sequence": None,
        "name": name,
        "description": description,
        "author": author,
        "created_at": None,           # lo asigna el almacén al guardar
        "model": model,
        "measurement": measurement,
        "qto": qto,
        "provenance": {
            "plugin": snapshot.get("plugin_version"),
            "hashes": hashes,
            "revision_hash": canonical_hash(content),
        },
        "embedded": {
            "snapshot": snapshot,
            "report": report,
        },
    }
    return revision


# ----------------------------------------------------------------------
# Almacén persistente (un JSON por revisión, escritura atómica)
# ----------------------------------------------------------------------

def revisions_dir(base_dir: str | Path | None = None) -> Path:
    """Directorio del almacén de revisiones.

    Orden de precedencia: argumento explícito (tests), variable de
    entorno SKETCHUP_MCP_REVISIONS_DIR y, por defecto, el perfil local
    del usuario (~/.sketchup_mcp/revisions). Nunca un servicio externo.
    """
    if base_dir is not None:
        path = Path(base_dir)
    else:
        env = os.environ.get(DEFAULT_DIR_ENV, "").strip()
        path = Path(env) if env else Path.home() / ".sketchup_mcp" / "revisions"
    path.mkdir(parents=True, exist_ok=True)
    return path


class RevisionStore:
    """Almacén de revisiones en disco local.

    Un archivo JSON por revisión (``REV-0001.json``) dentro del
    directorio del almacén. Escritura atómica (temporal + rename) para
    que un cierre abrupto nunca deje una revisión a medias. La lectura
    VERIFICA el hash de contenido: un archivo editado a mano o
    corrupto se rechaza con error claro (integridad, §7.8).
    """

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self._base = base_dir

    @property
    def dir(self) -> Path:
        return revisions_dir(self._base)

    # -- identificación ------------------------------------------------

    def _file_for(self, revision_id: str) -> Path:
        if not REVISION_RE.match(revision_id or ""):
            raise RevisionError(
                f"Identificador de revisión inválido: {revision_id!r}. "
                "Formato esperado: REV-0001 (list_revisions lo lista).")
        return self.dir / f"{revision_id}.json"

    def next_sequence(self) -> int:
        used = [r["sequence"] for r in self.list_summaries()]
        return (max(used) + 1) if used else 1

    # -- lectura -------------------------------------------------------

    def summary_of(self, revision: dict[str, Any]) -> dict[str, Any]:
        return {
            "revision_id": revision["revision_id"],
            "sequence": revision["sequence"],
            "name": revision.get("name"),
            "author": revision.get("author"),
            "description": revision.get("description"),
            "created_at": revision.get("created_at"),
            "model": revision.get("model"),
            "measurement": revision.get("measurement"),
            "qto": revision.get("qto"),
            "provenance": revision.get("provenance"),
        }

    def list_summaries(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.dir.exists():
            return out
        for entry in sorted(self.dir.glob("REV-*.json")):
            revision_id = entry.stem
            if not REVISION_RE.match(revision_id):
                continue
            try:
                revision = self.get(revision_id)
            except RevisionError:
                # Corrupta: se lista con el motivo, no se oculta.
                out.append({
                    "revision_id": revision_id,
                    "sequence": None,
                    "name": None,
                    "author": None,
                    "description": None,
                    "created_at": None,
                    "model": None,
                    "measurement": None,
                    "qto": None,
                    "provenance": None,
                    "unreadable": True,
                })
                continue
            out.append(self.summary_of(revision))
        out.sort(key=lambda r: (r.get("sequence") is None,
                                r.get("sequence") or 0))
        return out

    def get(self, revision_id: str) -> dict[str, Any]:
        path = self._file_for(revision_id)
        if not path.exists():
            raise RevisionError(
                f"Revisión '{revision_id}' no encontrada en el almacén "
                f"({self.dir}). Lista las existentes con list_revisions.")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RevisionError(
                f"Revisión '{revision_id}' ilegible: {exc}. ¿Archivo "
                "corrupto o editado a mano? El almacén de revisiones es "
                "evidencia; restaura desde una copia o elimina el archivo.") \
                from exc
        return _verify_revision(raw, revision_id)

    # -- escritura -----------------------------------------------------

    def save(self, revision: dict[str, Any],
             created_at: str) -> dict[str, Any]:
        """Asigna secuencia/identidad y persiste atómicamente.

        Devuelve un dict con ``revision`` (la revisión guardada) y
        ``duplicate_of`` (identificador de una revisión previa con el
        MISMO hash de contenido, si existe: nada cambió entre ambas).
        """
        sequence = self.next_sequence()
        revision = dict(revision)
        revision["revision_id"] = REVISION_ID_FMT.format(sequence)
        revision["sequence"] = sequence
        revision["created_at"] = created_at
        duplicate_of = self._find_duplicate(revision)
        path = self._file_for(revision["revision_id"])
        payload = json.dumps(revision, sort_keys=True, ensure_ascii=False,
                             indent=1)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.dir),
                                        prefix=".rev-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, path)
        except OSError:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        result: dict[str, Any] = {"revision": revision,
                                  "duplicate_of": duplicate_of}
        return result

    def _find_duplicate(self,
                        revision: dict[str, Any]) -> str | None:
        target = revision["provenance"]["revision_hash"]
        for other in self.list_summaries():
            if other.get("unreadable"):
                continue
            hashes = (other.get("provenance") or {}).get("hashes") or {}
            if other.get("provenance", {}).get("revision_hash") == target \
                    and hashes.get("snapshot_hash"):
                return other["revision_id"]
        return None


def _verify_revision(raw: Any, revision_id: str) -> dict[str, Any]:
    """Valida el esquema mínimo y el hash de contenido de una revisión."""
    if not isinstance(raw, dict):
        raise RevisionError(f"Revisión '{revision_id}': el archivo no "
                             "contiene una revisión válida.")
    required = ("revision_id", "sequence", "name", "model", "measurement",
                "provenance", "embedded")
    missing = [k for k in required if k not in raw]
    if missing:
        raise RevisionError(
            f"Revisión '{revision_id}': faltan campos obligatorios "
            f"({', '.join(missing)}).")
    if raw["revision_id"] != revision_id:
        raise RevisionError(
            f"Revisión '{revision_id}': el identificador interno no "
            f"coincide con el archivo ({raw['revision_id']!r}).")
    provenance = raw.get("provenance") or {}
    stored = provenance.get("revision_hash")
    if not isinstance(stored, str):
        raise RevisionError(
            f"Revisión '{revision_id}': sin hash de contenido; no se "
            "puede verificar su integridad.")
    content = _revision_content(raw.get("model") or {},
                                raw.get("measurement") or {},
                                raw.get("qto"),
                                provenance.get("hashes") or {})
    if canonical_hash(content) != stored:
        raise RevisionError(
            f"Revisión '{revision_id}': el hash de contenido no coincide "
            "con el archivo (revisión corrupta o manipulada).")
    return raw


# ----------------------------------------------------------------------
# Comparación de revisiones (§10: por planta, zona y partida)
# ----------------------------------------------------------------------

def _classification_rows(value: Any) -> list[tuple[str, Any]]:
    """Filas (clasificación, área) desde by_classification del plugin.

    La forma real es una LISTA de {classification, area, volume, count}
    (get_model_measurements); se acepta también un dict clásico.
    """
    if isinstance(value, dict):
        return [(str(k), v) for k, v in sorted(value.items())]
    if isinstance(value, list):
        rows = []
        for row in value:
            if isinstance(row, dict):
                rows.append((str(row.get("classification") or "other"),
                             row.get("area")))
        rows.sort(key=lambda r: r[0])
        return rows
    return []


def _pair_key(record: dict[str, Any]) -> tuple[str, Any]:
    if record.get("persistent_id"):
        return ("pid", record["persistent_id"])
    return ("eid", record["id"])


def _container_meta_index(snapshot: dict[str, Any]) -> dict[Any, dict]:
    """id de contenedor → metadatos (para heredar planta/zona a caras).

    Solo contenedores de nivel superior con metadatos de planta o zona:
    las caras internas no llevan metadatos propios en el registro crudo
    y heredan del contenedor a través de instance_path.
    """
    out: dict[Any, dict[str, Any]] = {}
    for rec in normalize_entities(snapshot.get("entities") or []):
        if rec.get("type") in CONTAINER_TYPES \
                and not (rec.get("instance_path") or []):
            meta = rec.get("metadata") or {}
            if meta.get("level") or meta.get("zone"):
                out[rec.get("id")] = meta
    return out


def _level_zone(record: dict[str, Any],
                meta_index: dict[Any, dict]) -> tuple[str, str]:
    """Planta y zona de un registro: metadatos propios o del ancestro
    más cercano que los tenga (herencia v1.7 aplicada al informe)."""
    meta = record.get("metadata") or {}
    if meta.get("level") or meta.get("zone"):
        return str(meta.get("level") or "(sin planta)"), \
            str(meta.get("zone") or "(sin zona)")
    for anc_id in reversed(_ancestor_ids(record)):
        ancestor = meta_index.get(anc_id)
        if ancestor and (ancestor.get("level") or ancestor.get("zone")):
            return str(ancestor.get("level") or "(sin planta)"), \
                str(ancestor.get("zone") or "(sin zona)")
    return "(sin planta)", "(sin zona)"


def _ancestor_ids(record: dict[str, Any]) -> list[Any]:
    """Ids de los ancestros (instance_path trae referencias completas)."""
    return [p.get("id") for p in record.get("instance_path") or []]



def _container_pid_index(snapshot: dict[str, Any]) -> dict[Any, str]:
    """entityID de contenedor de nivel superior → persistent_id.

    Las caras referencian a su contenedor por entityID
    (instance_path); con este índice la pieza adopta el
    persistent_id estable del contenedor (§11.3).
    """
    out: dict[Any, str] = {}
    for rec in normalize_entities(snapshot.get("entities") or []):
        if rec.get("type") in CONTAINER_TYPES \
                and not (rec.get("instance_path") or []) \
                and rec.get("persistent_id"):
            out[rec.get("id")] = str(rec["persistent_id"])
    return out

def _piece_key(record: dict[str, Any],
               pid_index: dict[Any, str] | None = None) -> tuple[str, Any]:
    """Pieza de un registro: el contenedor de nivel superior de su ruta
    (o él mismo si es geometría suelta). Las caras suman a su pieza.

    La pieza se identifica por el persistent_id de su contenedor cuando
    existe (estable entre sesiones, §11.3) y por su entityID como
    respaldo: así el registro del grupo y las caras internas (que
    referencian al contenedor por entityID) caen en la MISMA pieza.
    """
    pid_index = pid_index or {}
    ancestors = _ancestor_ids(record)
    top_id = ancestors[0] if ancestors else record.get("id")
    pid = pid_index.get(top_id)
    if pid:
        return ("pid", pid)
    if not ancestors and record.get("persistent_id"):
        # el registro ES el contenedor: su propio pid es la pieza
        return ("pid", record["persistent_id"])
    return ("eid", top_id)


def _pieces(snapshot: dict[str, Any]) -> dict[tuple[str, Any], dict]:
    """Registros agrupados por pieza con métricas agregadas."""
    meta_index = _container_meta_index(snapshot)
    pid_index = _container_pid_index(snapshot)
    pieces: dict[tuple[str, Any], dict[str, Any]] = {}
    for rec in normalize_entities(snapshot.get("entities") or []):
        key = _piece_key(rec, pid_index)
        piece = pieces.setdefault(key, {
            "level": None, "zone": None,
            "area_net": 0.0, "volume": 0.0, "length": 0.0,
        })
        metrics = rec.get("metrics") or {}
        piece["area_net"] += metrics.get("area_net") or 0.0
        piece["volume"] += metrics.get("volume") or 0.0
        piece["length"] += metrics.get("length") \
            or metrics.get("perimeter") or 0.0
        level, zone = _level_zone(rec, meta_index)
        if piece["level"] is None and (level != "(sin planta)"
                                       or zone != "(sin zona)"):
            piece["level"], piece["zone"] = level, zone
    for piece in pieces.values():
        if piece["level"] is None:
            piece["level"], piece["zone"] = "(sin planta)", "(sin zona)"
    return pieces


def entity_changes_by_level_zone(old: dict[str, Any],
                                 new: dict[str, Any]) -> list[dict[str, Any]]:
    """Agrega los cambios por (planta, zona) al nivel de PIEZA (§10).

    La unidad de cambio es la pieza: el contenedor de nivel superior
    (muro, losa, viga...) con las caras internas sumando sus deltas a
    través de instance_path. La planta/zona de cada pieza sale de sus
    metadatos o de los de su ancestro (herencia v1.7); sin ellos se
    agrupa bajo «(sin planta)»/«(sin zona)» de forma EXPLÍCITA.

    Los deltas de área/volumen/longitud se expresan en la base común de
    ambos snapshots (la comparación exige la misma base: ver
    compare_revisions).
    """
    old_pieces = _pieces(old)
    new_pieces = _pieces(new)
    buckets: dict[tuple[str, str], dict[str, Any]] = {}

    def _bucket(level: str, zone: str) -> dict[str, Any]:
        key = (level, zone)
        if key not in buckets:
            buckets[key] = {
                "level": level, "zone": zone,
                "pieces_added": 0, "pieces_removed": 0,
                "pieces_changed": 0,
                "area_net_delta": 0.0, "volume_delta": 0.0,
                "length_delta": 0.0,
            }
        return buckets[key]

    def _apply(bucket: dict[str, Any], piece: dict[str, Any],
               sign: float) -> None:
        bucket["area_net_delta"] += sign * piece["area_net"]
        bucket["volume_delta"] += sign * piece["volume"]
        bucket["length_delta"] += sign * piece["length"]

    for key, piece in new_pieces.items():
        bucket = _bucket(piece["level"], piece["zone"])
        if key not in old_pieces:
            bucket["pieces_added"] += 1
            _apply(bucket, piece, 1.0)
            continue
        old_piece = old_pieces[key]
        same = (abs(piece["area_net"] - old_piece["area_net"])
                <= _TOL * max(1.0, abs(old_piece["area_net"]))
                and abs(piece["volume"] - old_piece["volume"])
                <= _TOL * max(1.0, abs(old_piece["volume"]))
                and abs(piece["length"] - old_piece["length"])
                <= _TOL * max(1.0, abs(old_piece["length"])))
        reclasified = ((piece["level"], piece["zone"])
                       != (old_piece["level"], old_piece["zone"]))
        if same and not reclasified:
            continue
        bucket["pieces_changed"] += 1
        _apply(bucket, piece, 1.0)
        _apply(bucket, old_piece, -1.0)
        if reclasified:
            # la pieza cambió de planta/zona: su delta anterior sale
            # del grupo viejo (sin contarla como baja: sigue viva)
            old_bucket = _bucket(old_piece["level"], old_piece["zone"])
            _apply(old_bucket, old_piece, -1.0)
            _apply(bucket, piece, 1.0)
    for key, piece in old_pieces.items():
        if key in new_pieces:
            continue
        bucket = _bucket(piece["level"], piece["zone"])
        bucket["pieces_removed"] += 1
        _apply(bucket, piece, -1.0)
    out = []
    for key in sorted(buckets):
        bucket = buckets[key]
        changed = (bucket["pieces_added"] or bucket["pieces_removed"]
                   or bucket["pieces_changed"])
        if not changed and abs(bucket["area_net_delta"]) < 1e-12 \
                and abs(bucket["volume_delta"]) < 1e-12 \
                and abs(bucket["length_delta"]) < 1e-12:
            continue  # sin cambios: no aparece en el informe
        for field in ("area_net_delta", "volume_delta", "length_delta"):
            bucket[field] = round(bucket[field], 9)
        out.append(bucket)
    return out


def diff_partidas(old_report: dict[str, Any] | None,
                  new_report: dict[str, Any] | None) -> dict[str, Any] | None:
    """Diferencias por PARTIDA entre dos informes QTO (§10).

    Empareja por rule_id; reporta partidas añadidas, eliminadas y
    cambiadas con diferencias absolutas y porcentuales. Las partidas
    omitidas en un informe se tratan como ausentes (su valor era nulo).
    Devuelve None si algún informe falta: la revisión no era de QTO.
    """
    if old_report is None or new_report is None:
        return None

    def _index(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {p.get("rule_id"): p for p in report.get("partidas") or []
                if p.get("rule_id")}

    old_p, new_p = _index(old_report), _index(new_report)
    added = [new_p[k] for k in sorted(new_p.keys() - old_p.keys())]
    removed = [old_p[k] for k in sorted(old_p.keys() - new_p.keys())]
    changed: list[dict[str, Any]] = []
    unchanged = 0
    for rule_id in sorted(old_p.keys() & new_p.keys()):
        o, n = old_p[rule_id], new_p[rule_id]
        ov, nv = o.get("value"), n.get("value")
        unit = n.get("unit") or o.get("unit")
        if ov is None and nv is None:
            unchanged += 1
            continue
        if ov is None or nv is None:
            changed.append({
                "rule_id": rule_id, "name": n.get("name"),
                "unit": unit,
                "quantity_type": n.get("quantity_type"),
                "old": ov, "new": nv, "abs": None, "pct": None,
                "status_change": f"{o.get('status')} → {n.get('status')}",
            })
            continue
        abs_diff = abs(nv - ov)
        if abs_diff <= _TOL * max(1.0, abs(ov)):
            unchanged += 1
            continue
        pct = None if ov == 0 else (nv - ov) / abs(ov) * 100.0
        changed.append({
            "rule_id": rule_id, "name": n.get("name"), "unit": unit,
            "quantity_type": n.get("quantity_type"),
            "old": ov, "new": nv, "abs": round(abs_diff, 9),
            "pct": None if pct is None else round(pct, 4),
            "status_change": None
            if o.get("status") == n.get("status")
            else f"{o.get('status')} → {n.get('status')}",
        })
    return {
        "added": [{"rule_id": p.get("rule_id"), "name": p.get("name"),
                   "value": p.get("value"), "unit": p.get("unit"),
                   "quantity_type": p.get("quantity_type")}
                  for p in added],
        "removed": [{"rule_id": p.get("rule_id"), "name": p.get("name"),
                     "value": p.get("value"), "unit": p.get("unit"),
                     "quantity_type": p.get("quantity_type")}
                    for p in removed],
        "changed": changed,
        "unchanged_count": unchanged,
    }


def compare_revisions(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Informe de cambios entre dos revisiones (§10).

    Combina tres vistas del mismo cambio:

    1. ``model_changes``: diferencias geométricas por entidad (§8.7
       heredado: nuevas, eliminadas, modificadas y totales).
    2. ``partida_changes``: diferencias por partida de cantidades, con
       importes absolutos y porcentuales (solo si ambas revisiones
       tienen informe QTO).
    3. ``by_level_zone``: agregación de los cambios por planta y zona
       (entidades añadidas/eliminadas/modificadas y deltas de área,
       volumen y longitud en la base común).

    Y una cuarta sección OBLIGATORIA en toda comparación: ``rule_changes``
    —si el perfil o los parámetros cambiaron entre revisiones, el
    informe lo dice arriba y NO atribuye esas diferencias a la
    geometría (§8.7).

    Exige la MISMA base de unidades en ambos snapshots: comparar
    números capturados en bases distintas es mentir con decimales.
    """
    old_meas = old.get("measurement") or {}
    new_meas = new.get("measurement") or {}
    reasons: list[str] = []
    if old_meas.get("unit_base") != new_meas.get("unit_base"):
        reasons.append(
            f"unit_base distinta: {old_meas.get('unit_base')!r} frente a "
            f"{new_meas.get('unit_base')!r}; recaptura una de las dos "
            "revisiones en la misma base para comparar")
    if old.get("schema") != new.get("schema"):
        reasons.append(f"esquema distinto: {old.get('schema')!r} frente a "
                       f"{new.get('schema')!r}")
    if reasons:
        raise RevisionError(
            "Revisiones no comparables: " + "; ".join(reasons) + ".")

    warnings: list[str] = []
    if old_meas.get("include_hidden") != new_meas.get("include_hidden"):
        warnings.append(
            "include_hidden distinto entre revisiones: los totales pueden "
            "diferir por entidades ocultas, no por cambios reales")
    if old_meas.get("truncated") or new_meas.get("truncated"):
        warnings.append(
            "al menos una revisión quedó TRUNCADA en su captura: el "
            "informe de cambios puede estar incompleto")

    old_snap = (old.get("embedded") or {}).get("snapshot") or {}
    new_snap = (new.get("embedded") or {}).get("snapshot") or {}
    model_changes = compare_snapshots(old_snap, new_snap)

    old_report = (old.get("embedded") or {}).get("report")
    new_report = (new.get("embedded") or {}).get("report")
    partida_changes = diff_partidas(old_report, new_report)
    if partida_changes is None:
        if old.get("qto") or new.get("qto"):
            warnings.append(
                "solo una de las revisiones tiene informe de cantidades: "
                "se comparan las mediciones, no las partidas")

    rule_changes: list[str] = []
    old_qto = old.get("qto") or {}
    new_qto = new.get("qto") or {}
    if old_qto and new_qto:
        for field in ("profile_id", "profile_version"):
            if old_qto.get(field) != new_qto.get(field):
                rule_changes.append(
                    f"{field}: {old_qto.get(field)!r} → "
                    f"{new_qto.get(field)!r}")
        old_hashes = (old.get("provenance") or {}).get("hashes") or {}
        new_hashes = (new.get("provenance") or {}).get("hashes") or {}
        if old_hashes.get("params_hash") != new_hashes.get("params_hash"):
            rule_changes.append("params_hash: parámetros con valores o "
                                "fuentes distintas entre revisiones")
        if old_hashes.get("profile_hash") != new_hashes.get("profile_hash"):
            rule_changes.append("profile_hash: el contenido del perfil "
                                "cambió entre revisiones")
    elif old_qto != new_qto:
        warnings.append(
            "solo una de las revisiones tiene contexto de reglas: no se "
            "puede atribuir el cambio a reglas ni a geometría")

    if rule_changes:
        warnings.append(
            "rule_changes no vacío: parte de las diferencias proviene de "
            "REGLAS/PARÁMETROS, no de la geometría (§8.7)")

    changed_entities = len(model_changes.get("changed") or [])
    summary = {
        "same_geometry": model_changes.get("same_geometry"),
        "geometry_added": len(model_changes.get("added") or []),
        "geometry_removed": len(model_changes.get("removed") or []),
        "geometry_changed": changed_entities,
        "partidas_added": len((partida_changes or {}).get("added") or []),
        "partidas_removed": len((partida_changes or {}).get("removed") or [])
        if partida_changes else 0,
        "partidas_changed": len((partida_changes or {}).get("changed") or []),
        "rule_changes": len(rule_changes),
    }
    return {
        "engine": _ENGINE,
        "old_revision": _revision_ref(old),
        "new_revision": _revision_ref(new),
        "unit_base": old_meas.get("unit_base"),
        "model_changes": model_changes,
        "partida_changes": partida_changes,
        "by_level_zone": entity_changes_by_level_zone(old_snap, new_snap),
        "rule_changes": rule_changes,
        "summary": summary,
        "warnings": warnings,
    }


def _revision_ref(revision: dict[str, Any]) -> dict[str, Any]:
    return {
        "revision_id": revision.get("revision_id"),
        "name": revision.get("name"),
        "created_at": revision.get("created_at"),
        "hashes": (revision.get("provenance") or {}).get("hashes") or {},
        "revision_hash": (revision.get("provenance") or {})
        .get("revision_hash"),
    }


# ----------------------------------------------------------------------
# Informes legibles (markdown y CSV)
# ----------------------------------------------------------------------

def _fmt(value: Any, unit: str | None = None) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        text = f"{value:,.4f}".rstrip("0").rstrip(".")
        return f"{text} {unit or ''}".strip()
    return f"{value} {unit or ''}".strip()


def comparison_markdown(comparison: dict[str, Any]) -> str:
    """Informe de cambios en Markdown (reproducible y legible).

    Sección por planta/zona y por partida (§10). Todo dato mostrado
    procede de la comparación: nada se inventa aquí.
    """
    old_ref = comparison.get("old_revision") or {}
    new_ref = comparison.get("new_revision") or {}
    unit_base = comparison.get("unit_base") or "?"
    lines: list[str] = [
        "# Informe de cambios entre revisiones",
        "",
        f"- Referencia: **{old_ref.get('revision_id')}** "
        f"({old_ref.get('name') or 'sin nombre'}, "
        f"{old_ref.get('created_at') or '?'})",
        f"- Actual: **{new_ref.get('revision_id')}** "
        f"({new_ref.get('name') or 'sin nombre'}, "
        f"{new_ref.get('created_at') or '?'})",
        f"- Base de unidades: {unit_base}",
        "",
    ]
    rule_changes = comparison.get("rule_changes") or []
    if rule_changes:
        lines += ["## Cambios de reglas (antes de leer el resto)", ""]
        lines += [f"- {c}" for c in rule_changes]
        lines += [
            "",
            "> Estas diferencias provienen de reglas o parámetros, no "
            "necesariamente de la geometría (§8.7).",
            "",
        ]
    changes = comparison.get("partida_changes") or {}
    lines += ["## Cambios por partida", ""]
    if not changes:
        lines += ["(Sin comparación de partidas: alguna revisión no tenía "
                  "informe de cantidades.)", ""]
    else:
        lines += ["| Partida | Regla | Antes | Ahora | Dif. | % | Unidad |",
                  "|---|---|---|---|---|---|---|"]
        for p in changes.get("added") or []:
            lines.append(f"| {p.get('name')} (nueva) | "
                         f"{p.get('rule_id')} | — | "
                         f"{_fmt(p.get('value'))} | — | — | "
                         f"{p.get('unit') or ''} |")
        for p in changes.get("removed") or []:
            lines.append(f"| {p.get('name')} (eliminada) | "
                         f"{p.get('rule_id')} | "
                         f"{_fmt(p.get('value'))} | — | — | — | "
                         f"{p.get('unit') or ''} |")
        for p in changes.get("changed") or []:
            lines.append(f"| {p.get('name')} | {p.get('rule_id')} | "
                         f"{_fmt(p.get('old'))} | {_fmt(p.get('new'))} | "
                         f"{_fmt(p.get('abs'))} | "
                         f"{_fmt(p.get('pct'))} | {p.get('unit') or ''} |")
        unchanged = changes.get("unchanged_count") or 0
        lines += ["", f"Sin cambios: {unchanged} partida(s).", ""]
    lines += ["## Cambios por planta y zona", ""]
    buckets = comparison.get("by_level_zone") or []
    if not any(b.get("pieces_added") or b.get("pieces_removed")
               or b.get("pieces_changed") for b in buckets):
        lines += ["(Sin cambios de piezas por planta/zona.)", ""]
    else:
        lines += ["| Planta | Zona | Altas | Bajas | Modificadas | "
                  "Δ Área | Δ Volumen | Δ Longitud |",
                  "|---|---|---|---|---|---|---|---|"]
        for b in buckets:
            if not (b.get("pieces_added") or b.get("pieces_removed")
                    or b.get("pieces_changed")):
                continue
            lines.append(
                f"| {b.get('level')} | {b.get('zone')} | "
                f"{b.get('pieces_added')} | {b.get('pieces_removed')} | "
                f"{b.get('pieces_changed')} | "
                f"{_fmt(b.get('area_net_delta'), unit_base + '2')} | "
                f"{_fmt(b.get('volume_delta'), unit_base + '3')} | "
                f"{_fmt(b.get('length_delta'), unit_base)} |")
        lines.append("")
    model = comparison.get("model_changes") or {}
    totals = model.get("totals_diff") or {}
    lines += ["## Totales del modelo", ""]
    if not totals:
        lines += ["(Sin cambios en los totales.)", ""]
    else:
        lines += ["| Métrica | Antes | Ahora | Dif. | % |",
                  "|---|---|---|---|---|"]
        for metric, diff in sorted(totals.items()):
            lines.append(
                f"| {metric} | {_fmt(diff.get('old'))} | "
                f"{_fmt(diff.get('new'))} | {_fmt(diff.get('abs'))} | "
                f"{_fmt(diff.get('pct'))} |")
        lines.append("")
    warnings = comparison.get("warnings") or []
    if warnings:
        lines += ["## Advertencias", ""]
        lines += [f"- {w}" for w in warnings]
        lines.append("")
    summary = comparison.get("summary") or {}
    lines += [
        "## Resumen", "",
        f"- Entidades: {summary.get('geometry_changed')} modificadas, "
        f"{summary.get('geometry_added')} nuevas, "
        f"{summary.get('geometry_removed')} eliminadas.",
        f"- Partidas: {summary.get('partidas_changed')} modificadas, "
        f"{summary.get('partidas_added')} nuevas, "
        f"{summary.get('partidas_removed')} eliminadas.",
        f"- Geometría idéntica: "
        f"{'sí' if summary.get('same_geometry') else 'no'}.",
        "",
    ]
    return "\n".join(lines)


def comparison_csv(comparison: dict[str, Any]) -> str:
    """Comparación en CSV plano (; y decimales '.', Excel es-ES).

    Una fila por cambio con la vista a la que pertenece
    (partida/planta-zona/total): hoja única, filtrable.
    """
    rows: list[list[Any]] = [["vista", "clave", "detalle", "antes",
                              "despues", "dif_abs", "dif_pct", "unidad"]]
    changes = comparison.get("partida_changes") or {}
    for p in changes.get("added") or []:
        rows.append(["partida", p.get("rule_id"), p.get("name"), "",
                     p.get("value"), "", "", p.get("unit")])
    for p in changes.get("removed") or []:
        rows.append(["partida", p.get("rule_id"), p.get("name"),
                     p.get("value"), "", "", "", p.get("unit")])
    for p in changes.get("changed") or []:
        rows.append(["partida", p.get("rule_id"), p.get("name"),
                     p.get("old"), p.get("new"), p.get("abs"),
                     p.get("pct"), p.get("unit")])
    for b in comparison.get("by_level_zone") or []:
        if not (b.get("pieces_added") or b.get("pieces_removed")
                or b.get("pieces_changed")):
            continue
        rows.append(["planta_zona", f"{b.get('level')} / {b.get('zone')}",
                     f"+{b.get('pieces_added')} "
                     f"-{b.get('pieces_removed')} "
                     f"~{b.get('pieces_changed')}",
                     "", b.get("area_net_delta"), "", "",
                     f"area_{comparison.get('unit_base')}2"])
        rows.append(["planta_zona", f"{b.get('level')} / {b.get('zone')}",
                     "volumen", "", b.get("volume_delta"), "", "",
                     f"{comparison.get('unit_base')}3"])
        rows.append(["planta_zona", f"{b.get('level')} / {b.get('zone')}",
                     "longitud", "", b.get("length_delta"), "", "",
                     f"{comparison.get('unit_base')}"])
    for metric, diff in sorted(
            ((comparison.get("model_changes") or {}).get("totals_diff")
             or {}).items()):
        rows.append(["total", metric, "", diff.get("old"), diff.get("new"),
                     diff.get("abs"), diff.get("pct"), ""])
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
                if ";" in text or "\n" in text or '"' in text:
                    text = '"' + text.replace('"', '""') + '"'
                cells.append(text)
        out.append(";".join(cells))
    return "\n".join(out) + "\n"


def revision_markdown(revision: dict[str, Any]) -> str:
    """Dossier legible de UNA revisión (estado, contenido, procedencia)."""
    measurement = revision.get("measurement") or {}
    qto = revision.get("qto")
    hashes = (revision.get("provenance") or {}).get("hashes") or {}
    lines = [
        f"# Revisión {revision.get('revision_id')}",
        "",
        f"- Nombre: **{revision.get('name')}**",
        f"- Autor: {revision.get('author') or '—'}",
        f"- Creada: {revision.get('created_at') or '?'}",
        f"- Modelo: {(revision.get('model') or {}).get('title') or '—'}",
        f"- Base de unidades: {measurement.get('unit_base')}",
        f"- Entidades medidas: {measurement.get('entity_count')}"
        + (" (TRUNCADA)" if measurement.get("truncated") else ""),
        f"- Hash del snapshot: `{hashes.get('snapshot_hash')}`",
        f"- Hash de la revisión: "
        f"`{(revision.get('provenance') or {}).get('revision_hash')}`",
        "",
    ]
    if revision.get("description"):
        lines += [str(revision["description"]), ""]
    totals = measurement.get("totals") or {}
    if totals:
        lines += ["## Totales del modelo", "",
                  "| Métrica | Valor |", "|---|---|"]
        for metric in sorted(totals):
            lines.append(f"| {metric} | {_fmt(totals[metric])} |")
        lines.append("")
    rows = _classification_rows(measurement.get("by_classification"))
    if rows:
        lines += ["## Área por clasificación", "",
                  "| Clasificación | Área |", "|---|---|"]
        for cls, area in rows:
            lines.append(f"| {cls} | {_fmt(area)} |")
        lines.append("")
    if qto:
        lines += ["## Cantidades", "",
                  f"- Perfil: **{qto.get('profile_id')}** "
                  f"(versión {qto.get('profile_version')})",
                  f"- Partidas: {qto.get('partida_count')} "
                  f"({qto.get('omitted_count')} omitidas)",
                  f"- Hash de parámetros: `{hashes.get('params_hash')}`",
                  ""]
        summary = qto.get("summary") or {}
        levels = summary.get("by_level") or {}
        if levels:
            lines += ["### Por planta", "", "| Planta | Magnitud |",
                      "|---|---|"]
            for level in sorted(levels):
                lines.append(f"| {level} | {_fmt(levels[level])} |")
            lines.append("")
    else:
        lines += ["## Cantidades", "",
                  "(Revisión de mediciones: sin informe de cantidades.)", ""]
    return "\n".join(lines)
