"""tools_audit.py — Auditoría y reparación geométrica (v1.9.0).

Herramientas de calidad del modelo (ROADMAP §9.3). Contrato:

  • Las AUDITORÍAS son de solo lectura: ninguna modifica el modelo
    (toda respuesta lo certifica con model_modified=false); ejecutarlas
    es siempre seguro.
  • repair_model SIN authorize=true devuelve el MISMO plan que
    preview_operation (alcance, afectados, reversibilidad) sin tocar
    nada; solo con authorize=true ejecuta, dentro de una única
    operación deshacible (un Ctrl+Z lo revierte completo) y queda en
    el registro de auditoría.
  • find_unclassified_entities vive en la familia Mediciones (v1.7):
    reutilízala para las entidades sin clasificar.

Los recorridos deduplican por entityID: una definición compartida por
varias instancias se audita una sola vez.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp


@mcp.tool
def validate_model(include_hidden: bool = False) -> dict[str, Any]:
    """Auditoría integral del modelo: síntesis de todas las auditorías
    (solidez, aristas abiertas, duplicados, componentes y materiales
    sin uso, sin clasificar, aristas diminutas) en una sola respuesta.

    Solo lectura: no modifica el modelo (model_modified=false).

    Args:
        include_hidden: True para auditar también las entidades
            ocultas (por defecto solo las visibles).

    Devuelve valid=true si no hay problemas de severidad 'error' (los
    'warning'/'info' no invalidan), el detalle por código de problema y
    un resumen con recuentos. Es la primera herramienta a usar para
    revisar la salud de un modelo antes de medir o cuantificar.
    """
    return bridge.call("validate_model", {"include_hidden": include_hidden})


@mcp.tool
def validate_solids(limit: int = 50, include_hidden: bool = False) -> dict[str, Any]:
    """Comprueba qué contenedores del modelo son sólidos cerrados
    (manifold) y cuáles no, con volumen y aristas de frontera.

    Usa el mismo motor que valida los resultados booleanos desde
    v1.5.1. Los contenedores organizativos (grupos que solo agrupan
    sub-grupos, sin caras directas) se listan aparte y no se auditan
    como sólidos. Solo lectura.

    Args:
        limit: Máximo de elementos por lista (solids_list /
            non_solids_list / extraction_errors; por defecto 50).
        include_hidden: True para auditar también entidades ocultas.
    """
    return bridge.call("validate_solids", {
        "limit": limit, "include_hidden": include_hidden})


@mcp.tool
def find_open_edges(limit: int = 50, include_hidden: bool = False) -> dict[str, Any]:
    """Localiza aristas de FRONTERA (usadas por una sola cara): fugas
    de cáscaras que impiden el volumen certificado.

    Informe por contexto: caras sueltas en la raíz (bocetos 2D, con
    nota informativa) y cada contenedor con fugas, con muestra de
    segmentos. Solo lectura.

    Args:
        limit: Máximo de segmentos de muestra por contexto (por
            defecto 50).
        include_hidden: True para auditar también entidades ocultas.
    """
    return bridge.call("find_open_edges", {
        "limit": limit, "include_hidden": include_hidden})


@mcp.tool
def find_duplicate_geometry(limit: int = 50,
                            include_hidden: bool = False) -> dict[str, Any]:
    """Detecta contenedores con huella, volumen y número de caras
    idénticos (posibles duplicados accidentales).

    NO implica error: los muros medianeros gemelos son intencionales.
    Confirma con el usuario antes de borrar (delete_entities de
    repair_model, con authorize=true). Solo lectura.

    Args:
        limit: Máximo de grupos duplicados a devolver (por defecto 50).
        include_hidden: True para auditar también entidades ocultas.
    """
    return bridge.call("find_duplicate_geometry", {
        "limit": limit, "include_hidden": include_hidden})


@mcp.tool
def find_unused_components() -> dict[str, Any]:
    """Lista las definiciones de componente SIN ninguna instancia en el
    modelo (pesan en el archivo sin aportar geometría).

    Solo lectura; la limpieza es repair_model con la operación
    purge_unused_definitions (reversible).

    Devuelve definitions_total, unused_count y la lista de definiciones
    no usadas con su tamaño en entidades.
    """
    return bridge.call("find_unused_components", {})


@mcp.tool
def find_unassigned_materials() -> dict[str, Any]:
    """Lista los materiales del modelo que no están aplicados a ninguna
    entidad.

    Solo lectura; la limpieza es repair_model con la operación
    purge_unused_materials (reversible; requiere una instalación con
    Materials#remove, SU 2019.2+).

    Devuelve materials_total, unassigned_count y la lista de nombres.
    """
    return bridge.call("find_unassigned_materials", {})


@mcp.tool
def inspect_model_structure(depth: int = 5, limit: int = 200,
                            include_hidden: bool = False) -> dict[str, Any]:
    """Árbol de estructura del modelo: jerarquía de grupos, componentes
    y entidades con capa, clasificación y ocultamiento.

    Solo lectura. Devuelve top_level, recuento por tipo (by_type) y la
    lista plana de nodos con su profundidad (los contenedores cortados
    por depth llevan truncated_children=true).

    Args:
        depth: Profundidad máxima a expandir (0..10, por defecto 5).
        limit: Máximo de nodos a devolver (por defecto 200; truncated
            avisa del corte).
        include_hidden: True para incluir entidades ocultas.
    """
    return bridge.call("inspect_model_structure", {
        "depth": depth, "limit": limit, "include_hidden": include_hidden})


@mcp.tool
def analyze_model_complexity(include_hidden: bool = True) -> dict[str, Any]:
    """Analiza la complejidad del modelo y recomienda simplificaciones.

    Solo lectura. Mide recuentos por tipo, profundidad máxima de
    anidamiento, entidades ocultas, aristas diminutas (<0,01 in), caras
    degeneradas y la "explosión de instancias" (instancias × entidades
    internas de cada definición), con recomendaciones accionables
    (agrupar por niveles de edificio, simplificar la definición más
    instanciada...).

    Args:
        include_hidden: True para contar también entidades ocultas
            (por defecto sí: el coste de render existe igual).
    """
    return bridge.call("analyze_model_complexity", {
        "include_hidden": include_hidden})


@mcp.tool
def preview_operation(operation: str,
                      entity_ids: list[Any] | None = None) -> dict[str, Any]:
    """Previsualiza una operación de reparación SIN ejecutarla: plan
    con alcance, afectados y reversibilidad.

    Es exactamente lo que ejecutaría repair_model con authorize=true
    (mismo repair_plan); úsala para revisar el alcance con el usuario
    antes de autorizar. Solo lectura.

    Args:
        operation: Una de 'purge_unused_definitions',
            'purge_unused_materials', 'apply_classification_suggestions',
            'delete_entities'.
        entity_ids: Referencias de las entidades (obligatorio solo con
            delete_entities; tómalas de la auditoría, p. ej. de
            find_duplicate_geometry).

    Devuelve el plan: operation, reversible, authorization_required,
    affected_count y la lista de steps (acción por afectado).
    """
    args: dict[str, Any] = {"operation": operation}
    if entity_ids is not None:
        args["entity_ids"] = entity_ids
    return bridge.call("preview_operation", args)


@mcp.tool
def repair_model(
    operations: list[str] | None = None,
    operation: str | None = None,
    entity_ids: list[Any] | None = None,
    authorize: bool = False,
) -> dict[str, Any]:
    """Ejecuta operaciones de reparación del modelo, SOLO con
    autorización explícita (authorize=true).

    Sin authorize=true NO toca nada: devuelve los planes (idénticos a
    preview_operation) y la instrucción de autorización. Con
    authorize=true ejecuta todas las operaciones dentro de una ÚNICA
    operación deshacible (un Ctrl+Z lo revierte completo) y lo registra
    en la auditoría de seguridad (model.repair).

    Args:
        operations: Lista de operaciones: 'purge_unused_definitions',
            'purge_unused_materials',
            'apply_classification_suggestions', 'delete_entities'.
        operation: Operación única (alternativa a la lista).
        entity_ids: Referencias para delete_entities (de la auditoría;
            p. ej. duplicados confirmados).
        authorize: True para EJECUTAR. Por defecto False: solo plan.

    Las clasificaciones sugeridas se aplican como 'proposed' (propuesta
    de la heurística de nombre v1.7): confírmalas después con
    classify_entity.
    """
    args: dict[str, Any] = {"authorize": authorize}
    if operations is not None:
        args["operations"] = operations
    if operation is not None:
        args["operation"] = operation
    if entity_ids is not None:
        args["entity_ids"] = entity_ids
    return bridge.call("repair_model", args)


@mcp.tool
def get_boolean_engine_status() -> dict[str, Any]:
    """Estado del motor booleano (§9.2): matriz de capacidades viva de
    ESTA instalación (sondeo en tiempo de ejecución, no por número de
    versión).

    Informa de las booleanas nativas de Group (union/subtract/
    intersect/trim/split/outer_shell: SketchUp Pro 8.0+), las
    restricciones del nativo (solo grupos, solo manifold), el estado y
    las invariantes del motor CSG propio, la política híbrida de
    boolean_union/subtract/intersect (engine=auto|native|csg) y el
    corpus de regresión documentado.

    Solo lectura; disponible para todo cliente autenticado.
    """
    return bridge.call("get_boolean_engine_status", {})
