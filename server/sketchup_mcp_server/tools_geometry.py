"""tools_geometry.py — Herramientas MCP de dibujo y geometría."""

from __future__ import annotations

from typing import Any

from .bridge import BridgeError, bridge
from .core import mcp, to_len, to_point, unit_factor, VALID_UNITS

_UNIT_DESC = f"Unidad de las medidas: {VALID_UNITS} (por defecto pulgadas)."


def _ctx(unit: str | None) -> dict[str, Any]:
    """Factor de conversión ya resuelto para la llamada actual."""
    return {"factor": unit_factor(unit)}


# ----------------------------------------------------------------------
# Estado / contexto
# ----------------------------------------------------------------------


@mcp.tool
def ping() -> dict[str, Any]:
    """Comprueba la conexión con SketchUp y devuelve la latencia.

    Úsala como primer paso antes de cualquier operación de modelado para
    verificar que el plugin está activo.
    """
    seconds = bridge.ping()
    return {"connected": True, "round_trip_seconds": round(seconds, 4)}


@mcp.tool
def get_context() -> dict[str, Any]:
    """Estado general del modelo: nombre, ruta, unidades, capas, recuentos."""
    return bridge.call("get_context")


@mcp.tool
def get_model_stats() -> dict[str, Any]:
    """Estadísticas de entidades del modelo (niveles superiores y anidadas)."""
    return bridge.call("get_model_stats")


@mcp.tool
def list_entities(
    parent: dict | None = None,
    limit: int = 200,
    after: int | None = None,
) -> dict[str, Any]:
    """Lista las entidades del modelo (o de un contenedor dado), paginada.

    Para modelos grandes: pide páginas con `limit` y pasa el `next_cursor`
    devuelto como `after` en la llamada siguiente hasta que next_cursor
    sea null.

    Args:
        parent: Referencia al contenedor ({type:'model'|'group'|'component', ...}).
                None = modelo raíz.
        limit: Máximo de entidades a devolver (por defecto 200).
        after: entityID de la última entidad de la página anterior (cursor).
    """
    args: dict[str, Any] = {"limit": limit}
    if parent is not None:
        args["parent"] = parent
    if after is not None:
        args["after"] = after
    return bridge.call("list_entities", args)


@mcp.tool
def get_entity_info(entity_id: Any) -> dict[str, Any]:
    """Información detallada de una entidad: tipo, capa, bounds, vértices...

    Args:
        entity_id: entityID numérico de SketchUp o referencia {type, id, parent}.
    """
    return bridge.call("get_entity_info", {"entity_id": entity_id})


# ----------------------------------------------------------------------
# Dibujo 2D / líneas
# ----------------------------------------------------------------------


@mcp.tool
def draw_edge(
    start: list[float] | dict,
    end: list[float] | dict,
    unit: str | None = None,
) -> dict[str, Any]:
    """Dibuja una línea entre dos puntos 3D.

    Args:
        start: Punto inicial [x, y, z].
        end: Punto final [x, y, z].
        unit: Unidad de las coordenadas.
    """
    factor = unit_factor(unit)
    return bridge.call("draw_edge", {
        "start": to_point(start, factor),
        "end": to_point(end, factor),
    })


@mcp.tool
def draw_face(points: list[list[float]], unit: str | None = None) -> dict[str, Any]:
    """Dibuja una cara a partir de una lista de puntos coplanarios (>= 3).

    Args:
        points: Lista de puntos [x, y, z] en orden (el polígono se cierra solo).
        unit: Unidad de las coordenadas.
    """
    factor = unit_factor(unit)
    return bridge.call("draw_face", {
        "points": [to_point(p, factor) for p in points]
    })


@mcp.tool
def draw_rectangle(
    origin: list[float] | dict,
    width: float,
    height: float,
    plane: str = "XY",
    unit: str | None = None,
) -> dict[str, Any]:
    """Dibuja un rectángulo en el plano indicado.

    Args:
        origin: Esquina inferior izquierda [x, y, z].
        width: Anchura (a lo largo del primer eje del plano).
        height: Altura (a lo largo del segundo eje del plano).
        plane: 'XY' (suelo), 'XZ' o 'YZ'.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    return bridge.call("draw_rectangle", {
        "origin": to_point(origin, factor),
        "width": to_len(width, factor),
        "height": to_len(height, factor),
        "plane": plane,
    })


@mcp.tool
def draw_circle(
    center: list[float] | dict,
    radius: float,
    segments: int = 24,
    normal: list[float] | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Dibuja un círculo (con cara) en el plano dado por su normal.

    Args:
        center: Centro [x, y, z].
        radius: Radio.
        segments: Número de segmentos (24 por defecto; más = más suave).
        normal: Vector normal del plano del círculo; [0,0,1] por defecto.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "segments": segments,
    }
    if normal is not None:
        args["normal"] = to_point(normal, 1.0)
    return bridge.call("draw_circle", args)


@mcp.tool
def draw_arc(
    center: list[float] | dict,
    radius: float,
    start_angle: float,
    end_angle: float,
    segments: int = 12,
    normal: list[float] | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Dibuja un arco (ángulos en radianes) en el plano dado.

    Args:
        center: Centro [x, y, z].
        radius: Radio.
        start_angle: Ángulo inicial en radianes.
        end_angle: Ángulo final en radianes.
        segments: Segmentos del arco.
        normal: Normal del plano; [0,0,1] por defecto.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "start_angle": start_angle,
        "end_angle": end_angle,
        "segments": segments,
    }
    if normal is not None:
        args["normal"] = to_point(normal, 1.0)
    return bridge.call("draw_arc", args)


@mcp.tool
def draw_polygon(
    center: list[float] | dict,
    radius: float,
    sides: int,
    normal: list[float] | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Dibuja un polígono regular (cara) inscrito en un círculo.

    Args:
        center: Centro [x, y, z].
        radius: Radio del círculo circunscrito.
        sides: Número de lados (>= 3).
        normal: Normal del plano; [0,0,1] por defecto.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "sides": sides,
    }
    if normal is not None:
        args["normal"] = to_point(normal, 1.0)
    return bridge.call("draw_polygon", args)


@mcp.tool
def draw_text(
    point: list[float] | dict,
    text: str,
    height: float | None = None,
    color: str | list[int] | None = None,
    font: str | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Añade una etiqueta de texto 3D en un punto, con estilo opcional.

    Args:
        point: Posición [x, y, z].
        text: Contenido del texto.
        height: Altura del texto (opcional).
        color: Color del texto: '#RRGGBB', nombre CSS o [r, g, b] (0-255).
        font: Nombre de la fuente, p. ej. 'Arial'.
        bold: True para negrita.
        italic: True para cursiva.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"point": to_point(point, factor), "text": text}
    if height is not None:
        args["height"] = to_len(height, factor)
    if color is not None:
        args["color"] = color
    if font is not None:
        args["font"] = font
    if bold is not None:
        args["bold"] = bold
    if italic is not None:
        args["italic"] = italic
    return bridge.call("draw_text", args)


# ----------------------------------------------------------------------
# Sólidos primitivos
# ----------------------------------------------------------------------


@mcp.tool
def add_box(
    origin: list[float] | dict,
    width: float,
    depth: float,
    height: float,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una caja (sólido) por extrusión de su base.

    Args:
        origin: Esquina de la base [x, y, z].
        width: Anchura en X.
        depth: Profundidad en Y.
        height: Altura en Z.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    return bridge.call("add_box", {
        "origin": to_point(origin, factor),
        "width": to_len(width, factor),
        "depth": to_len(depth, factor),
        "height": to_len(height, factor),
    })


@mcp.tool
def add_cylinder(
    center: list[float] | dict,
    radius: float,
    height: float,
    segments: int = 24,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea un cilindro vertical (extruye un círculo hacia +Z).

    Args:
        center: Centro de la base [x, y, z].
        radius: Radio de la base.
        height: Altura (negativa = hacia abajo).
        segments: Segmentos del círculo.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    return bridge.call("add_cylinder", {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "height": to_len(height, factor),
        "segments": segments,
    })


@mcp.tool
def add_sphere(
    center: list[float] | dict,
    radius: float,
    segments: int = 24,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea una esfera como componente (dos círculos + followme).

    Args:
        center: Centro [x, y, z].
        radius: Radio.
        segments: Suavidad (24 por defecto).
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    return bridge.call("add_sphere", {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "segments": segments,
    })


@mcp.tool
def add_cone(
    center: list[float] | dict,
    radius: float,
    height: float,
    segments: int = 24,
    unit: str | None = None,
) -> dict[str, Any]:
    """Crea un cono como componente (perfil triangular + followme).

    Args:
        center: Centro de la base [x, y, z].
        radius: Radio de la base.
        height: Altura hasta la punta.
        segments: Segmentos del círculo base.
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    return bridge.call("add_cone", {
        "center": to_point(center, factor),
        "radius": to_len(radius, factor),
        "height": to_len(height, factor),
        "segments": segments,
    })


# ----------------------------------------------------------------------
# Extrusión / modificación
# ----------------------------------------------------------------------


@mcp.tool
def push_pull(entity_id: Any, distance: float, unit: str | None = None) -> dict[str, Any]:
    """Extruye una cara existente (push/pull clásico de SketchUp).

    Args:
        entity_id: Cara a extruir (entityID o referencia).
        distance: Distancia de extrusión en la normal de la cara.
        unit: Unidad de la distancia.
    """
    factor = unit_factor(unit)
    return bridge.call("push_pull", {
        "entity_id": entity_id,
        "distance": to_len(distance, factor),
    })


@mcp.tool
def extrude_face(
    entity_id: Any, distance: float, reverse: bool = False, unit: str | None = None
) -> dict[str, Any]:
    """Extruye una cara, opcionalmente reorientándola antes (reverse).

    Args:
        entity_id: Cara a extruir.
        distance: Distancia de extrusión.
        reverse: Si true, invierte la orientación de la cara antes de extruir.
        unit: Unidad de la distancia.
    """
    factor = unit_factor(unit)
    return bridge.call("extrude_face", {
        "entity_id": entity_id,
        "distance": to_len(distance, factor),
        "reverse": reverse,
    })


@mcp.tool
def offset_face(entity_id: Any, distance: float, unit: str | None = None) -> dict[str, Any]:
    """Desfasa el contorno de una cara creando una copia a `distance`.

    Args:
        entity_id: Cara a desfasar.
        distance: Distancia del offset (positivo = hacia fuera).
        unit: Unidad de la distancia.
    """
    factor = unit_factor(unit)
    return bridge.call("offset_face", {
        "entity_id": entity_id,
        "distance": to_len(distance, factor),
    })


# ----------------------------------------------------------------------
# Transformaciones
# ----------------------------------------------------------------------


@mcp.tool
def move_entity(
    entity_id: Any, vector: list[float], unit: str | None = None
) -> dict[str, Any]:
    """Traslada una entidad por un vector.

    Args:
        entity_id: Entidad a mover.
        vector: Desplazamiento [dx, dy, dz].
        unit: Unidad del desplazamiento.
    """
    factor = unit_factor(unit)
    return bridge.call("move_entity", {
        "entity_id": entity_id,
        "vector": to_point(vector, factor),
    })


@mcp.tool
def rotate_entity(
    entity_id: Any,
    axis: list[float],
    angle: float,
    origin: list[float] | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Rota una entidad alrededor de un eje (ángulo en radianes).

    Args:
        entity_id: Entidad a rotar.
        axis: Eje de rotación [x, y, z] (no necesita estar normalizado).
        angle: Ángulo en radianes (positivo = regla de la mano derecha).
        origin: Punto del eje; origen del modelo por defecto.
        unit: Unidad del punto origen (el ángulo siempre en radianes).
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "entity_id": entity_id,
        "axis": to_point(axis, 1.0),
        "angle": angle,
    }
    if origin is not None:
        args["origin"] = to_point(origin, factor)
    return bridge.call("rotate_entity", args)


@mcp.tool
def scale_entity(
    entity_id: Any,
    scale: float | None = None,
    x: float | None = None,
    y: float | None = None,
    z: float | None = None,
    origin: list[float] | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Escala una entidad (uniforme con `scale` o por eje con x/y/z).

    Args:
        entity_id: Entidad a escalar.
        scale: Factor uniforme (se ignora si se dan x/y/z).
        x, y, z: Factores por eje (escala no uniforme).
        origin: Origen de la escala; origen del modelo por defecto.
        unit: Unidad del punto origen.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"entity_id": entity_id}
    if scale is not None:
        args["scale"] = scale
    if x is not None:
        args["x"] = x
    if y is not None:
        args["y"] = y
    if z is not None:
        args["z"] = z
    if origin is not None:
        args["origin"] = to_point(origin, factor)
    return bridge.call("scale_entity", args)


@mcp.tool
def mirror_entity(
    entity_id: Any, axis: str, origin: list[float] | None = None, unit: str | None = None
) -> dict[str, Any]:
    """Refleja una entidad respecto a un plano de simetría.

    Args:
        entity_id: Entidad a reflejar.
        axis: Plano de simetría: 'x' (plano YZ), 'y' (plano XZ) o 'z' (plano XY).
        origin: Punto sobre el plano; origen del modelo por defecto.
        unit: Unidad del punto origen.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"entity_id": entity_id, "axis": axis}
    if origin is not None:
        args["origin"] = to_point(origin, factor)
    return bridge.call("mirror_entity", args)


# ----------------------------------------------------------------------
# Borrado
# ----------------------------------------------------------------------


@mcp.tool
def delete_entity(entity_id: Any) -> dict[str, Any]:
    """Elimina una entidad del modelo (revertible con undo).

    Args:
        entity_id: Entidad a eliminar.
    """
    return bridge.call("delete_entity", {"entity_id": entity_id})


@mcp.tool
def erase_entities(entity_ids: list[Any]) -> dict[str, Any]:
    """Elimina varias entidades de una vez.

    Args:
        entity_ids: Lista de entityIDs o referencias.
    """
    return bridge.call("erase_entities", {"entity_ids": entity_ids})
