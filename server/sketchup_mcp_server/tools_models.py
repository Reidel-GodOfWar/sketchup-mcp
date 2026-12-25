"""tools_models.py — Herramientas multi-modelo y de estado (v1.4).

Gestión de varios documentos abiertos en la instancia de SketchUp y
diagnóstico de la conexión (plugin + bridge). El transporte HTTP con token
(sección LAN) también se diagnostica desde aquí.
"""

from __future__ import annotations

from typing import Any

from .bridge import bridge
from .core import mcp


@mcp.tool
def list_models() -> dict[str, Any]:
    """Documentos .skp abiertos en esta instancia de SketchUp.

    Devuelve la lista con título, ruta, índice, si es el activo y si tiene
    cambios sin guardar. Todas las herramientas de modelado operan sobre el
    modelo ACTIVO; usa activate_model para cambiar de contexto cuando la
    versión de SketchUp lo permita.
    """
    return bridge.call("list_models")


@mcp.tool
def activate_model(index: int | None = None, title: str | None = None,
                   path: str | None = None) -> dict[str, Any]:
    """Cambia el modelo activo a otro documento abierto (si la API lo permite).

    La Ruby API de SketchUp no garantiza el cambio de documento activo en
    todas las versiones: si no es posible, la respuesta explica las
    alternativas (enfocar la ventana del modelo, open_model, o ejecutar el
    plugin en la instancia que tiene ese modelo).

    Args:
        index: Índice del documento según list_models.
        title: Título del documento (alternativa a index).
        path: Ruta del archivo (alternativa a index/title).
    """
    args: dict[str, Any] = {}
    if index is not None:
        args["index"] = index
    if title is not None:
        args["title"] = title
    if path is not None:
        args["path"] = path
    return bridge.call("activate_model", args)


@mcp.tool
def close_model(index: int | None = None, title: str | None = None,
                force: bool = False) -> dict[str, Any]:
    """Cierra un documento abierto (por defecto, el activo).

    Protección: si el documento tiene cambios sin guardar, se rechaza a
    menos que pases force=True (los descarta sin preguntar) o lo guardes
    antes con save_model / save_model_as.

    Args:
        index: Índice del documento según list_models (default: activo).
        title: Título del documento (alternativa a index).
        force: True para descartar cambios sin guardar.
    """
    args: dict[str, Any] = {"force": force}
    if index is not None:
        args["index"] = index
    if title is not None:
        args["title"] = title
    return bridge.call("close_model", args)


@mcp.tool
def get_server_status() -> dict[str, Any]:
    """Estado de los servidores del plugin dentro de SketchUp.

    Incluye el servidor TCP local, el servidor HTTP (LAN) con token y las
    versiones de plugin/SketchUp/Ruby. Útil para diagnosticar por qué no
    hay conexión antes de reportar un problema.
    """
    return bridge.call("get_server_status")


@mcp.tool
def get_bridge_status() -> dict[str, Any]:
    """Estado de la conexión desde el punto de vista del servidor MCP.

    Transporte en uso (tcp/http), host:puerto, última respuesta recibida,
    caídas detectadas por el heartbeat y número de peticiones enviadas.
    """
    return bridge.status()
