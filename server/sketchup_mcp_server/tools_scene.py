"""tools_scene.py — Herramientas MCP de escena, capas, materiales,
componentes, cámara, selección, escenas (pages), archivos y Ruby."""

from __future__ import annotations

import base64
from typing import Any

from .bridge import bridge
from .core import mcp, to_len, to_point, unit_factor


# ----------------------------------------------------------------------
# Grupos y componentes
# ----------------------------------------------------------------------


@mcp.tool
def add_group(
    entity_ids: list[Any] | None = None,
    name: str | None = None,
    parent: dict | None = None,
) -> dict[str, Any]:
    """Crea un grupo, opcionalmente agrupando entidades existentes.

    Args:
        entity_ids: Entidades a agrupar (vacío = grupo vacío).
        name: Nombre del grupo.
        parent: Contenedor donde crearlo (modelo raíz por defecto).
    """
    args: dict[str, Any] = {}
    if entity_ids:
        args["entity_ids"] = entity_ids
    if name:
        args["name"] = name
    if parent is not None:
        args["parent"] = parent
    return bridge.call("add_group", args)


@mcp.tool
def add_component(
    definition: str,
    position: list[float] | None = None,
    parent: dict | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Inserta una instancia de un componente existente en el modelo.

    Args:
        definition: Nombre de la definición (ver list_component_definitions).
        position: Posición de inserción [x, y, z]; origen por defecto.
        parent: Contenedor destino.
        unit: Unidad de la posición.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {"definition": definition}
    if position is not None:
        args["position"] = to_point(position, factor)
    if parent is not None:
        args["parent"] = parent
    return bridge.call("add_component", args)


@mcp.tool
def create_component_definition(
    name: str, entity_ids: list[Any] | None = None
) -> dict[str, Any]:
    """Convierte entidades en una definición de componente reutilizable.

    Args:
        name: Nombre de la nueva definición.
        entity_ids: Entidades a incluir (vacío = definición vacía).
    """
    args: dict[str, Any] = {"name": name}
    if entity_ids:
        args["entity_ids"] = entity_ids
    return bridge.call("create_component_definition", args)


@mcp.tool
def list_component_definitions() -> dict[str, Any]:
    """Lista las definiciones de componentes del modelo (con recuentos)."""
    return bridge.call("list_component_definitions")


# ----------------------------------------------------------------------
# Capas
# ----------------------------------------------------------------------


@mcp.tool
def list_layers() -> dict[str, Any]:
    """Lista las capas del modelo y la capa activa."""
    return bridge.call("list_layers")


@mcp.tool
def add_layer(name: str, hidden: bool = False) -> dict[str, Any]:
    """Crea una capa nueva.

    Args:
        name: Nombre de la capa.
        hidden: Si true, la capa nace oculta.
    """
    return bridge.call("add_layer", {"name": name, "hidden": hidden})


@mcp.tool
def set_active_layer(name: str) -> dict[str, Any]:
    """Hace activa una capa existente (las nuevas entidades van ahí)."""
    return bridge.call("set_active_layer", {"name": name})


@mcp.tool
def set_layer_visibility(name: str, visible: bool) -> dict[str, Any]:
    """Muestra u oculta una capa."""
    return bridge.call("set_layer_visibility", {"name": name, "visible": visible})


@mcp.tool
def set_entity_layer(entity_id: Any, layer: str) -> dict[str, Any]:
    """Mueve una entidad a otra capa."""
    return bridge.call("set_entity_layer", {"entity_id": entity_id, "layer": layer})


@mcp.tool
def delete_layer(name: str) -> dict[str, Any]:
    """Elimina una capa (sus entidades pasan a Layer0)."""
    return bridge.call("delete_layer", {"name": name})


# ----------------------------------------------------------------------
# Materiales
# ----------------------------------------------------------------------


@mcp.tool
def list_materials() -> dict[str, Any]:
    """Lista los materiales del modelo (nombre, color, textura)."""
    return bridge.call("list_materials")


@mcp.tool
def create_material(
    name: str,
    color: str | list[int] | None = None,
    texture: str | None = None,
) -> dict[str, Any]:
    """Crea un material (color hex '#rrggbb', nombre CSS o RGB [r,g,b]).

    Args:
        name: Nombre único del material.
        color: Color del material.
        texture: Ruta a una imagen de textura (opcional).
    """
    args: dict[str, Any] = {"name": name}
    if color is not None:
        args["color"] = color
    if texture is not None:
        args["texture"] = texture
    return bridge.call("create_material", args)


@mcp.tool
def set_material(entity_id: Any, material: str | None) -> dict[str, Any]:
    """Aplica un material a una entidad (None o '' para quitarlo)."""
    return bridge.call("set_material", {"entity_id": entity_id, "material": material})


# ----------------------------------------------------------------------
# Selección
# ----------------------------------------------------------------------


@mcp.tool
def get_selection() -> dict[str, Any]:
    """Entidades seleccionadas actualmente en SketchUp."""
    return bridge.call("get_selection")


@mcp.tool
def select_entities(entity_ids: list[Any]) -> dict[str, Any]:
    """Selecciona las entidades dadas (reemplaza la selección actual)."""
    return bridge.call("select_entities", {"entity_ids": entity_ids})


@mcp.tool
def clear_selection() -> dict[str, Any]:
    """Limpia la selección actual."""
    return bridge.call("clear_selection")


# ----------------------------------------------------------------------
# Cámara y vista
# ----------------------------------------------------------------------


@mcp.tool
def get_camera() -> dict[str, Any]:
    """Posición actual de la cámara (eye, target, up, fov)."""
    return bridge.call("get_camera")


@mcp.tool
def set_camera(
    eye: list[float],
    target: list[float],
    up: list[float] | None = None,
    fov: float | None = None,
    perspective: bool = True,
    unit: str | None = None,
) -> dict[str, Any]:
    """Coloca la cámara (posición, objetivo, opcionalmente up/fov).

    Args:
        eye: Posición de la cámara [x, y, z].
        target: Punto al que mira [x, y, z].
        up: Vector 'arriba' de la cámara; [0,0,1] por defecto.
        fov: Campo de visión en grados (35 por defecto).
        perspective: False para cámara axonométrica.
        unit: Unidad de las posiciones.
    """
    factor = unit_factor(unit)
    args: dict[str, Any] = {
        "eye": to_point(eye, factor),
        "target": to_point(target, factor),
        "perspective": perspective,
    }
    if up is not None:
        args["up"] = to_point(up, 1.0)
    if fov is not None:
        args["fov"] = fov
    return bridge.call("set_camera", args)


@mcp.tool
def zoom_extents() -> dict[str, Any]:
    """Ajusta la vista para encuadrar todo el modelo."""
    return bridge.call("zoom_extents")


@mcp.tool
def get_view_screenshot(
    width: int = 1280, height: int = 720, include_image: bool = False
) -> dict[str, Any]:
    """Captura la vista 3D actual como imagen PNG.

    Por defecto devuelve la ruta del archivo generado. Con include_image=True
    añade la imagen codificada en base64 (útil para clientes con capacidad
    de visión; se omite si pesa más de 8 MB).

    Args:
        width: Ancho en píxeles (0 = tamaño de la vista actual).
        height: Alto en píxeles (0 = tamaño de la vista actual).
        include_image: Si True, incluye 'image_base64' y 'mime' en la respuesta.
    """
    result = bridge.call("get_view_screenshot", {"width": width, "height": height})
    if include_image and isinstance(result, dict) and result.get("path"):
        try:
            with open(result["path"], "rb") as fh:
                data = fh.read()
        except OSError as exc:
            result["skipped_reason"] = f"No se pudo leer {result['path']}: {exc}"
            return result
        if len(data) > 8 * 1024 * 1024:
            result["skipped_reason"] = "Imagen mayor que 8 MB; se devuelve solo la ruta."
            return result
        result["mime"] = "image/png"
        result["size_bytes"] = len(data)
        result["image_base64"] = base64.b64encode(data).decode("ascii")
    return result


# ----------------------------------------------------------------------
# Escenas (pages)
# ----------------------------------------------------------------------


@mcp.tool
def list_scenes() -> dict[str, Any]:
    """Lista las escenas (pages) del modelo y la activa."""
    return bridge.call("list_scenes")


@mcp.tool
def add_scene(name: str) -> dict[str, Any]:
    """Añade una escena (page) con el estado actual de la vista."""
    return bridge.call("add_scene", {"name": name})


@mcp.tool
def update_scene(name: str) -> dict[str, Any]:
    """Selecciona (activa) una escena existente."""
    return bridge.call("update_scene", {"name": name})


# ----------------------------------------------------------------------
# Archivos
# ----------------------------------------------------------------------


@mcp.tool
def new_model(template: str | None = None,
               discard_changes: bool = False) -> dict[str, Any]:
    """Crea un modelo nuevo (opcionalmente desde una plantilla).

    Si el modelo actual tiene cambios sin guardar, la llamada FALLA con un
    error accionable en lugar de perderlos en silencio: guarda primero
    (save_model / save_model_as) o repite con discard_changes=True para
    confirmar el descarte (irreversible). Nunca abre diálogos en SketchUp.

    Args:
        template: Ruta a una plantilla .skp (opcional).
        discard_changes: True para cerrar el modelo actual DESCARTANDO los
            cambios sin guardar. Úsalo solo si el usuario lo ha confirmado.
    """
    args: dict[str, Any] = {"discard_changes": discard_changes}
    if template:
        args["template"] = template
    return bridge.call("new_model", args)


@mcp.tool
def open_model(path: str, discard_changes: bool = False) -> dict[str, Any]:
    """Abre un archivo .skp (cierra el modelo actual).

    Si el modelo actual tiene cambios sin guardar, la llamada FALLA con un
    error accionable en lugar de perderlos al abrir el archivo: guarda
    primero o repite con discard_changes=True para confirmar el descarte.

    Args:
        path: Ruta absoluta al archivo .skp.
        discard_changes: True para descartar los cambios sin guardar del
            modelo actual antes de abrir el nuevo.
    """
    return bridge.call("open_model", {"path": path,
                                       "discard_changes": discard_changes})


@mcp.tool
def save_model() -> dict[str, Any]:
    """Guarda el modelo en su ruta actual.

    Si el modelo nunca se ha guardado, falla con un error accionable
    pidiendo save_model_as con una ruta explícita (nunca abre diálogos
    de archivo desde el servidor: bloquearían SketchUp).
    """
    return bridge.call("save_model")


@mcp.tool
def save_model_as(path: str) -> dict[str, Any]:
    """Guarda el modelo en una ruta concreta (.skp).

    Args:
        path: Ruta absoluta del archivo destino.
    """
    return bridge.call("save_model_as", {"path": path})


@mcp.tool
def export_model(path: str) -> dict[str, Any]:
    """Exporta el modelo a otro formato según la extensión de la ruta
    (.dae, .dwg, .dxf, .ifc, .obj, .stl, .wrl, .x3d, .fbx, .3ds...).

    Args:
        path: Ruta destino con la extensión del formato deseado.
    """
    return bridge.call("export_model", {"path": path})


@mcp.tool
def import_file(path: str) -> dict[str, Any]:
    """Importa un archivo (.skp, .dae, .dwg, .dxf, .obj, .stl, imágenes...).

    Args:
        path: Ruta absoluta del archivo a importar.
    """
    return bridge.call("import_file", {"path": path})


# ----------------------------------------------------------------------
# Historial / ejecución arbitraria
# ----------------------------------------------------------------------


@mcp.tool
def undo() -> dict[str, Any]:
    """Deshace la última operación."""
    return bridge.call("undo")


@mcp.tool
def redo() -> dict[str, Any]:
    """Rehace la última operación deshecha."""
    return bridge.call("redo")


@mcp.tool
def execute_ruby(code: str) -> dict[str, Any]:
    """Ejecuta código Ruby arbitrario dentro de SketchUp (avanzado).

    Úsalo solo para operaciones no cubiertas por las demás herramientas.
    Todo el poder de la SketchUp Ruby API está disponible.

    Args:
        code: Código Ruby a evaluar (ej. 'Sketchup.active_model.title').
    """
    return bridge.call("execute_ruby", {"code": code})
