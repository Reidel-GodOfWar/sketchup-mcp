"""doc_engine.py — Asistente de documentación de proyecto (v1.10.0).

Professional Workflow (ROADMAP §10): el asistente ENSAMBLA la
documentación del proyecto a partir de fuentes existentes (estado del
modelo, mediciones v1.7, partidas v1.8, auditorías v1.9, revisiones
v1.10, clasificación) y la presenta como informe Markdown reproducible
en máquina y legible por personas.

Tres reglas innegociables (criterios §10):

1. NADA SE INVENTA. Cada dato mostrado proviene de una parte entregada
   por el llamador; lo que falta se declara «No disponible» con la
   forma de conseguirlo. El asistente redacta, no calcula.
2. LA PROCEDENCIA VIAJA CON EL DOCUMENTO: cada sección cita sus
   fuentes (hashes de snapshot/informe/revisiones cuando existen).
3. SIN SERVICIOS EXTERNOS: Markdown + JSON generados localmente; el
   usuario decide dónde guardarlos (write_file audita la escritura).

La función principal es PURA (sin E/S, sin bridge): las herramientas
MCP (tools_docs.py) recopilan las partes y este módulo las compone.
Los tests unitarios alimentan partes sintéticas directamente.
"""

from __future__ import annotations

from typing import Any

SCHEMA = "doc_engine/1.0"

_SECTIONS = [
    ("objeto", "1. Objeto y alcance"),
    ("modelo", "2. Estado del modelo"),
    ("mediciones", "3. Mediciones del modelo"),
    ("partidas", "4. Cantidades y partidas"),
    ("revisiones", "5. Historial de revisiones"),
    ("comparacion", "6. Comparación de revisiones"),
    ("clasificacion", "7. Clasificación semántica"),
    ("auditoria", "8. Auditoría y calidad"),
    ("procedencia", "9. Trazabilidad y procedencia"),
    ("advertencias", "10. Advertencias y limitaciones"),
    ("anexos", "Anexo A. Fuentes y formatos"),
]

_MISSING = ("No disponible: {how}. Esta sección NO se rellena con "
            "suposiciones; se completa al ejecutar la fuente.")


def _fmt(value: Any, unit: str | None = None) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        text = f"{value:,.4f}".rstrip("0").rstrip(".")
        return f"{text} {unit or ''}".strip()
    return f"{value} {unit or ''}".strip()


def _kv_table(rows: list[tuple[str, str]]) -> list[str]:
    return ["| Campo | Valor |", "|---|---|"] + [
        f"| {k} | {v} |" for k, v in rows
    ]


def _missing(warnings: list[str], section: str, how: str) -> list[str]:
    warnings.append(f"{section}: {_MISSING.format(how=how)}")
    return [f"> {_MISSING.format(how=how)}", ""]


# ----------------------------------------------------------------------
# Secciones
# ----------------------------------------------------------------------

def _sec_objeto(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    title = parts.get("title") or "Proyecto SketchUp"
    lines = [
        f"Documentación del proyecto **{title}** generada por el "
        "asistente de SketchUp MCP.",
        "",
    ]
    if parts.get("description"):
        lines += [str(parts["description"]), ""]
    if parts.get("author"):
        lines.append(f"Autor declarado: {parts['author']}.")
    lines += [
        f"Fecha de generación: {parts.get('date') or 'sin fecha'}.",
        "",
        "Este documento resume el estado verificado del modelo en el "
        "momento de su generación. Cada sección cita su fuente; nada "
        "de lo aquí expuesto es estimación del asistente.",
        "",
    ]
    return lines


def _sec_modelo(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    model = parts.get("model")
    if not model:
        return _missing(warnings, "modelo",
                        "ejecuta get_model_stats o pásalo en 'model'")
    rows = [("Título", model.get("title") or "—"),
            ("Entidades", model.get("entities")),
            ("Capas/etiquetas", model.get("layers")),
            ("Selección actual", model.get("selection")),
            ("Modificado sin guardar",
             "sí" if model.get("modified") else "no")]
    return _kv_table([(k, v if isinstance(v, str) else _fmt(v))
                      for k, v in rows]) + [""]



def _classification_rows(value: Any) -> list[tuple[str, Any]]:
    """(clasificación, área) desde by_classification: el plugin devuelve
    una LISTA de {classification, area, volume, count}; se acepta
    también la forma dict {clasificación: área}."""
    if isinstance(value, dict):
        return [(str(k), v) for k, v in sorted(value.items())]
    rows = []
    for row in value or []:
        if isinstance(row, dict):
            rows.append((str(row.get("classification") or "other"),
                         row.get("area")))
    rows.sort(key=lambda r: r[0])
    return rows

def _sec_mediciones(parts: dict[str, Any],
                    warnings: list[str]) -> list[str]:
    meas = parts.get("measurements")
    if not meas:
        return _missing(warnings, "mediciones",
                        "captura con get_model_measurements o "
                        "capture_measurement_snapshot")
    totals = meas.get("totals") or {}
    counts = meas.get("counts") or {}
    by_class_rows = _classification_rows(meas.get("by_classification"))
    lines: list[str] = []
    if totals:
        lines += ["**Totales del modelo**", "", "| Métrica | Valor |",
                  "|---|---|"]
        for metric in sorted(totals):
            lines.append(f"| {metric} | {_fmt(totals[metric])} |")
        lines.append("")
    if by_class_rows:
        lines += ["**Área por clasificación**", "",
                  "| Clasificación | Área |", "|---|---|"]
        for cls, area in by_class_rows:
            lines.append(f"| {cls} | {_fmt(area)} |")
        lines.append("")
    if counts:
        compact = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        lines += [f"**Recuentos**: {compact}.", ""]
    provenance = meas.get("provenance") or {}
    if provenance.get("plugin"):
        lines += [f"Medido por el plugin v{provenance['plugin']}.", ""]
    if not (totals or counts or by_class):
        lines += ["(Sin métricas disponibles en la fuente.)", ""]
    return lines


def _sec_partidas(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    report = parts.get("qto_report")
    if not report:
        return _missing(warnings, "partidas",
                        "ejecuta run_quantity_takeoff y pásalo en "
                        "'qto_report'")
    profile = report.get("profile") or {}
    partidas = report.get("partidas") or []
    summary = report.get("summary") or {}
    lines = [
        f"Perfil de reglas: **{profile.get('profile_id')}** "
        f"(versión {profile.get('version')}).",
        "",
    ]
    emitted = [p for p in partidas if not p.get("omitted")]
    omitted = [p for p in partidas if p.get("omitted")]
    if emitted:
        lines += ["| Partida | Regla | Valor | Unidad | Tipo |",
                  "|---|---|---|---|---|"]
        for p in emitted:
            lines.append(
                f"| {p.get('name')} | `{p.get('rule_id')}` | "
                f"{_fmt(p.get('value'))} | {p.get('unit') or ''} | "
                f"{p.get('quantity_type')} |")
        lines.append("")
    if omitted:
        lines += ["**Partidas omitidas** (parámetros sin fuente o sin "
                  "datos del modelo; NO se inventan valores):", ""]
        for p in omitted:
            lines.append(f"- `{p.get('rule_id')}` "
                         f"({p.get('name')}): "
                         f"{'; '.join(p.get('warnings') or ['sin advertencia'])}")
        lines.append("")
    by_level = summary.get("by_level") or {}
    if by_level:
        lines += ["**Por planta**", "", "| Planta | Magnitud |",
                  "|---|---|"]
        for level in sorted(by_level):
            lines.append(f"| {level} | {_fmt(by_level[level])} |")
        lines.append("")
    by_type = summary.get("by_quantity_type") or {}
    if by_type:
        compact = ", ".join(
            f"{k}: {v.get('partidas')} partida(s)" for k, v in
            sorted(by_type.items()))
        lines += [f"**Tipos de cantidad**: {compact}.", ""]
    return lines


def _sec_revisiones(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    revisions = parts.get("revisions")
    if revisions is None:
        return _missing(warnings, "revisiones",
                        "guarda la primera con save_revision y lista con "
                        "list_revisions")
    if not revisions:
        return ["(Todavía no hay revisiones guardadas: la primera "
                "`save_revision` crea el historial.)", ""]
    lines = ["| Revisión | Nombre | Fecha | Planta base | Entidades | "
             "Partidas | Hash del contenido |",
             "|---|---|---|---|---|---|---|"]
    for rev in revisions:
        measurement = rev.get("measurement") or {}
        qto = rev.get("qto") or {}
        revision_hash = (rev.get("provenance") or {}).get("revision_hash") \
            or "—"
        lines.append(
            f"| {rev.get('revision_id')} | {rev.get('name') or '—'} | "
            f"{rev.get('created_at') or '?'} | "
            f"{measurement.get('unit_base') or '?'} | "
            f"{measurement.get('entity_count')} | "
            f"{qto.get('partida_count', '—')} | `{revision_hash[:16]}…` |")
    lines += ["", "El hash de contenido permite certificar que dos "
              "revisiones miden exactamente el mismo estado (§10).", ""]
    return lines


def _sec_comparacion(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    comparison = parts.get("comparison")
    if not comparison:
        return _missing(warnings, "comparacion",
                        "ejecuta compare_revisions con dos revisiones")
    from .qto_revisions import comparison_markdown
    body = comparison_markdown(comparison).splitlines()
    return [line[3:] if line.startswith("# ") else line
            for line in body] + [""]


def _sec_clasificacion(parts: dict[str, Any],
                       warnings: list[str]) -> list[str]:
    schema = parts.get("classification_schema")
    if not schema:
        return _missing(warnings, "clasificacion",
                        "ejecuta export_classification_schema")
    vocab = schema.get("vocabulary") or []
    lines = ["Vocabulario de clases v1.7 y su candidatura IFC "
             "(INVESTIGACIÓN, sin validación de interoperabilidad):", "",
             "| Clase | Definición | Candidato IFC (no validado) |",
             "|---|---|---|"]
    for entry in vocab:
        lines.append(
            f"| {entry.get('class')} | {entry.get('definition_es')} | "
            f"{entry.get('ifc_candidate') or '—'} |")
    lines += ["", "Los proyectos de clasificación tipo Uniclass/OmniClass "
              "exigen sus tablas oficiales: no se inventan códigos "
              "(ver docs/INTEROPERABILIDAD.md).", ""]
    return lines


def _sec_auditoria(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    audit = parts.get("audit")
    if not audit:
        return _missing(warnings, "auditoria",
                        "ejecuta validate_model (solo lectura)")
    issues = audit.get("issues") or []
    modified = "sí" if audit.get("model_modified") else "no"
    lines = [
        f"Auditoría de solo lectura (el modelo NO se modificó: "
        f"model_modified={modified}).",
        "",
    ]
    if not issues:
        lines += ["Sin problemas detectados por las validaciones "
                  "activas.", ""]
        return lines
    by_sev: dict[str, list[dict[str, Any]]] = {}
    for issue in issues:
        by_sev.setdefault(str(issue.get("severity") or "?"), []).append(issue)
    for sev in ("error", "warning", "info"):
        group = by_sev.get(sev)
        if not group:
            continue
        lines.append(f"**{sev} ({len(group)})**")
        lines.append("")
        for issue in group:
            lines.append(f"- {issue.get('type') or 'issue'}: "
                         f"{issue.get('message') or ''}")
        lines.append("")
    return lines


def _sec_procedencia(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    prov = parts.get("provenance") or {}
    lines: list[str] = []
    if prov:
        lines += ["| Fuente | Identificador / hash |", "|---|---|"]
        for name, value in sorted(prov.items()):
            lines.append(f"| {name} | `{value}` |")
        lines.append("")
    else:
        lines += ["(Sin hashes de procedencia aportados: pasa "
                  "'provenance' con los hashes de snapshot/informe para "
                  "completar esta tabla.)", ""]
    lines += [
        "Reglas de trazabilidad aplicadas: entidades medidas con "
        "identificadores persistentes cuando existen, reglas "
        "versionadas con fuente-autor-fecha (§8.1), tipos de cantidad "
        "separados (exacta/derivada/estimada/compra, §8.2) y "
        "advertencias conservadas de todas las fuentes.",
        "",
    ]
    return lines


def _sec_advertencias(parts: dict[str, Any],
                      warnings: list[str]) -> list[str]:
    lines: list[str] = []
    sources = {
        "mediciones": (parts.get("measurements") or {}).get("warnings"),
        "partidas": _report_warnings(parts.get("qto_report")),
        "comparacion": (parts.get("comparison") or {}).get("warnings"),
    }
    for source, items in sources.items():
        for item in items or []:
            lines.append(f"- [{source}] {item}")
    for extra in parts.get("limits") or []:
        lines.append(f"- {extra}")
    if not lines:
        lines.append("- Sin advertencias registradas por las fuentes "
                     "aportadas.")
    return lines + ["", "Las estimaciones y cantidades de compra son "
                     "hipótesis de trabajo con fuente declarada; nunca "
                     "mediciones geométricas del modelo (§8.2).", ""]


def _report_warnings(report: dict[str, Any] | None) -> list[str]:
    if not report:
        return []
    out = list(report.get("snapshot_warnings") or [])
    for p in report.get("partidas") or []:
        for w in p.get("warnings") or []:
            out.append(f"{p.get('rule_id')}: {w}")
    return out


def _sec_anexos(parts: dict[str, Any], warnings: list[str]) -> list[str]:
    return [
        "Fuentes de este documento: herramientas MCP de SketchUp "
        "(get_model_stats, get_model_measurements/capture_measurement_"
        "snapshot, run_quantity_takeoff, validate_model, save_revision/"
        "list_revisions, compare_revisions, export_classification_schema).",
        "",
        "Formatos de exportación verificables: CSV, JSON, XLSX (informes "
        "QTO), JSON/Markdown/CSV (revisiones y comparaciones), JSON "
        "(diccionario de clasificación). La interoperabilidad IFC es "
        "INVESTIGACIÓN documentada, no una capacidad prometida "
        "(docs/INTEROPERABILIDAD.md).",
        "",
    ]


# ----------------------------------------------------------------------
# Ensamblado
# ----------------------------------------------------------------------

def assemble_documentation(parts: dict[str, Any]) -> dict[str, Any]:
    """Compone la documentación del proyecto a partir de sus partes.

    Devuelve ``{markdown, sections, warnings, provenance, schema}``.
    ``sections`` mapea id de sección → líneas (para respuestas
    estructuradas); ``warnings`` recoge todo lo no disponible y las
    advertencias heredadas; nada se inventa (criterios §10).
    """
    warnings: list[str] = []
    builders = {
        "objeto": _sec_objeto,
        "modelo": _sec_modelo,
        "mediciones": _sec_mediciones,
        "partidas": _sec_partidas,
        "revisiones": _sec_revisiones,
        "comparacion": _sec_comparacion,
        "clasificacion": _sec_clasificacion,
        "auditoria": _sec_auditoria,
        "procedencia": _sec_procedencia,
        "advertencias": _sec_advertencias,
        "anexos": _sec_anexos,
    }
    sections: dict[str, list[str]] = {}
    for key, heading in _SECTIONS:
        sections[key] = [f"## {heading}", ""] + builders[key](parts,
                                                               warnings)
    title = parts.get("title") or "Proyecto SketchUp"
    header = [
        f"# Documentación de proyecto — {title}",
        "",
        f"Asistente de documentación v{SCHEMA.split('/')[1]} "
        "(SketchUp MCP v1.10).",
        "",
        "## Índice",
        "",
    ]
    for i, (_, heading) in enumerate(_SECTIONS):
        header.append(heading if heading.startswith("Anexo")
                      else f"{i + 1}. {heading}")
    header.append("")
    markdown = "\n".join(header + [line for key in
                                    [k for k, _ in _SECTIONS]
                                    for line in sections[key]])
    return {
        "schema": SCHEMA,
        "title": title,
        "markdown": markdown,
        "sections": {key: "\n".join(lines)
                     for key, lines in sections.items()},
        "warnings": warnings,
        "provenance": parts.get("provenance") or {},
    }
