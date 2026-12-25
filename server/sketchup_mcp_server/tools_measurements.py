"""tools_measurements.py — Herramientas del motor de mediciones (v1.7).

Nueve herramientas (ROADMAP §7.7) con el contrato de medición de §11.2:
cada registro lleva identificadores (entityID + persistent_id + ruta de
instancias), métrica, valor con unidad (y valor interno en pulgadas),
método de cálculo, estado, confianza, regla y advertencias.

Las magnitudes se calculan dentro de SketchUp en pulgadas internas con
precisión completa; solo el valor final se convierte y redondea a la
unidad pedida (`unit`). Un volumen solo se certifica si la cáscara del
sólido está cerrada (verificación manifold): la geometría no manifold
nunca se presenta como volumen exacto.

Se calcula SIEMPRE en pulgadas con precisión completa y se redondea solo
al final: acumular valores ya redondeados sería un error sistemático.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import measurement_base
from .core import mcp


def _base(unit: str | None) -> None:
    """Valida la unidad de medición temprano (el plugin re-valida)."""
    measurement_base(unit)


# ----------------------------------------------------------------------
# Medición
# ----------------------------------------------------------------------


@mcp.tool
def measure_entity(entity_id: Any, unit: str | None = None,
                   include_hidden: bool = False) -> dict[str, Any]:
    """Mide UNA entidad con contrato trazable: métricas con unidad,
    método de cálculo, confianza, persistent_id y ruta de instancias.

    Caras: área neta (con agujeros), área bruta y perímetro. Aristas:
    longitud. Grupos/componentes: volumen (solo si la cáscara está
    cerrada), dimensiones de caja envolvente y agregados del subárbol.
    Los grupos/componentes anidados se miden en coordenadas globales
    (transformaciones acumuladas, escalas incluidas).

    Args:
        entity_id: Entidad a medir (entero o {type, id, parent}).
        unit: mm, cm, m, in, ft o área/volumen derivadas (m2, ft3...).
             La base define la familia completa: unit='m' → áreas en m2,
             volúmenes en m3. Por defecto pulgadas (unidad interna).
        include_hidden: Incluir entidades ocultas del subárbol.
    """
    _base(unit)
    return bridge.call("measure_entity", {
        "entity_id": entity_id, "unit": unit,
        "include_hidden": include_hidden,
    })


@mcp.tool
def measure_selection(unit: str | None = None) -> dict[str, Any]:
    """Mide la SELECCIÓN actual de SketchUp: métricas por entidad y totales.

    Cada métrica total es un registro 'derived' (aggregate_sum) con su
    unidad: sumas de áreas netas, longitudes y volúmenes certificados.

    Args:
        unit: mm, cm, m, in, ft o derivadas (m2, ft3...). Por defecto in.
    """
    _base(unit)
    return bridge.call("measure_selection", {"unit": unit})


@mcp.tool
def measure_geometry(parent: Any = None, unit: str | None = None,
                     include_hidden: bool = False, type: str | None = None,
                     layer: str | None = None, material: str | None = None,
                     classification: str | None = None,
                     limit: int = 100, after: Any = None,
                     include_vertices: bool = False) -> dict[str, Any]:
    """Extracción geométrica DETALLADA por entidad (diagnóstico §7.1).

    Registros compactos por entidad con filtros y paginación (cursor
    `after`). Para los agregados del modelo completo usa
    get_model_measurements; esta herramienta recorre el detalle cuando
    necesitas ver las caras/aristas una a una (o con sus vértices).

    Args:
        parent: Contenedor a recorrer ({type, id, parent} de un grupo,
                componente o definición). Por defecto: todo el modelo.
        unit: mm, cm, m, in, ft o derivadas. Por defecto in.
        include_hidden: Incluir entidades ocultas (por defecto no).
        type: Filtrar por tipo: face, edge, group, component_instance...
        layer: Filtrar por nombre de capa.
        material: Filtrar caras por material (frontal o trasero).
        classification: Filtrar por clasificación; 'none' = sin clasificar.
        limit: Registros por página (>= 1, por defecto 100).
        after: entityID del último registro recibido (paginación).
        include_vertices: Incluir los anillos de vértices de las caras.
    """
    _base(unit)
    args: dict[str, Any] = {"unit": unit, "limit": limit,
                            "include_hidden": include_hidden,
                            "include_vertices": include_vertices}
    if parent is not None:
        args["parent"] = parent
    if type is not None:
        args["type"] = type
    if layer is not None:
        args["layer"] = layer
    if material is not None:
        args["material"] = material
    if classification is not None:
        args["classification"] = classification
    if after is not None:
        args["after"] = after
    return bridge.call("measure_geometry", args)


@mcp.tool
def get_model_measurements(unit: str | None = None,
                           include_hidden: bool = False) -> dict[str, Any]:
    """Hoja de mediciones del MODELO COMPLETO: agregados calculados en
    Ruby (no se transfiere la malla).

    Incluye: totales (área neta/bruta de caras, longitud de aristas
    abiertas y curvas, volumen certificado), áreas por material y por
    cara frontal/trasera, por capa y por clasificación; instancias por
    definición de componente con volumen por instancia; caja envolvente,
    dimensiones y cotas de elevación; advertencias (sólidos no manifold,
    geometría duplicada, caras con agujeros).

    Args:
        unit: mm, cm, m, in, ft o derivadas (m2, ft3...). Por defecto in.
        include_hidden: Incluir entidades ocultas en los agregados.
    """
    _base(unit)
    return bridge.call("get_model_measurements", {"unit": unit,
                                                  "include_hidden": include_hidden})


@mcp.tool
def validate_measurements(unit: str | None = None) -> dict[str, Any]:
    """Valida la coherencia geométrica del modelo antes de medir.

    Comprueba: sólidos con cáscara no cerrada (volumen NO certificado),
    geometría duplicada (advertencia, nunca se deduplica en silencio),
    transformaciones degeneradas (escala 0), aristas de longitud cero,
    áreas negativas y entidades sin clasificar. Devuelve issues con
    severidad (error/warning/info), entidad y sugerencia de arreglo.

    Args:
        unit: mm, cm, m, in, ft o derivadas. Por defecto in.
    """
    _base(unit)
    return bridge.call("validate_measurements", {"unit": unit})


# ----------------------------------------------------------------------
# Clasificación y metadatos (§7.4)
# ----------------------------------------------------------------------


@mcp.tool
def classify_entity(entity_id: Any, classification: str,
                    discipline: str | None = None,
                    level: str | None = None, zone: str | None = None,
                    system: str | None = None, include: bool = True,
                    review_state: str = "confirmed",
                    source: str = "manual",
                    entity_ids: list[Any] | None = None) -> dict[str, Any]:
    """Clasifica entidades para las mediciones (wall, floor, roof, door,
    window, beam, column, slab, staircase, room, furniture, other).

    Escribe el diccionario 'skmcp_measure' con clase, disciplina, nivel,
    zona, sistema constructivo, inclusión en mediciones, estado de
    revisión y procedencia (source: manual / rule:<id> / ai_suggestion)
    con fecha. Las sugerencias por nombre (find_unclassified_entities)
    NUNCA se aplican solas: confirma aquí la clase propuesta.

    Args:
        entity_id: Entidad a clasificar (obligatorio; entity_ids para lote).
        classification: Clase del catálogo (wall, floor, roof, door,
                        window, beam, column, slab, staircase, room,
                        furniture, other).
        discipline: Disciplina (arquitectura, estructura, instalaciones...).
        level: Nivel/planta (p. ej. 'PB', 'N01').
        zone: Zona del proyecto.
        system: Sistema constructivo (p. ej. 'mamposteria', 'hormigon').
        include: Incluir esta entidad en las mediciones (default True).
        review_state: proposed | confirmed | rejected (default confirmed).
        source: Procedencia: manual, rule:<id> o ai_suggestion.
        entity_ids: Alternativa en lote: lista de entidades a clasificar
                    igual que entity_id (usa entity_id también).
    """
    args: dict[str, Any] = {
        "entity_id": entity_id, "classification": classification,
        "include": include, "review_state": review_state, "source": source,
    }
    for key, value in (("discipline", discipline), ("level", level),
                       ("zone", zone), ("system", system)):
        if value is not None:
            args[key] = value
    if entity_ids is not None:
        args["entity_ids"] = entity_ids
    return bridge.call("classify_entity", args)


@mcp.tool
def set_entity_metadata(entity_id: Any,
                        metadata: dict[str, Any]) -> dict[str, Any]:
    """Escribe metadatos de medición de una entidad (diccionario
    'skmcp_measure').

    Claves permitidas: classification (catálogo), discipline, level,
    zone, system, include (bool), review_state (proposed|confirmed|
    rejected), source, classified_at. Rechaza claves o valores no
    permitidos con explicación (no falla en silencio).

    Args:
        entity_id: Entidad objetivo.
        metadata: Diccionario {clave: valor} a escribir.
    """
    return bridge.call("set_entity_metadata", {
        "entity_id": entity_id, "metadata": metadata,
    })


@mcp.tool
def get_entity_metadata(entity_id: Any) -> dict[str, Any]:
    """Lee la clasificación y los metadatos de medición de una entidad.

    Args:
        entity_id: Entidad a consultar.
    """
    return bridge.call("get_entity_metadata", {"entity_id": entity_id})


@mcp.tool
def find_unclassified_entities(limit: int = 100, after: Any = None,
                               include_hidden: bool = False,
                               suggest: bool = True) -> dict[str, Any]:
    """Encuentra entidades medibles SIN clasificar y sugiere clases.

    Sugerencias por nombre/definición (regla name_heuristic_v1: 'Muro
    norte' → wall) marcadas con rule_id y confianza baja: la IA las debe
    CONFIRMAR con classify_entity, nunca aplicarlas en silencio
    (criterio: la clasificación no depende solo del nombre visual).

    Args:
        limit: Resultados por página (>= 1, default 100).
        after: entityID del último resultado (paginación).
        include_hidden: Incluir entidades ocultas.
        suggest: Incluir sugerencias por regla de nombre (default true).
    """
    args: dict[str, Any] = {"limit": limit, "suggest": suggest,
                            "include_hidden": include_hidden}
    if after is not None:
        args["after"] = after
    return bridge.call("find_unclassified_entities", args)
