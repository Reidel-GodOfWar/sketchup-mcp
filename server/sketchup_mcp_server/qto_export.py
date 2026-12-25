"""qto_export.py — Exportación de informes QTO (v1.8.0): CSV, JSON y XLSX.

Sin dependencias externas (política §3.11 de AGENTS): el XLSX se genera
con zipfile + XML mínimos del estándar SpreadsheetML (cadenas inline, sin
sharedStrings), suficiente para Excel/LibreOffice y verificable byte a
byte (sello temporal fijo en el ZIP: el mismo informe produce el mismo
archivo → reproducibilidad §8 criterios).

Formatos:
- CSV: separador ';' y decimales '.' (convención es-ES para abrirlo en
  Excel; el JSON es el formato máquina).
- JSON: informe completo con claves ordenadas (canónico).
- XLSX: cuatro hojas — Resumen, Partidas, Parámetros y Advertencias.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any

# Estampado fijo del ZIP → bytes reproducibles para el mismo informe.
_ZIP_DATE = (1980, 1, 1, 0, 0, 0)

_CSV_COLUMNS = [
    "partida_id", "nombre", "tipo_cantidad", "estado", "valor", "unidad",
    "base_reglas", "formula", "entidades_origen", "advertencias",
]


def export_csv(report: dict[str, Any]) -> str:
    """Hoja de partidas como CSV (';', decimales '.')."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(_CSV_COLUMNS)
    for partida in report.get("partidas") or []:
        basis = ",".join(partida.get("basis") or [])
        warnings = " | ".join(partida.get("warnings") or [])
        entities = ",".join(
            str(r.get("persistent_id") or r.get("id"))
            for r in partida.get("entity_refs") or [])
        writer.writerow([
            partida.get("rule_id"), partida.get("name"),
            partida.get("quantity_type"), partida.get("status"),
            partida.get("value"), partida.get("unit"),
            basis, partida.get("formula_text"), entities, warnings,
        ])
    return buf.getvalue()


def export_json(report: dict[str, Any]) -> str:
    """Informe completo como JSON canónico (claves ordenadas)."""
    return json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2)


# ----------------------------------------------------------------------
# XLSX mínimo (SpreadsheetML con cadenas inline)
# ----------------------------------------------------------------------

def _col_letter(index: int) -> str:
    """0 → 'A', 25 → 'Z', 26 → 'AA'..."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def _cell_xml(row: int, col: int, value: Any) -> str:
    ref = f"{_col_letter(col)}{row}"
    if value is None:
        return f'<c r="{ref}"/>'
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int, float)):
        text = repr(float(value)) if isinstance(value, float) else str(value)
        return f'<c r="{ref}"><v>{text}</v></c>'
    escaped = (str(value).replace("&", "&amp;").replace("<", "&lt;")
               .replace(">", "&gt;").replace('"', "&quot;"))
    preserve = ' xml:space="preserve"' if escaped != escaped.strip() else ""
    return (f'<c r="{ref}" t="inlineStr"><is><t{preserve}>'
            f'{escaped}</t></is></c>')


def _sheet_xml(rows: list[list[Any]]) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]
    for r, row in enumerate(rows, start=1):
        parts.append(f'<row r="{r}">')
        for c, value in enumerate(row):
            parts.append(_cell_xml(r, c, value))
        parts.append("</row>")
    parts.append("</sheetData></worksheet>")
    return "".join(parts)


def _content_types(sheets: list[str]) -> str:
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/{name}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/>' for name in sheets)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        'content-types">'
        '<Default Extension="rels" ContentType="application/vnd.'
        'openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>"
    )


def _root_rels() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
        '2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )


def _workbook_xml(sheets: list[str]) -> str:
    sheet_tags = "".join(
        f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>'
        for i, name in enumerate(sheets, start=1))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        '2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
        '2006/relationships">'
        f"<sheets>{sheet_tags}</sheets></workbook>"
    )


def _workbook_rels(sheets: list[str]) -> str:
    tags = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.'
        'org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/{name}.xml"/>'
        for i, name in enumerate(sheets, start=1))
    tags += (
        f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.'
        'openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
        f'2006/relationships">{tags}</Relationships>'
    )


_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
    '2006/main"><fonts count="1"><font><sz val="11"/><name val="Calibri"/>'
    "</font></fonts><fills count=\"1\"><fill><patternFill "
    'patternType="none"/></fill></fills><borders count="1"><border/></borders>'
    '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="1"><xf/>'
    "</cellXfs></styleSheet>"
)


def _partidas_rows(report: dict[str, Any]) -> list[list[Any]]:
    rows: list[list[Any]] = [[
        "partida_id", "nombre", "tipo_cantidad", "estado", "valor",
        "unidad", "formula", "base_reglas", "entidades_origen",
        "advertencias",
    ]]
    for p in report.get("partidas") or []:
        rows.append([
            p.get("rule_id"), p.get("name"), p.get("quantity_type"),
            p.get("status"), p.get("value"), p.get("unit"),
            p.get("formula_text"), ",".join(p.get("basis") or []),
            p.get("entity_ref_count"),
            " | ".join(p.get("warnings") or []),
        ])
    return rows


def _resumen_rows(report: dict[str, Any]) -> list[list[Any]]:
    summary = report.get("summary") or {}
    profile = report.get("profile") or {}
    repro = report.get("reproducibility") or {}
    rows: list[list[Any]] = [
        ["Informe de cantidades (QTO)"],
        ["perfil", profile.get("name")],
        ["perfil_id", profile.get("profile_id")],
        ["version_perfil", profile.get("version")],
        ["autor_perfil", profile.get("author")],
        ["base_unidades", report.get("quantity_base")],
        ["hash_snapshot", repro.get("snapshot_hash")],
        ["hash_perfil", repro.get("profile_hash")],
        ["hash_parametros", repro.get("params_hash")],
        ["determinista", repro.get("deterministic")],
        [],
        ["Resumen por tipo de cantidad", "partidas", "valor_total"],
    ]
    for qtype, data in sorted((summary.get("by_quantity_type") or {}).items()):
        rows.append([qtype, data.get("partidas"), data.get("value")])
    rows.append([])
    rows.append(["Área por clasificación (m2 equivalentes de la base)"])
    for cls, value in sorted((summary.get("area_by_classification") or {}).items()):
        rows.append([cls, value])
    rows.append([])
    rows.append(["Superficie+volumen+longitud por planta"])
    for level, value in sorted((summary.get("by_level") or {}).items()):
        rows.append([level, value])
    rows.append(["por zona"])
    for zone, value in sorted((summary.get("by_zone") or {}).items()):
        rows.append([zone, value])
    rows.append(["por disciplina"])
    for disc, value in sorted((summary.get("by_discipline") or {}).items()):
        rows.append([disc, value])
    return rows


def _params_rows(report: dict[str, Any]) -> list[list[Any]]:
    rows: list[list[Any]] = [[
        "partida", "parametro", "valor", "unidad", "fuente", "autor",
        "fecha", "notas",
    ]]
    seen: set[tuple[str, str]] = set()
    for p in report.get("partidas") or []:
        for spec in p.get("params_used") or []:
            key = (p.get("rule_id"), spec.get("name"))
            if key in seen:
                continue
            seen.add(key)
            rows.append([
                p.get("rule_id"), spec.get("name"), spec.get("value"),
                spec.get("unit"), spec.get("source"), spec.get("author"),
                spec.get("date"), spec.get("notes"),
            ])
    return rows


def _warnings_rows(report: dict[str, Any]) -> list[list[Any]]:
    rows: list[list[Any]] = [["partida", "advertencia", "notas_partida"]]
    for p in report.get("partidas") or []:
        for warning in p.get("warnings") or []:
            rows.append([p.get("rule_id"), warning, p.get("notes")])
    for warning in report.get("snapshot_warnings") or []:
        rows.append(["(snapshot)", warning, None])
    return rows


def export_xlsx(report: dict[str, Any]) -> bytes:
    """Informe como libro XLSX de 4 hojas (Resumen/Partidas/Parámetros/
    Advertencias). Bytes deterministas para el mismo informe."""
    sheets = {
        "hoja1": _resumen_rows(report),
        "hoja2": _partidas_rows(report),
        "hoja3": _params_rows(report),
        "hoja4": _warnings_rows(report),
    }
    names = list(sheets.keys())
    buffers = io.BytesIO()
    with zipfile.ZipFile(buffers, "w", zipfile.ZIP_DEFLATED) as zf:
        def add(name: str, content: str | bytes) -> None:
            info = zipfile.ZipInfo(name, date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            data = content.encode("utf-8") if isinstance(content, str) \
                else content
            zf.writestr(info, data)

        add("[Content_Types].xml", _content_types(names))
        add("_rels/.rels", _root_rels())
        add("xl/workbook.xml", _workbook_xml(names))
        add("xl/_rels/workbook.xml.rels", _workbook_rels(names))
        add("xl/styles.xml", _STYLES_XML)
        for i, name in enumerate(names, start=1):
            add(f"xl/worksheets/sheet{i}.xml", _sheet_xml(sheets[name]))
    return buffers.getvalue()
