"""tools_extras.py — Herramientas añadidas en v1.1.0.

follow_me (barridos), visibilidad y nombre de entidades, versiones y
run_batch (varios comandos en una sola operación deshacible, con
notificaciones de progreso MCP desde v1.4), además de recursos MCP de solo
lectura y prompts de flujo de trabajo.
"""

from __future__ import annotations

import json

import asyncio
import threading
from typing import Any

from fastmcp import Context

from .bridge import bridge
from .core import mcp


# ----------------------------------------------------------------------
# Herramientas
# ----------------------------------------------------------------------


@mcp.tool
def follow_me(entity_id: Any, path: list[Any]) -> dict[str, Any]:
    """Barrido (Follow Me): extruye una cara a lo largo de un camino de aristas.

    Ideal para tuberías, molduras, barandillas o zócalos: dibuja el perfil
    (una cara), el camino (aristas) y barre el perfil por el camino.

    Args:
        entity_id: Cara (perfil) a barrer.
        path: Lista de entityIDs de las aristas que forman el camino, en orden.
    """
    return bridge.call("follow_me", {"entity_id": entity_id, "path": path})


@mcp.tool
def set_entity_visibility(entity_id: Any, visible: bool) -> dict[str, Any]:
    """Muestra u oculta una entidad sin borrarla (visible=False la oculta).

    Args:
        entity_id: Entidad a mostrar/ocultar.
        visible: True para mostrarla, False para ocultarla.
    """
    return bridge.call("set_entity_visibility", {"entity_id": entity_id, "visible": visible})


@mcp.tool
def set_entity_name(entity_id: Any, name: str) -> dict[str, Any]:
    """Renombra un grupo/componente (organiza el modelo y el Outliner).

    Args:
        entity_id: Entidad a renombrar.
        name: Nuevo nombre.
    """
    return bridge.call("set_entity_name", {"entity_id": entity_id, "name": name})


@mcp.tool
def get_versions() -> dict[str, Any]:
    """Versiones de plugin, SketchUp y Ruby — diagnóstico de la instalación.

    Úsalo para verificar qué versión del plugin hay instalada antes de
    reportar problemas.
    """
    return bridge.call("get_versions")


@mcp.tool
async def run_batch(commands: list[dict[str, Any]], ctx: Context) -> dict[str, Any]:
    """Ejecuta VARIOS comandos en una sola llamada, de forma atómica.

    Si un comando falla se revierten todos (un solo paso de deshacer).
    Menos viajes de ida y vuelta: ideal para operaciones multietapa.
    Los comandos usan los nombres del protocolo del plugin (add_box,
    draw_edge, move_entity...).

    Desde v1.3.0, los argumentos pueden referenciar el resultado de un
    paso anterior con el placeholder {"$ref": N} (N = índice 0-based),
    que se sustituye por la entidad devuelta por ese paso. Así se pueden
    encadenar creaciones y modificaciones sin conocer los entityID de
    antemano.

    Desde v1.4 se envían NOTIFICACIONES DE PROGRESO MCP (si el cliente
    las soporta) a medida que se ejecuta cada paso.

    Args:
        commands: Lista [{"command": "...", "args": {...}}, ...].

    Ejemplo:
        run_batch([
          {"command": "add_group", "args": {"name": "Muro"}},
          {"command": "add_box",
           "args": {"parent": {"$ref": 0}, "origin": [0, 0, 0],
                    "width": 196.85, "depth": 7.87, "height": 110.24}},
          {"command": "boolean_subtract",
           "args": {"entity_a": {"$ref": 0}, "entity_b": {"$ref": 2}}},
        ])
    """
    loop = asyncio.get_running_loop()
    events: asyncio.Queue = asyncio.Queue()
    done = object()

    def on_progress(info: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(events.put_nowait, info)

    holder: dict[str, Any] = {}

    def worker() -> None:
        try:
            holder["result"] = bridge.call(
                "batch", {"commands": commands}, on_progress=on_progress
            )
        except Exception as exc:  # noqa: BLE001 — se re-lanza en el coroutine
            holder["error"] = exc
        finally:
            loop.call_soon_threadsafe(events.put_nowait, done)

    threading.Thread(target=worker, daemon=True, name="sketchup-batch").start()

    while True:
        item = await events.get()
        if item is done:
            break
        info = item
        step = info.get("step")
        total = info.get("total")
        message = f"{info.get('command', '')} ({step}/{total})"
        try:
            await ctx.report_progress(
                progress=float(step or 0),
                total=float(total) if total else None,
                message=message,
            )
        except Exception:  # noqa: BLE001 — cliente sin progressToken
            pass
        try:
            await ctx.info(f"batch {step}/{total}: {info.get('command', '')}")
        except Exception:  # noqa: BLE001 — logging opcional
            pass

    if "error" in holder:
        raise holder["error"]
    return holder["result"]


# ----------------------------------------------------------------------
# Recursos MCP (solo lectura; los clientes que los soporten pueden
# leer el estado sin gastar llamadas a herramientas).
#
# v1.6 (cadena de suministro): fastmcp 3.x exige que los recursos
# devuelvan str/bytes (no dicts, como hacía 2.x): se serializa a JSON.
# ----------------------------------------------------------------------


@mcp.resource("sketchup://context")
def resource_context() -> str:
    """Contexto actual del modelo como JSON (nombre, capas, recuentos...)."""
    return json.dumps(bridge.call("get_context"), ensure_ascii=False)


@mcp.resource("sketchup://versions")
def resource_versions() -> str:
    """Versiones de plugin, SketchUp y Ruby como JSON."""
    return json.dumps(bridge.call("get_versions"), ensure_ascii=False)


# ----------------------------------------------------------------------
# Prompts MCP (flujos de trabajo listos para los clientes que los soporten)
# ----------------------------------------------------------------------


@mcp.prompt
def inspeccionar_modelo() -> str:
    """Flujo guiado para inspeccionar el modelo antes de modificarlo."""
    return (
        "Vamos a inspeccionar el modelo de SketchUp paso a paso:\n"
        "1. get_versions para confirmar la instalación.\n"
        "2. get_context y get_model_stats para el estado general.\n"
        "3. list_entities (limit 50) y get_selection para ver qué hay.\n"
        "4. get_camera + zoom_extents para encuadrar la vista.\n"
        "Resume el estado del modelo y proponme la siguiente modificación."
    )


@mcp.prompt
def modelar_habitacion() -> str:
    """Flujo guiado para modelar una habitación paramétrica."""
    return (
        "Modela una habitación usando run_batch donde sea posible:\n"
        "1. Pregunta al usuario: ancho, fondo, alto y grosor de muros (en metros).\n"
        "2. draw_rectangle + push_pull para el suelo, o add_box para los muros.\n"
        "3. Abre huecos de puerta/ventana con draw_rectangle en el plano correcto.\n"
        "4. Crea capa 'Estructura', agrupa con add_group y nombra con set_entity_name.\n"
        "5. Guarda una escena con add_scene y encuadra con zoom_extents."
    )
