"""qto_compare.py — Comparación de revisiones de reglas (v1.10.0).

El ROADMAP §10 exige comparar revisiones de REGLAS además de las de
modelo: saber qué cambió entre dos versiones de un perfil de cantidades
(partidas añadidas, eliminadas, fórmulas y parámetros modificados) es
la mitad de la explicación de un cambio de partida — la otra mitad es
la geometría (qto_revisions.compare_revisions se ocupa de ella y
advierte cuando ambas causas se mezclan, §8.7).

Comparación ESTRUCTURAL y declarativa: se contrastan los documentos
del perfil (dicts con reglas versionadas), nunca se ejecuta nada. Los
parámetros se comparan por valor Y por procedencia (fuente/autor/
fecha): un precio que cambia de fuente es un cambio de regla aunque
el número coincida.
"""

from __future__ import annotations

from typing import Any

from .qto_engine import QtoValidationError, validate_profile

_TOL = 1e-9


class ProfileCompareError(QtoValidationError):
    """Los documentos a comparar no son perfiles válidos."""


def _profile_id(profile: dict[str, Any]) -> str:
    return f"{(profile.get('profile_id') or '?')}" \
           f"@{(profile.get('version') or '?')}"


def _param_changes(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Diferencias de parámetros: valor, unidad y PROCEDENCIA.

    La procedencia (fuente, autor, fecha) forma parte del contrato de
    una regla (§8.1): se reporta su cambio aunque el valor no cambie.
    """
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    changed: list[dict[str, Any]] = []
    for name in sorted(old.keys() & new.keys()):
        o, n = old[name] or {}, new[name] or {}
        diffs: dict[str, Any] = {}
        if not _num_eq(o.get("value"), n.get("value")):
            diffs["value"] = {"old": o.get("value"), "new": n.get("value")}
        if (o.get("unit") or None) != (n.get("unit") or None):
            diffs["unit"] = {"old": o.get("unit"), "new": n.get("unit")}
        for field in ("source", "author", "date"):
            if (o.get(field) or None) != (n.get(field) or None):
                diffs[field] = {"old": o.get(field), "new": n.get(field)}
        if diffs:
            changed.append({
                "param": name,
                "changes": diffs,
                "provenance_changed": any(k in diffs
                                          for k in ("source", "author",
                                                    "date")),
            })
    return {"added": added, "removed": removed, "changed": changed}


def _num_eq(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= _TOL * max(1.0, abs(float(a)))
    return a == b


def compare_profiles(old_profile: dict[str, Any],
                     new_profile: dict[str, Any]) -> dict[str, Any]:
    """Compara dos revisiones de un perfil de cantidades.

    Devuelve:

    - ``partidas``: añadidas, eliminadas y cambiadas (fórmula,
      unidad, tipo de cantidad, redondeo, ámbito, notas).
    - ``params``: añadidos, eliminados y cambiados, con procedencia.
    - ``profile_changes``: metadatos que cambiaron (nombre, autor...).
    - ``compatible``: True si una revisión de modelo ejecutada con el
      perfil antiguo se puede RE-EJECUTAR con el nuevo sin perder
      partidas (no hay partidas eliminadas ni fórmulas con métricas
      nuevas que el snapshot no traiga — se verifica por nombre de
      métrica referenciada).

    Ambos documentos pasan por validate_profile: no se compara basura.
    """
    for profile in (old_profile, new_profile):
        issues = validate_profile(profile)
        if issues:
            raise ProfileCompareError(
                f"Perfil inválido ({_profile_id(profile)}): "
                + "; ".join(issues))

    def _partida_index(profile: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {p.get("rule_id"): p
                for p in profile.get("partidas") or []}

    old_p, new_p = _partida_index(old_profile), _partida_index(new_profile)
    added = sorted(new_p.keys() - old_p.keys())
    removed = sorted(old_p.keys() - new_p.keys())
    changed: list[dict[str, Any]] = []
    compatible = not removed

    for rule_id in sorted(old_p.keys() & new_p.keys()):
        o, n = old_p[rule_id], new_p[rule_id]
        diffs: dict[str, Any] = {}
        for field in ("name", "unit", "quantity_type", "formula",
                      "round_to", "scope", "notes",
                      "requires_measured_source"):
            ov = _stable(o.get(field))
            nv = _stable(n.get(field))
            if ov != nv:
                diffs[field] = {"old": ov, "new": nv}
        if diffs:
            changed.append({"rule_id": rule_id,
                            "name": n.get("name"), "changes": diffs})

    old_metrics = _profile_metrics(old_profile)
    new_metrics = _profile_metrics(new_profile)
    missing_metrics = sorted(new_metrics - old_metrics)
    if missing_metrics:
        compatible = False

    meta_changes: dict[str, Any] = {}
    for field in ("name", "author", "description", "currency"):
        ov, nv = old_profile.get(field), new_profile.get(field)
        if ov != nv:
            meta_changes[field] = {"old": ov, "new": nv}

    return {
        "engine": "qto_compare/1.0",
        "old": {"profile_id": old_profile.get("profile_id"),
                "version": old_profile.get("version")},
        "new": {"profile_id": new_profile.get("profile_id"),
                "version": new_profile.get("version")},
        "same_profile_id": old_profile.get("profile_id")
        == new_profile.get("profile_id"),
        "profile_changes": meta_changes or None,
        "partidas": {
            "added": [new_p[r] for r in added],
            "removed": [old_p[r] for r in removed],
            "changed": changed,
            "unchanged_count": len(old_p.keys() & new_p.keys())
            - len(changed),
        },
        "params": _param_changes(old_profile.get("params") or {},
                                 new_profile.get("params") or {}),
        "new_metrics_required": missing_metrics,
        "compatible": compatible,
        "note": ("compatible=true significa que un informe ejecutado con "
                 "la revisión antigua del perfil puede re-ejecutarse con "
                 "la nueva conservando sus partidas; no garantiza que los "
                 "VALORES coincidan (eso depende de la geometría y de los "
                 "parámetros)."),
    }


def _stable(value: Any) -> Any:
    """Representación comparable de fórmulas/ámbolos (dicts anidados)."""
    if isinstance(value, dict):
        return {k: _stable(v) for k, v in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_stable(v) for v in value]
    return value


def _profile_metrics(profile: dict[str, Any]) -> set[str]:
    """Métricas de snapshot que las fórmulas del perfil necesitan."""
    metrics: set[str] = set()
    for partida in profile.get("partidas") or []:
        _collect_metrics(partida.get("formula") or {}, metrics)
    return metrics


def _collect_metrics(node: Any, out: set[str]) -> None:
    if isinstance(node, dict):
        if "metric" in node and isinstance(node["metric"], str):
            out.add(node["metric"])
        for value in node.values():
            _collect_metrics(value, out)
    elif isinstance(node, list):
        for value in node:
            _collect_metrics(value, out)


def profile_changes_markdown(diff: dict[str, Any]) -> str:
    """La comparación de reglas en Markdown, con procedencia visible."""
    lines = [
        "# Comparación de revisiones de reglas",
        "",
        f"- Antes: **{_profile_id_ref(diff.get('old'))}**",
        f"- Ahora: **{_profile_id_ref(diff.get('new'))}**",
        "",
    ]
    partidas = diff.get("partidas") or {}
    lines += ["## Partidas", ""]
    for p in partidas.get("added") or []:
        lines.append(f"- AÑADIDA `{p.get('rule_id')}`: {p.get('name')} "
                     f"({p.get('quantity_type')}, {p.get('unit')})")
    for p in partidas.get("removed") or []:
        lines.append(f"- ELIMINADA `{p.get('rule_id')}`: {p.get('name')} — "
                     "los informes antiguos no se pueden re-ejecutar igual")
    for p in partidas.get("changed") or []:
        lines.append(f"- MODIFICADA `{p.get('rule_id')}` "
                     f"({p.get('name')}):")
        for field, change in (p.get("changes") or {}).items():
            lines.append(f"    - {field}: `{change.get('old')}` → "
                         f"`{change.get('new')}`")
    if not (partidas.get("added") or partidas.get("removed")
            or partidas.get("changed")):
        lines.append("- Sin cambios de partidas.")
    lines.append("")
    params = diff.get("params") or {}
    lines += ["## Parámetros", ""]
    for name in params.get("added") or []:
        lines.append(f"- AÑADIDO `{name}`")
    for name in params.get("removed") or []:
        lines.append(f"- ELIMINADO `{name}`")
    for change in params.get("changed") or []:
        provenance = " (procedencia)" if change.get("provenance_changed") \
            else ""
        lines.append(f"- MODIFICADO `{change.get('param')}`{provenance}:")
        for field, delta in (change.get("changes") or {}).items():
            lines.append(f"    - {field}: `{delta.get('old')}` → "
                         f"`{delta.get('new')}`")
    if not (params.get("added") or params.get("removed")
            or params.get("changed")):
        lines.append("- Sin cambios de parámetros.")
    lines.append("")
    missing = diff.get("new_metrics_required") or []
    if missing:
        lines += ["## Métricas nuevas exigidas por las fórmulas", ""]
        lines += [f"- `{m}` (ausente en la revisión anterior del perfil)"
                  for m in missing]
        lines.append("")
    lines += [
        f"Compatible para re-ejecución: "
        f"{'sí' if diff.get('compatible') else 'no'}.",
        "", str(diff.get("note") or ""), "",
    ]
    return "\n".join(lines)


def _profile_id_ref(ref: dict[str, Any] | None) -> str:
    ref = ref or {}
    return f"{ref.get('profile_id')}@{ref.get('version')}"
