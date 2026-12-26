"""interop.py — Interoperabilidad y clasificación alineada (v1.10.0).

ROADMAP §10: «Integración de formatos y esquemas abiertos según
capacidad comprobada» e «Investigación de interoperabilidad IFC y
clasificación alineada con estándares, SIN PROMETER compatibilidad BIM
antes de validarla».

Este módulo separa tajantemente tres niveles:

1. **PROBADO** (capacidad comprobada): exportaciones con tests
   (CSV/JSON/XLSX de informes; JSON/Markdown/CSV de revisiones) y el
   diccionario de datos de clasificación que aquí se define como
   ESQUEMA ABIERTO (JSON autocontenido, sin dependencias).
2. **DEPENDIENTE DE SKETCHUP**: export_model delega en el exportador
   de SketchUp (.ifc entre otros, Solo SketchUp Pro): capacidad de la
   INSTALACIÓN, verificable con cada versión, no de este proyecto.
3. **INVESTIGACIÓN** (candidaturas IFC): el mapeo clase→entidad IFC de
   la tabla siguiente es una CANDIDATURA documentada y etiquetada
   ``unvalidated`` en cada registro; NADA aquí promete roundtrip BIM.
   Los códigos Uniclass/OmniClass NO se incluyen: inventarlos violaría
   la regla de no inventar datos; se documenta cómo incorporarlos con
   las tablas oficiales (docs/INTEROPERABILIDAD.md).

La candidatura IFC usa entidades REALES de IFC4 (IfcWall, IfcSlab,
IfcDoor...); lo que no está validado es que el flujo completo
(clasificación → exportación → lectura por un tercero) conserve la
semántica. Esa validación exige un modelo de referencia y un lector
IFC externo: queda registrada como trabajo futuro.
"""

from __future__ import annotations

from typing import Any

from .qto_engine import canonical_hash

SCHEMA = "sketchup_mcp_classification/1.0"
CANDIDATE_STATUS = "unvalidated"

# ----------------------------------------------------------------------
# Vocabulario v1.7 (espejo del contrato Ruby: measurements.rb
# CLASSIFICATIONS; mantener sincronizado al añadir clases allí)
# ----------------------------------------------------------------------

CLASSIFICATION_VOCABULARY: list[dict[str, Any]] = [
    {"class": "wall", "es": "muro", "en": "wall",
     "definition_es": "Elemento vertical de cierre o soporte.",
     "tool": "create_wall",
     "ifc_candidate": "IfcWall"},
    {"class": "floor", "es": "suelo", "en": "floor",
     "definition_es": "Superficie horizontal de uso (no estructural).",
     "tool": "create_floor",
     "ifc_candidate": "IfcSlab"},
    {"class": "roof", "es": "cubierta", "en": "roof",
     "definition_es": "Cerramiento superior inclinado o plano.",
     "tool": "create_roof",
     "ifc_candidate": "IfcRoof"},
    {"class": "ceiling", "es": "techo", "en": "ceiling",
     "definition_es": "Cielo raso o falso techo.",
     "tool": None,
     "ifc_candidate": "IfcCovering"},
    {"class": "door", "es": "puerta", "en": "door",
     "definition_es": "Abertura o pieza de paso (marcador de abertura).",
     "tool": "create_opening",
     "ifc_candidate": "IfcDoor"},
    {"class": "window", "es": "ventana", "en": "window",
     "definition_es": "Abertura o pieza de iluminación (marcador).",
     "tool": "create_opening",
     "ifc_candidate": "IfcWindow"},
    {"class": "beam", "es": "viga", "en": "beam",
     "definition_es": "Elemento lineal horizontal de soporte.",
     "tool": "create_beam",
     "ifc_candidate": "IfcBeam"},
    {"class": "column", "es": "columna", "en": "column",
     "definition_es": "Elemento vertical de soporte.",
     "tool": "create_column",
     "ifc_candidate": "IfcColumn"},
    {"class": "slab", "es": "losa", "en": "slab",
     "definition_es": "Elemento horizontal estructural.",
     "tool": "create_slab",
     "ifc_candidate": "IfcSlab"},
    {"class": "staircase", "es": "escalera", "en": "stair",
     "definition_es": "Escalera o escalinata.",
     "tool": "create_staircase",
     "ifc_candidate": "IfcStair"},
    {"class": "room", "es": "habitación", "en": "room",
     "definition_es": "Contenedor espacial (agrupa, no se mide solo).",
     "tool": "create_room",
     "ifc_candidate": "IfcSpace"},
    {"class": "furniture", "es": "mobiliario", "en": "furniture",
     "definition_es": "Equipamiento o mobiliario.",
     "tool": None,
     "ifc_candidate": "IfcFurniture"},
    {"class": "other", "es": "otros", "en": "other",
     "definition_es": "Sin clase específica (incluye datums de "
                      "retículas y niveles, excluidos de mediciones).",
     "tool": None,
     "ifc_candidate": "IfcBuildingElementProxy"},
]

# Metadatos v1.7 que viajan con cada entidad clasificada: forman parte
# del contrato de intercambio del diccionario de datos.
METADATA_FIELDS: list[dict[str, str]] = [
    {"field": "discipline", "type": "string",
     "desc": "Disciplina (arquitectura, estructura, instalaciones...)."},
    {"field": "level", "type": "string",
     "desc": "Planta del edificio (capa 'N1 (+3.00 m)' de create_building_level)."},
    {"field": "zone", "type": "string",
     "desc": "Zona, ala o habitación funcional."},
    {"field": "system", "type": "string",
     "desc": "Sistema constructivo (bloque, drywall, hormigón...)."},
    {"field": "material", "type": "string", "desc": "Material principal."},
    {"field": "include", "type": "boolean",
     "desc": "Si la entidad cuenta para mediciones (datum = false)."},
    {"field": "review_state", "type": "enum",
     "desc": "proposed | confirmed | rejected (la IA no confirma en silencio)."},
    {"field": "source", "type": "string",
     "desc": "Procedencia: tool:<nombre> | manual | rule:<id> | ai_suggestion."},
    {"field": "classified_at", "type": "ISO-8601", "desc": "Fecha de clasificación."},
]


def classification_schema(
        observed: dict[str, int] | None = None,
        source: str | None = None) -> dict[str, Any]:
    """Diccionario de datos ABIERTO de la clasificación v1.7.

    Autocontenido (JSON sin dependencias) para que un tercero pueda
    interpretar cualquier exportación de mediciones/partidas de este
    proyecto: clases con definición bilingüe, metadatos con tipos y la
    candidatura IFC EXPLÍCITAMENTE no validada.

    Args:
        observed: Conteos por clase observados en un snapshot o
            informe del proyecto (``by_classification``); opcional.
        source: Referencia de la fuente observada (p. ej.
            ``snapshot:snap-0001``) para trazabilidad.
    """
    vocabulary = []
    for entry in CLASSIFICATION_VOCABULARY:
        vocabulary.append({
            "class": entry["class"], "es": entry["es"], "en": entry["en"],
            "definition_es": entry["definition_es"],
            "sketchup_tool": entry["tool"],
            "ifc_candidate": entry["ifc_candidate"],
            "ifc_candidate_status": CANDIDATE_STATUS,
        })
    schema = {
        "schema": SCHEMA,
        "description": "Diccionario de datos de la clasificación "
                       "semántica v1.7 de SketchUp MCP para "
                       "interoperabilidad con terceros.",
        "license_note": "Definiciones propias del proyecto (MIT); las "
                        "candidaturas IFC son mapeos informativos de "
                        "entidades estándar IFC4, no una afirmación de "
                        "compatibilidad.",
        "classes": vocabulary,
        "metadata_fields": METADATA_FIELDS,
        "observed": {
            "source": source,
            "counts": observed or {},
        },
        "ifc_research": {
            "status": "research",
            "validated": False,
            "roundtrip_tested": False,
            "notes": "La candidatura clase→entidad IFC4 no se ha "
                     "validado con exportadores ni lectores IFC "
                     "reales; no presume roundtrip BIM. Detalle y plan "
                     "de validación en docs/INTEROPERABILIDAD.md.",
        },
        "standards_alignment": {
            "uniclass": "pendiente: requiere las tablas oficiales "
                        "Uniclass 2015 (no se inventan códigos)",
            "omniclass": "pendiente: requiere las tablas oficiales "
                         "OmniClass (no se inventan códigos)",
        },
    }
    schema["content_hash"] = canonical_hash(
        {k: v for k, v in schema.items() if k != "content_hash"})
    return schema


def interop_status() -> dict[str, Any]:
    """Estado HONESTO de la interoperabilidad (criterios §10).

    Separa lo probado (con tests), lo dependiente de la instalación de
    SketchUp y la investigación en curso. Nada de esto exige un
    servicio externo obligatorio.
    """
    return {
        "schema": "sketchup_mcp_interop/1.0",
        "proven": {
            "description": "Capacidades con pruebas automatizadas "
                            "en este proyecto.",
            "qto_report_formats": ["csv", "json", "xlsx"],
            "revision_formats": ["json", "markdown", "csv"],
            "classification_schema": "JSON autocontenido "
                                      "(export_classification_schema)",
            "documentation": "Markdown estructurado "
                            "(generate_project_documentation)",
            "determinism": "hashes canónicos: mismo contenido → "
                           "mismos bytes (§8.6/§10)",
        },
        "installation_dependent": {
            "description": "Los delega el exportador de SketchUp "
                           "(export_model); su disponibilidad depende "
                           "de la VERSIÓN y edición de SketchUp "
                           "(Pro) de cada instalación. No probado "
                           "por este proyecto.",
            "formats_documented": ["dae", "dwg", "dxf", "ifc", "obj",
                                  "stl", "wrl", "x3d", "fbx", "3ds"],
            "verified_here": False,
        },
        "research": {
            "ifc": {
                "status": "research",
                "entity_candidates": {
                    entry["class"]: entry["ifc_candidate"]
                    for entry in CLASSIFICATION_VOCABULARY
                },
                "candidate_status": CANDIDATE_STATUS,
                "validated": False,
                "next_step": "modelo de referencia + lector IFC "
                             "independiente + comparación de "
                             "propiedades (docs/INTEROPERABILIDAD.md)",
            },
            "bim_classification": {
                "status": "pending_official_tables",
                "note": "Uniclass 2015/OmniClass requieren sus tablas "
                        "oficiales; este proyecto no publica códigos "
                        "no verificados.",
            },
        },
        "explicit_non_promises": [
            "No se promete compatibilidad BIM: la semántica exportada "
            "a IFC no está validada contra ningún lector externo.",
            "No se promete importación IFC ni roundtrip.",
            "Los códigos de clasificación estándar no se publican sin "
            "las tablas oficiales correspondientes.",
        ],
    }
