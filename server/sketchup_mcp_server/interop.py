"""interop.py — Interoperabilidad y clasificación alineada (v1.10.0).

ROADMAP §10: «Integración de formatos y esquemas abiertos según
capacidad comprobada» e «Investigación de interoperabilidad IFC y
clasificación alineada con estándares, SIN PROMETER compatibilidad BIM
antes de validarla».

Este módulo separa tajantemente tres niveles:

1. **PROBADO** (capacidad comprobada): exportaciones con tests
   (CSV/JSON/XLSX de informes; JSON/Markdown/CSV de revisiones), el
   diccionario de datos de clasificación que aquí se define como
   ESQUEMA ABIERTO (JSON autocontenido, sin dependencias) y, desde la
   validación §5 (docs/INTEROPERABILIDAD.md), el MAPEO clase→entidad
   IFC4 verificado a nivel de esquema con el lector independiente
   IfcOpenShell (``MAPPING_VALIDATION``).
2. **DEPENDIENTE DE SKETCHUP**: export_model delega en el exportador
   de SketchUp (.ifc entre otros, Solo SketchUp Pro): capacidad de la
   INSTALACIÓN, verificable con cada versión, no de este proyecto.
   El paso 2 del plan §5 (exportar .ifc desde SketchUp Pro real)
   sigue pendiente de una instalación real.
3. **PENDIENTE POR LICENCIA**: los códigos Uniclass/OmniClass NO se
   publican: sus tablas oficiales están licenciadas de forma que
   impide redistribuir tablas derivadas (Uniclass 2015: CC BY-ND 4.0;
   OmniClass: copyright de CSI, se solicita por correo). Fuentes y
   detalle en docs/INTEROPERABILIDAD.md §2.

La validación del mapeo IFC ejecutada (2026-12-26, §5 pasos 1, 3 y 4,
paso 2 adaptado a generador IfcOpenShell) demuestra: matriz de
entidades 13/13 (incluidos PredefinedType FLOOR/CEILING), NetVolume
re-leído igual al volumen certificado por divergencia (1e-9),
agregación IfcBuildingStorey frente a ``by_level`` y conservación de
los property sets de procedencia §8.1; el archivo pasa el validador de
reglas EXPRESS de IfcOpenShell contra IFC4. NO promete roundtrip BIM
ni valida el exportador de SketchUp Pro.
"""

from __future__ import annotations

from typing import Any

from .qto_engine import canonical_hash

SCHEMA = "sketchup_mcp_classification/1.0"
# Estado del mapeo clase→entidad IFC4 tras ejecutar el plan §5
# (docs/INTEROPERABILIDAD.md): validado a NIVEL DE ESQUEMA con lector
# independiente. El flujo SketchUp Pro (paso 2) sigue sin validar.
CANDIDATE_STATUS = "schema_validated"

# Evidencia de la validación §5 ejecutada (2026-12-26): el informe
# completo y el archivo IFC4 de referencia están versionados en el
# repositorio y la suite lo reproduce (tests/test_ifc_validation.py).
MAPPING_VALIDATION: dict[str, Any] = {
    "status": "validated",
    "level": "schema",
    "executed": "2026-12-26",
    "plan": "docs/INTEROPERABILIDAD.md §5 (pasos 1, 3 y 4; paso 2 "
            "adaptado: sin SketchUp Pro en el entorno de pruebas, el "
            "IFC4 lo genera IfcOpenShell desde el snapshot)",
    "reader_writer": "IfcOpenShell 0.9.0.post1 (open-source, IFC4)",
    "corpus": "13 clases v1.7, 20 entidades, volúmenes certificados "
              "por el teorema de la divergencia (motor v1.7/v1.9)",
    "checks_passed": [
        "matriz de entidades 13/13 con Classification conservada en "
        "PSet propio",
        "PredefinedType reales verificados (IfcSlab=FLOOR, "
        "IfcCovering=CEILING)",
        "NetVolume re-leído == volumen certificado (tolerancia 1e-9)",
        "agregación IfcBuildingStorey == metadato level v1.7",
        "property sets de procedencia §8.1 conservados",
        "reglas EXPRESS IFC4 del validador de IfcOpenShell: 0 errores",
    ],
    "evidence": "tests/fixtures/ifc_validation/reference_corpus.ifc "
                "(SHA-256 en validation_report.json) + "
                "tests/test_ifc_validation.py",
    "sketchup_pro_export_tested": False,
    "bim_promise": False,
}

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
            "status": "schema_validated",
            "validated": False,
            "roundtrip_tested": False,
            "candidate_status": CANDIDATE_STATUS,
            "mapping_validation": dict(MAPPING_VALIDATION),
            "notes": "El mapeo está validado a nivel de esquema IFC4 "
                     "con lector independiente (plan §5 pasos 1, 3 y "
                     "4; ver MAPPING_VALIDATION y "
                     "docs/INTEROPERABILIDAD.md §5.1). El flujo real "
                     "SketchUp Pro (paso 2) y el roundtrip siguen "
                     "SIN validar: nada aquí promete compatibilidad "
                     "BIM.",
        },
        "standards_alignment": {
            "uniclass": "pendiente: tablas oficiales Uniclass 2015 "
                        "licenciadas CC BY-ND 4.0 (NBS): prohibida la "
                        "redistribución de tablas DERIVADAS como un "
                        "mapeo versiónado (docs/INTEROPERABILIDAD.md §2)",
            "omniclass": "pendiente: OmniClass es copyright de CSI y "
                         "se solicita por correo; sin licencia de "
                         "redistribución de derivados (docs/"
                         "INTEROPERABILIDAD.md §2)",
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
            "ifc_mapping_validation": "mapeo clase→IFC4 validado a "
                                        "nivel de esquema con lector "
                                        "independiente "
                                        "(validate_ifc_mapping, plan "
                                        "§5; alcance en "
                                        "docs/INTEROPERABILIDAD.md)",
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
                "status": "schema_validated",
                "entity_candidates": {
                    entry["class"]: entry["ifc_candidate"]
                    for entry in CLASSIFICATION_VOCABULARY
                },
                "candidate_status": CANDIDATE_STATUS,
                "mapping_validation": dict(MAPPING_VALIDATION),
                "validated": False,
                "roundtrip_tested": False,
                "sketchup_pro_export_tested": False,
                "next_step": "ejecutar el paso 2 de §5 en una "
                             "instalación real de SketchUp Pro y "
                             "comparar su exportación .ifc con la "
                             "referencia validada "
                             "(docs/INTEROPERABILIDAD.md)",
            },
            "bim_classification": {
                "status": "pending_official_tables",
                "uniclass": "tablas oficiales licenciadas CC BY-ND 4.0 "
                            "(NBS): la licencia prohíbe redistribuir "
                            "tablas DERIVADAS; este proyecto no publica "
                            "códigos sin permiso",
                "omniclass": "OmniClass es copyright de CSI (se "
                              "solicita a omniclass@csinet.org); sin "
                              "licencia de redistribución de derivados",
                "checked": "2026-12-26 (fuentes en "
                           "docs/INTEROPERABILIDAD.md §2)",
            },
        },
        "explicit_non_promises": [
            "No se promete compatibilidad BIM por la vía de SketchUp "
            "Pro: el exportador IFC de SketchUp Pro (paso 2 del plan §5) "
            "no se ha probado; la validación existente es el mapeo a "
            "nivel de esquema IFC4 con lector independiente "
            "(docs/INTEROPERABILIDAD.md §5.1).",
            "No se promete importación IFC ni roundtrip de ida y vuelta.",
            "No se promete que SketchUp Free exporte IFC: depende de la "
            "edición instalada (Pro).",
            "Los códigos de clasificación estándar (Uniclass/OmniClass) "
            "no se publican sin las tablas oficiales correspondientes y "
            "la licencia que permita redistribuirlas o derivarlas.",
        ],
    }
