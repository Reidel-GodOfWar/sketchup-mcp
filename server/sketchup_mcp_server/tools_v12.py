"""tools_v12.py — Herramientas añadidas en v1.2.0.

Matrices de copias (lineal y radial), selección avanzada, cotas, planos de
sección, estilos, sombras, opciones de renderizado y biblioteca de
componentes. La paginación de list_entities se añadió en tools_geometry.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp, to_point, unit_factor, VALID_UNITS

_UNIT_DESC = f"Unidad de las medidas: {VALID_UNITS} (por defecto pulgadas)."


def _vec3(value: Any) -> dict[str, float]:
    """Normaliza un vector [x,y,z] o {x,y,z} a {x,y,z}."""
    if isinstance(value, dict):
        return {"x": float(value.get("x", 0)), "y": float(value.get("y", 0)), "z": float(value.get("z", 0))}
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return {"x": float(value[0]), "y": float(value[1]), "z": float(value[2])}
    raise ValueError(f"Vector inválido: {value!r} (usa [x,y,z] o {{x,y,z}})")


def _scaled_vec3(value: Any, factor: float) -> dict[str, float]:
    v = _vec3(value)
    return {k: val * factor for k, val in v.items()}


# ----------------------------------------------------------------------
# Matrices de copias
# ----------------------------------------------------------------------


@mcp.tool
def array_copy(
    entity_id: Any,
    vector: list[float] | dict,
    count: int,
    unit: str | None = None,
) -> dict[str, Any]:
    """Copia en serie lineal: repite una entidad N veces en línea recta.

    Ideal para columnas, vallas, escaleras o filas de ventanas: crea UNA
    entidad y este comando genera las copias en un solo paso deshacible.

    Args:
        entity_id: Grupo o componente a repetir (la geometría base).
        vector: Desplazamiento entre copias consecutivas [x, y, z].
        count: Número de copias (sin contar el original; máx. 1000).
        unit: Unidad del vector.

    Ejemplo: array_copy(id_silla, [0, 24, 0], 5, unit='in') → 6 sillas.
    """
    factor = unit_factor(unit)
    return bridge.call("array_copy", {
        "entity_id": entity_id,
        "vector": _scaled_vec3(vector, factor),
        "count": count,
    })


@mcp.tool
def array_copy_radial(
    entity_id: Any,
    count: int,
    axis: list[float] | dict | None = None,
    center: list[float] | dict | None = None,
    total_angle: float = 360.0,
    unit: str | None = None,
) -> dict[str, Any]:
    """Copia en serie radial: repite una entidad girando alrededor de un eje.

    Ideal para pilares alrededor de una pérgola, sillas alrededor de una
    mesa o dientes de un engranaje.

    Args:
        entity_id: Grupo o componente a repetir.
        count: Número de copias (sin contar el original; máx. 1000).
        axis: Eje de rotación [x, y, z] (por defecto Z, vertical).
        center: Punto por donde pasa el eje (por defecto el origen).
        total_angle: Ángulo total en grados que cubren las copias
                     (360 = círculo completo; la última copia NO repite
                     la posición del original).
        unit: Unidad del centro.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"entity_id": entity_id, "count": count, "total_angle": total_angle}
    if axis is not None:
        args["axis"] = _vec3(axis)
    if center is not None:
        args["center"] = to_point(center, factor)
    return bridge.call("array_copy_radial", args)


# ----------------------------------------------------------------------
# Selección avanzada
# ----------------------------------------------------------------------


@mcp.tool
def select_by_type(type: str, add: bool = False) -> dict[str, Any]:
    """Selecciona TODAS las entidades de un tipo (incluidas anidadas).

    Args:
        type: group, component_instance (o component), face, edge, text,
              image, dimension o section_plane.
        add: True para añadir a la selección actual en vez de reemplazarla.
    """
    return bridge.call("select_by_type", {"type": type, "add": add})


@mcp.tool
def select_by_layer(layer: str, add: bool = False) -> dict[str, Any]:
    """Selecciona todas las entidades de una capa (incluidas anidadas).

    Args:
        layer: Nombre de la capa.
        add: True para añadir a la selección actual en vez de reemplazarla.
    """
    return bridge.call("select_by_layer", {"layer": layer, "add": add})


@mcp.tool
def select_by_bounds(
    min: list[float] | dict,
    max: list[float] | dict,
    partial: bool = False,
    add: bool = False,
    unit: str | None = None,
) -> dict[str, Any]:
    """Selecciona las entidades dentro de una caja 3D (incluidas anidadas).

    Args:
        min: Esquina mínima de la caja [x, y, z].
        max: Esquina máxima de la caja [x, y, z].
        partial: False = solo entidades COMPLETAMENTE dentro de la caja;
                 True = basta con que intersecten la caja.
        add: True para añadir a la selección actual en vez de reemplazarla.
        unit: Unidad de las esquinas.
    """
    factor = unit_factor(unit)
    return bridge.call("select_by_bounds", {
        "min": to_point(min, factor),
        "max": to_point(max, factor),
        "partial": partial,
        "add": add,
    })


# ----------------------------------------------------------------------
# Cotas y planos de sección
# ----------------------------------------------------------------------


@mcp.tool
def add_dimension(
    start: list[float] | dict,
    end: list[float] | dict,
    offset: list[float] | dict | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Añade una cota lineal entre dos puntos (documentación del modelo).

    Args:
        start: Punto inicial de la medida [x, y, z].
        end: Punto final de la medida [x, y, z].
        offset: Vector que separa la línea de cota de la geometría
                (por defecto 12 pulgadas por encima).
        unit: Unidad de las medidas.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "start": to_point(start, factor),
        "end": to_point(end, factor),
    }
    if offset is not None:
        args["offset"] = _scaled_vec3(offset, factor)
    return bridge.call("add_dimension", args)


@mcp.tool
def add_section_plane(
    point: list[float] | dict,
    normal: list[float] | dict | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Añade un plano de sección (cortes y alzados para documentación).

    Args:
        point: Un punto por el que pasa el plano [x, y, z].
        normal: Dirección perpendicular al plano (por defecto [0, 0, 1],
                corte horizontal a la altura del punto).
        unit: Unidad del punto.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"point": to_point(point, factor)}
    if normal is not None:
        args["normal"] = _vec3(normal)
    return bridge.call("add_section_plane", args)


# ----------------------------------------------------------------------
# Estilos
# ----------------------------------------------------------------------


@mcp.tool
def list_styles() -> dict[str, Any]:
    """Lista los estilos visuales del modelo (ver set_style para aplicar uno)."""
    return bridge.call("list_styles")


@mcp.tool
def set_style(name: str) -> dict[str, Any]:
    """Aplica un estilo visual (líneas, acuarelas, esquemático...).

    Args:
        name: Nombre del estilo (ver list_styles).
    """
    return bridge.call("set_style", {"name": name})


# ----------------------------------------------------------------------
# Sombras
# ----------------------------------------------------------------------


@mcp.tool
def get_shadow_info() -> dict[str, Any]:
    """Ajustes de sombras actuales (hora, fecha, norte, visualización)."""
    return bridge.call("get_shadow_info")


@mcp.tool
def set_shadows(
    time: str | None = None,
    date: str | None = None,
    time_seconds: float | None = None,
    enabled: bool | None = None,
    display_on_faces: bool | None = None,
    display_on_ground: bool | None = None,
    north_angle: float | None = None,
) -> dict[str, Any]:
    """Configura las sombras solares: hora, fecha, norte y visualización.

    Mejora presentaciones y capturas de pantalla con sombras realistas.

    Args:
        time: Hora del día 'HH:MM' o 'HH:MM:SS'.
        date: Fecha 'YYYY-MM-DD' (posición del sol a lo largo del año).
        time_seconds: Alternativa a time: segundos desde medianoche [0, 86400).
        enabled: True para activar las sombras.
        display_on_faces: Proyectar sombras sobre las caras.
        display_on_ground: Proyectar sombras sobre el plano del suelo.
        north_angle: Orientación del norte en grados.
    """
    args: dict[str, Any] = {}
    if time is not None:
        args["time"] = time
    if date is not None:
        args["date"] = date
    if time_seconds is not None:
        args["time_seconds"] = time_seconds
    if enabled is not None:
        args["enabled"] = enabled
    if display_on_faces is not None:
        args["display_on_faces"] = display_on_faces
    if display_on_ground is not None:
        args["display_on_ground"] = display_on_ground
    if north_angle is not None:
        args["north_angle"] = north_angle
    if not args:
        raise ValueError("Indica al menos un ajuste (time, date, enabled, ...)")
    return bridge.call("set_shadows", args)


# ----------------------------------------------------------------------
# Opciones de renderizado
# ----------------------------------------------------------------------


@mcp.tool
def get_rendering_options() -> dict[str, Any]:
    """Opciones de renderizado actuales (modo, ejes, siluetas, suelo...)."""
    return bridge.call("get_rendering_options")


@mcp.tool
def set_rendering_options(options: dict[str, Any]) -> dict[str, Any]:
    """Cambia opciones de renderizado de la vista (por pares clave/valor).

    Las claves inválidas se reportan en `failed` sin romper las demás.

    Args:
        options: Pares {clave: valor}, p. ej. {"DrawGround": true,
                 "DrawSilhouettes": false}. Ver claves en get_rendering_options.
    """
    return bridge.call("set_rendering_options", {"options": options})


# ----------------------------------------------------------------------
# Biblioteca de componentes
# ----------------------------------------------------------------------


@mcp.tool
def save_component(definition: str, path: str | None = None) -> dict[str, Any]:
    """Guarda una definición de componente como .skp reutilizable.

    Por defecto en la carpeta Components del usuario, para reutilizarlo
    en cualquier modelo.

    Args:
        definition: Nombre de la definición (ver list_component_definitions).
        path: Ruta .skp destino (opcional; por defecto la carpeta Components).
    """
    args: dict[str, Any] = {"definition": definition}
    if path is not None:
        args["path"] = path
    return bridge.call("save_component", args)


@mcp.tool
def load_component(
    path: str,
    position: list[float] | dict | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Carga un componente .skp del disco y opcionalmente lo inserta.

    Args:
        path: Ruta del archivo .skp.
        position: Punto de inserción [x, y, z] (si se omite, solo carga la
                  definición; insértala después con add_component).
        unit: Unidad de la posición.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"path": path}
    if position is not None:
        args["position"] = to_point(position, factor)
    return bridge.call("load_component", args)


@mcp.tool
def list_component_library(directory: str | None = None) -> dict[str, Any]:
    """Lista los componentes .skp disponibles en la biblioteca del usuario.

    Args:
        directory: Carpeta donde buscar (por defecto, la carpeta Components
                   de SketchUp del usuario, incluidas subcarpetas).
    """
    args: dict[str, Any] = {}
    if directory is not None:
        args["dir"] = directory
    return bridge.call("list_component_library", args)
